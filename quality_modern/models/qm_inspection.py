import math

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from . import aql
from .constants import (
    AQL_STAGES, DHU_STAGES, LEVELS, MEASURE_STAGES, RECEIPT_STAGES, RESULTS, STAGE_LABELS,
    STAGE_PREFIX, STAGES, TLS_COLORS,
)

# which plan setting feeds which inspection field, per stage
PLAN_SETTINGS = {
    'incoming': {'level': 'incoming_level', 'aql_major': 'incoming_aql'},
    'fabric': {'acceptance_points': 'fabric_points'},
    'cutting': {'max_defect_pct': 'cutting_max_pct'},
    'inline': {'target_dhu': 'target_dhu_inline', 'tls_sample': 'tls_sample', 'tls_yellow': 'tls_yellow',
               'tls_red': 'tls_red'},
    'endline': {'target_dhu': 'target_dhu_endline'},
    'finishing': {'target_dhu': 'target_dhu_finishing'},
    'final': {'level': 'aql_level', 'aql_critical': 'aql_critical', 'aql_major': 'aql_major',
              'aql_minor': 'aql_minor'},
    'packing': {'pcs_per_carton': 'pcs_per_carton'},
}
# tests of the plan made at each stage (by qm.test.method.stage)
TEST_STAGE = {'incoming': 'trims', 'fabric': 'fabric', 'final': 'garment'}


class QmInspection(models.Model):
    """An inspection of steps 2-9 of the flow, against the order's Quality Plan.

    One model for every stage, so that lists, analysis and alerts are the same everywhere;
    each stage uses the sections it needs:

    * Incoming (fabric & trims): materials received, each judged on its own AQL sample.
    * Fabric inspection & testing: rolls by the 4-point system and the lab tests.
    * Cutting: lay / marker, checklist, panel measurements, defective panels %.
    * Sewing inline: Traffic Light round per operator, DHU.
    * End-line: hourly sheet (checked, defective, rework, rejects), DHU and first pass yield.
    * Finishing: checklist (trimming, ironing, stains…), measurements, DHU.
    * Final (AQL): ISO 2859-1 sample, defects by severity, measurements, garment tests.
    * Packing & shipment: carton audit (√ cartons), assortment, barcode, marks.
    """
    _name = 'qm.inspection'
    _description = 'Quality Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    stage = fields.Selection(STAGES, required=True, default='final', tracking=True, index=True)
    plan_id = fields.Many2one('qm.plan', string='Quality Plan', check_company=True, tracking=True, index=True,
                              domain="[('state', 'not in', ('done', 'cancel'))]")
    origin_id = fields.Many2one('qm.inspection', string='Re-inspection of', copy=False, readonly=True,
                                index='btree_not_null')
    state = fields.Selection(
        [('draft', 'Draft'), ('progress', 'In Progress'), ('done', 'Done'), ('cancel', 'Cancelled')],
        default='draft', required=True, tracking=True, copy=False, index=True)
    result = fields.Selection(RESULTS, compute='_compute_result', store=True, tracking=True, index=True)
    date = fields.Datetime(default=fields.Datetime.now, required=True, tracking=True, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    inspector_id = fields.Many2one('res.users', string='Inspector', default=lambda self: self.env.user,
                                   domain="[('share', '=', False)]", tracking=True)

    # ---- what is inspected -------------------------------------------------
    partner_id = fields.Many2one('res.partner', string='Buyer', tracking=True, index='btree_not_null')
    vendor_id = fields.Many2one('res.partner', string='Supplier / Mill')
    product_id = fields.Many2one('product.product', string='Style / Product', check_company=True, tracking=True)
    style_ref = fields.Char(string='Style No.')
    buyer_po = fields.Char(string='Buyer PO')
    color = fields.Char(string='Colour')
    size = fields.Char(string='Sizes')
    line_id = fields.Many2one('qm.line', string='Line / Section', index='btree_not_null')
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True,
                                    index='btree_not_null')
    picking_id = fields.Many2one('stock.picking', string='Transfer', check_company=True, index='btree_not_null')
    lot_id = fields.Many2one('stock.lot', string='Lot / Batch', check_company=True,
                             domain="[('product_id', '=', product_id)]")
    note = fields.Html(string='Remarks')

    # ---- AQL sampling (incoming, final) ----------------------------------------
    lot_size = fields.Integer(string='Lot / Offered Qty', tracking=True,
                              help='Pieces offered for inspection (the whole shipment for a final inspection).')
    level = fields.Selection(LEVELS, string='Inspection Level', default='II', required=True)
    aql_critical = fields.Selection(aql.AQL_SELECTION, string='Critical AQL', default='0', required=True)
    aql_major = fields.Selection(aql.AQL_SELECTION, string='Major AQL', default='2.5', required=True)
    aql_minor = fields.Selection(aql.AQL_SELECTION, string='Minor AQL', default='4.0', required=True)
    code_letter = fields.Char(compute='_compute_sampling', store=True)
    sample_size = fields.Integer(compute='_compute_sampling', store=True)
    critical_ac = fields.Integer(compute='_compute_sampling', store=True, string='Critical Ac')
    critical_re = fields.Integer(compute='_compute_sampling', store=True, string='Critical Re')
    major_ac = fields.Integer(compute='_compute_sampling', store=True, string='Major Ac')
    major_re = fields.Integer(compute='_compute_sampling', store=True, string='Major Re')
    minor_ac = fields.Integer(compute='_compute_sampling', store=True, string='Minor Ac')
    minor_re = fields.Integer(compute='_compute_sampling', store=True, string='Minor Re')

    # ---- what was found (all stages) -------------------------------------------
    checked_qty = fields.Integer(string='Pieces Checked',
                                 help='Pieces (or panels) checked. Final: at least the AQL sample.')
    defective_qty = fields.Integer(string='Defective Pieces')
    defect_ids = fields.One2many('qm.inspection.defect', 'inspection_id', string='Defects', copy=False)
    measure_ids = fields.One2many('qm.inspection.measure', 'inspection_id', string='Measurements', copy=True)
    check_ids = fields.One2many('qm.inspection.check', 'inspection_id', string='Checklist', copy=True)
    test_ids = fields.One2many('qm.inspection.test', 'inspection_id', string='Tests', copy=True)
    measure_as_major = fields.Boolean(string='Out of Tolerance = Major', default=True)
    total_checked = fields.Integer(compute='_compute_totals', store=True, string='Checked')
    total_defective = fields.Integer(compute='_compute_totals', store=True, string='Defective')
    critical_found = fields.Integer(compute='_compute_totals', store=True, string='Critical')
    major_found = fields.Integer(compute='_compute_totals', store=True, string='Major')
    minor_found = fields.Integer(compute='_compute_totals', store=True, string='Minor')
    total_defects = fields.Integer(compute='_compute_totals', store=True, string='Defects Found')
    dhu = fields.Float(string='DHU', compute='_compute_totals', store=True, digits=(16, 2), aggregator='avg',
                       help='Defects per hundred units: defects × 100 ÷ pieces checked.')
    defect_rate = fields.Float(string='Defective %', compute='_compute_totals', store=True, digits=(16, 2),
                               aggregator='avg', help='Defective pieces × 100 ÷ pieces checked.')
    measure_out = fields.Integer(string='Out of Tolerance', compute='_compute_measure_out', store=True)
    target_dhu = fields.Float(string='Target DHU', digits=(16, 2), default=5.0, aggregator='avg')
    check_todo = fields.Integer(compute='_compute_checks', store=True, string='Checks Left')
    check_failed = fields.Integer(compute='_compute_checks', store=True, string='Checks Not OK')
    check_failed_critical = fields.Integer(compute='_compute_checks', store=True, string='Critical Checks Not OK')
    test_pending = fields.Integer(compute='_compute_tests', store=True, string='Tests Left')
    test_failed = fields.Integer(compute='_compute_tests', store=True, string='Tests Failed')

    # ---- incoming: materials ------------------------------------------------
    item_ids = fields.One2many('qm.inspection.item', 'inspection_id', string='Materials', copy=True)
    item_count = fields.Integer(compute='_compute_items', store=True, string='Materials Count')
    item_rejected = fields.Integer(compute='_compute_items', store=True, string='Rejected Materials')

    # ---- fabric: 4-point -----------------------------------------------------
    roll_ids = fields.One2many('qm.inspection.roll', 'inspection_id', string='Rolls', copy=False)
    acceptance_points = fields.Float(string='Acceptance (pts / 100 yd²)', default=40.0, digits=(16, 1))
    width_spec = fields.Float(string='Spec Width (in)', digits=(16, 2))
    roll_count = fields.Integer(compute='_compute_rolls', store=True, string='Rolls Count')
    total_length = fields.Float(compute='_compute_rolls', store=True, string='Inspected (yd)', digits=(16, 2))
    ticket_length = fields.Float(compute='_compute_rolls', store=True, string='Ticket (yd)', digits=(16, 2))
    total_points = fields.Integer(compute='_compute_rolls', store=True, string='Points')
    points_per_100 = fields.Float(compute='_compute_rolls', store=True, string='Avg pts / 100 yd²',
                                  digits=(16, 2), aggregator='avg')
    rejected_rolls = fields.Integer(compute='_compute_rolls', store=True, string='Rejected Rolls')

    # ---- cutting -----------------------------------------------------------
    marker_ref = fields.Char(string='Marker No.')
    lay_no = fields.Char(string='Lay / Table No.')
    plies = fields.Integer(string='Plies')
    marker_length = fields.Float(string='Marker Length (yd)', digits=(16, 2))
    ply_height = fields.Float(string='Lay Height (cm)', digits=(16, 1))
    cut_qty = fields.Integer(string='Pieces Cut')
    bundle_count = fields.Integer(string='Bundles')
    max_defect_pct = fields.Float(string='Max Defective %', default=2.0, digits=(16, 2))

    # ---- sewing inline: traffic light ---------------------------------------
    operator_ids = fields.One2many('qm.inspection.operator', 'inspection_id', string='Operators', copy=True)
    round_no = fields.Integer(string='Round', help='Round of the day on this line (1st, 2nd…).')
    tls_sample = fields.Integer(string='Pieces per Operator', default=7)
    tls_yellow = fields.Integer(string='Yellow from', default=1)
    tls_red = fields.Integer(string='Red from', default=2)
    green_count = fields.Integer(compute='_compute_tls', store=True, string='Green')
    yellow_count = fields.Integer(compute='_compute_tls', store=True, string='Yellow')
    red_count = fields.Integer(compute='_compute_tls', store=True, string='Red')
    line_color = fields.Selection(TLS_COLORS, compute='_compute_tls', store=True, string='Line Status')

    # ---- end-line: hourly sheet ---------------------------------------------
    hour_ids = fields.One2many('qm.inspection.hour', 'inspection_id', string='Hours', copy=False)
    rework_ok_qty = fields.Integer(compute='_compute_hours', store=True, string='Reworked OK')
    reject_qty = fields.Integer(compute='_compute_hours', store=True, string='Rejects')
    fpy = fields.Float(compute='_compute_hours', store=True, string='FPY %', digits=(16, 2), aggregator='avg',
                       help='First pass yield: pieces good the first time × 100 ÷ pieces checked.')

    # ---- packing & shipment -------------------------------------------------
    carton_ids = fields.One2many('qm.inspection.carton', 'inspection_id', string='Cartons', copy=False)
    carton_total = fields.Integer(string='Total Cartons', help='Cartons of the shipment.')
    cartons_to_open = fields.Integer(compute='_compute_cartons', store=True, string='Cartons to Open',
                                     help='√ total cartons, rounded up: the usual carton audit sample.')
    cartons_checked = fields.Integer(compute='_compute_cartons', store=True, string='Cartons Checked')
    cartons_failed = fields.Integer(compute='_compute_cartons', store=True, string='Cartons Failed')
    pcs_per_carton = fields.Integer(string='Pieces per Carton')
    ship_qty = fields.Integer(string='Shipment Qty (pcs)')
    container_no = fields.Char(string='Container / Truck No.')

    alert_ids = fields.One2many('qm.alert', 'inspection_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')
    reinspection_count = fields.Integer(compute='_compute_reinspection_count')

    # ------------------------------------------------------------------ create

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            stage = vals.get('stage') or self.default_get(['stage']).get('stage') or 'final'
            vals['stage'] = stage
            if vals.get('name', 'New') == 'New':
                vals['name'] = (self.env['ir.sequence'].next_by_code('qm.inspection.%s' % stage)
                                or self.env['ir.sequence'].next_by_code('qm.inspection') or 'New')
            for name, value in self._source_values(vals).items():
                vals.setdefault(name, value)
            plan = self.env['qm.plan'].browse(vals.get('plan_id'))
            for name, value in self._plan_values(plan, stage).items():
                vals.setdefault(name, value)
        inspections = super().create(vals_list)
        for inspection in inspections:
            missing = {name: commands for name, commands in inspection._prefill_lines().items()
                       if not inspection[name]}
            if missing:
                inspection.write(missing)
        inspections.plan_id.filtered(lambda p: p.state == 'approved').write({'state': 'running'})
        return inspections

    @api.model
    def _plan_values(self, plan, stage):
        """Header values an inspection of `stage` takes from its plan."""
        if not plan:
            return {}
        values = {
            'partner_id': plan.partner_id.id,
            'product_id': plan.product_id.id,
            'style_ref': plan.style_ref,
            'buyer_po': plan.buyer_po,
            'color': plan.colors,
            'size': plan.sizes,
            'measure_as_major': plan.measure_as_major,
        }
        for field_name, plan_field in PLAN_SETTINGS.get(stage, {}).items():
            values[field_name] = plan[plan_field]
        if stage == 'final' and plan.order_qty:
            values['lot_size'] = plan.order_qty
        return {name: value for name, value in values.items() if value or name == 'measure_as_major'}

    @api.model
    def _source_values(self, vals):
        """Values from the transfer / manufacturing order the inspection is made on."""
        values = {}
        picking = self.env['stock.picking'].browse(vals.get('picking_id'))
        production = self.env['mrp.production'].browse(vals.get('production_id'))
        if picking:
            moves = picking.move_ids.filtered(lambda m: m.state != 'cancel')
            products = moves.product_id
            if len(products) == 1:
                values['product_id'] = products.id
            qty = int(sum(moves.mapped('product_uom_qty')))
            if picking.picking_type_code == 'incoming':
                values['vendor_id'] = picking.partner_id.commercial_partner_id.id
                values['lot_size'] = qty
            else:
                values['ship_qty'] = qty
                values['lot_size'] = qty
            plan = picking._qm_plan()
            if plan:
                values['plan_id'] = plan.id
        if production:
            values['product_id'] = production.product_id.id
            values['lot_size'] = int(production.product_qty)
            if production.qm_plan_id:
                values['plan_id'] = production.qm_plan_id.id
        return {name: value for name, value in values.items() if value}

    def _prefill_lines(self):
        """Lines a new inspection starts with: the plan's checklist, tests and measurement
        chart for its stage (the library checklist without a plan), and on an incoming
        inspection the materials of the receipt."""
        self.ensure_one()
        plan, stage = self.plan_id, self.stage
        commands = {}
        checks = plan.check_ids.filtered(lambda c: c.stage == stage)
        if checks:
            commands['check_ids'] = [Command.create({
                'sequence': check.sequence, 'name': check.name, 'critical': check.critical,
                'instructions': check.instructions,
            }) for check in checks]
        else:
            items = self.env['qm.checklist.item'].search([('stage', '=', stage)])
            commands['check_ids'] = [Command.create({
                'sequence': item.sequence, 'name': item.name, 'critical': item.critical,
                'instructions': item.instructions,
            }) for item in items]
        test_stage = TEST_STAGE.get(stage)
        if test_stage:
            commands['test_ids'] = [Command.create({
                'sequence': test.sequence, 'method_id': test.method_id.id,
                'min_value': test.min_value, 'max_value': test.max_value,
            }) for test in plan.test_ids.filtered(lambda t: t.method_id.stage == test_stage)]
        if stage in ('finishing', 'final'):
            commands['measure_ids'] = [Command.create({
                'sequence': measure.sequence, 'pom': measure.pom, 'size': measure.size, 'spec': measure.spec,
                'tol_minus': measure.tol_minus, 'tol_plus': measure.tol_plus,
            }) for measure in plan.measure_ids]
        if stage == 'incoming' and self.picking_id:
            commands['item_ids'] = self._item_commands(self.picking_id)
        return {name: lines for name, lines in commands.items() if lines}

    @api.model
    def _item_commands(self, picking):
        commands = []
        for product, moves in picking.move_ids.filtered(lambda m: m.state != 'cancel').grouped('product_id').items():
            commands.append(Command.create({
                'product_id': product.id,
                'received_qty': int(sum(moves.mapped('quantity')) or sum(moves.mapped('product_uom_qty'))),
            }))
        return commands

    @api.onchange('plan_id', 'stage')
    def _onchange_plan_stage(self):
        if self._origin.id and self.state != 'draft':
            return
        self.update(self._plan_values(self.plan_id, self.stage))
        lines = self._prefill_lines()
        for name in ('check_ids', 'test_ids', 'measure_ids'):
            self[name] = [Command.clear()] + lines.get(name, [])

    @api.onchange('picking_id')
    def _onchange_picking_id(self):
        if not self.picking_id:
            return
        self.update(self._source_values({'picking_id': self.picking_id.id}))
        if self.stage == 'incoming':
            self.item_ids = [Command.clear()] + self._item_commands(self.picking_id)

    @api.onchange('production_id')
    def _onchange_production_id(self):
        if self.production_id:
            self.update(self._source_values({'production_id': self.production_id.id}))

    @api.onchange('line_id')
    def _onchange_line_id(self):
        if self.line_id and not self.plan_id and self.stage in DHU_STAGES:
            self.target_dhu = self.line_id.target_dhu

    def _compute_display_name(self):
        for inspection in self:
            label = inspection.style_ref or inspection.product_id.display_name
            inspection.display_name = ' - '.join(part for part in (inspection.name, label) if part)

    # ------------------------------------------------------------------ computes

    @api.depends('lot_size', 'level', 'aql_critical', 'aql_major', 'aql_minor')
    def _compute_sampling(self):
        for inspection in self:
            if not inspection.lot_size:
                inspection.update({
                    'code_letter': False, 'sample_size': 0, 'critical_ac': 0, 'critical_re': 1,
                    'major_ac': 0, 'major_re': 0, 'minor_ac': 0, 'minor_re': 0,
                })
                continue
            letter, sample, limits = aql.sampling(inspection.lot_size, inspection.level, {
                'critical': inspection.aql_critical,
                'major': inspection.aql_major,
                'minor': inspection.aql_minor,
            })
            inspection.update({
                'code_letter': letter,
                'sample_size': sample,
                'critical_ac': limits['critical'][0], 'critical_re': limits['critical'][1],
                'major_ac': limits['major'][0], 'major_re': limits['major'][1],
                'minor_ac': limits['minor'][0], 'minor_re': limits['minor'][1],
            })

    @api.depends('measure_ids.measured', 'measure_ids.within_tolerance')
    def _compute_measure_out(self):
        for inspection in self:
            inspection.measure_out = len(inspection.measure_ids.filtered(lambda m: m.measured and not m.within_tolerance))

    @api.depends('stage', 'checked_qty', 'defective_qty', 'defect_ids.qty', 'defect_ids.severity', 'measure_out',
                 'measure_as_major', 'operator_ids.checked_qty', 'operator_ids.defects', 'hour_ids.checked_qty',
                 'hour_ids.defective_qty', 'hour_ids.defects')
    def _compute_totals(self):
        for inspection in self:
            found = {'critical': 0, 'major': 0, 'minor': 0}
            for line in inspection.defect_ids:
                found[line.severity] = found.get(line.severity, 0) + line.qty
            if inspection.measure_as_major and inspection.stage in MEASURE_STAGES:
                found['major'] += inspection.measure_out
            stage = inspection.stage
            if stage == 'inline':
                checked = sum(inspection.operator_ids.mapped('checked_qty'))
                defects = sum(inspection.operator_ids.mapped('defects'))
                defective = sum(min(op.defects, op.checked_qty) for op in inspection.operator_ids)
            elif stage == 'endline':
                checked = sum(inspection.hour_ids.mapped('checked_qty'))
                defects = sum(inspection.hour_ids.mapped('defects'))
                defective = sum(inspection.hour_ids.mapped('defective_qty'))
            else:
                checked = inspection.checked_qty
                defects = sum(found.values())
                defective = inspection.defective_qty
            inspection.update({
                'total_checked': checked,
                'total_defective': defective,
                'critical_found': found['critical'],
                'major_found': found['major'],
                'minor_found': found['minor'],
                'total_defects': defects,
                'dhu': defects * 100.0 / checked if checked else 0.0,
                'defect_rate': defective * 100.0 / checked if checked else 0.0,
            })

    @api.depends('check_ids.result', 'check_ids.critical')
    def _compute_checks(self):
        for inspection in self:
            checks = inspection.check_ids
            failed = checks.filtered(lambda c: c.result == 'fail')
            inspection.check_todo = len(checks.filtered(lambda c: c.result == 'todo'))
            inspection.check_failed = len(failed)
            inspection.check_failed_critical = len(failed.filtered('critical'))

    @api.depends('test_ids.result')
    def _compute_tests(self):
        for inspection in self:
            inspection.test_pending = len(inspection.test_ids.filtered(lambda t: t.result == 'pending'))
            inspection.test_failed = len(inspection.test_ids.filtered(lambda t: t.result == 'fail'))

    @api.depends('item_ids.result')
    def _compute_items(self):
        for inspection in self:
            inspection.item_count = len(inspection.item_ids)
            inspection.item_rejected = len(inspection.item_ids.filtered(lambda i: i.result == 'fail'))

    @api.depends('roll_ids.actual_length', 'roll_ids.ticket_length', 'roll_ids.width', 'roll_ids.total_points',
                 'roll_ids.result')
    def _compute_rolls(self):
        for inspection in self:
            rolls = inspection.roll_ids
            area = sum(roll.actual_length * roll.width for roll in rolls)
            total_points = sum(rolls.mapped('total_points'))
            inspection.update({
                'roll_count': len(rolls),
                'total_length': sum(rolls.mapped('actual_length')),
                'ticket_length': sum(rolls.mapped('ticket_length')),
                'total_points': total_points,
                'points_per_100': total_points * 3600.0 / area if area else 0.0,
                'rejected_rolls': len(rolls.filtered(lambda r: r.result == 'fail')),
            })

    @api.depends('operator_ids.color')
    def _compute_tls(self):
        for inspection in self:
            colors = inspection.operator_ids.mapped('color')
            inspection.green_count = colors.count('green')
            inspection.yellow_count = colors.count('yellow')
            inspection.red_count = colors.count('red')
            if not colors:
                inspection.line_color = False
            elif 'red' in colors:
                inspection.line_color = 'red'
            elif 'yellow' in colors:
                inspection.line_color = 'yellow'
            else:
                inspection.line_color = 'green'

    @api.depends('hour_ids.checked_qty', 'hour_ids.defective_qty', 'hour_ids.rework_ok_qty', 'hour_ids.reject_qty')
    def _compute_hours(self):
        for inspection in self:
            hours = inspection.hour_ids
            checked = sum(hours.mapped('checked_qty'))
            defective = sum(hours.mapped('defective_qty'))
            inspection.rework_ok_qty = sum(hours.mapped('rework_ok_qty'))
            inspection.reject_qty = sum(hours.mapped('reject_qty'))
            inspection.fpy = (checked - defective) * 100.0 / checked if checked else 0.0

    @api.depends('carton_total', 'carton_ids.result')
    def _compute_cartons(self):
        for inspection in self:
            inspection.cartons_to_open = math.ceil(math.sqrt(inspection.carton_total)) if inspection.carton_total else 0
            inspection.cartons_checked = len(inspection.carton_ids)
            inspection.cartons_failed = len(inspection.carton_ids.filtered(lambda c: c.result == 'fail'))

    @api.depends(
        'state', 'stage', 'check_failed_critical', 'item_ids', 'item_rejected', 'roll_ids', 'points_per_100',
        'acceptance_points', 'test_ids.result', 'test_failed', 'total_checked', 'total_defects', 'defect_rate',
        'max_defect_pct', 'measure_out', 'critical_found', 'major_found', 'minor_found', 'critical_re', 'major_re',
        'minor_re', 'operator_ids', 'red_count', 'dhu', 'target_dhu', 'carton_ids', 'cartons_failed')
    def _compute_result(self):
        for inspection in self:
            if inspection.state in ('draft', 'cancel'):
                inspection.result = 'pending'
                continue
            judged, failed = inspection._judge()
            inspection.result = 'fail' if failed else ('pass' if judged else 'pending')

    def _judge(self):
        """(judged, failed) of one inspection by the rules of its stage."""
        self.ensure_one()
        stage = self.stage
        failed = bool(self.check_failed_critical)
        judged = failed
        tested = any(test.result != 'pending' for test in self.test_ids)
        if stage == 'incoming':
            judged |= bool(self.item_ids) or tested
            failed |= bool(self.item_rejected or self.critical_found or self.test_failed)
        elif stage == 'fabric':
            judged |= bool(self.roll_ids) or tested
            failed |= bool(self.roll_ids and self.points_per_100 > self.acceptance_points)
            failed |= bool(self.test_failed)
        elif stage == 'cutting':
            judged |= bool(self.total_checked)
            failed |= bool(self.total_checked and self.defect_rate > self.max_defect_pct)
            failed |= bool(self.measure_out or self.critical_found)
        elif stage == 'inline':
            judged |= bool(self.operator_ids)
            failed |= bool(self.red_count or self.critical_found)
            failed |= bool(self.total_checked and self.dhu > self.target_dhu)
        elif stage in ('endline', 'finishing'):
            judged |= bool(self.total_checked)
            failed |= bool(self.critical_found)
            failed |= bool(self.total_checked and self.dhu > self.target_dhu)
        elif stage == 'final':
            judged |= bool(self.total_checked or self.total_defects) or tested
            failed |= bool(self.critical_found >= max(self.critical_re, 1))
            failed |= bool(self.major_re and self.major_found >= self.major_re)
            failed |= bool(self.minor_re and self.minor_found >= self.minor_re)
            failed |= bool(self.test_failed)
        elif stage == 'packing':
            judged |= bool(self.carton_ids)
            failed |= bool(self.cartons_failed or self.critical_found)
        return judged, failed

    def _compute_alert_count(self):
        counts = dict(self.env['qm.alert']._read_group([('inspection_id', 'in', self.ids)], ['inspection_id'], ['__count']))
        for inspection in self:
            inspection.alert_count = counts.get(inspection, 0)

    def _compute_reinspection_count(self):
        counts = dict(self._read_group([('origin_id', 'in', self.ids)], ['origin_id'], ['__count']))
        for inspection in self:
            inspection.reinspection_count = counts.get(inspection, 0)

    def _flow_metric(self, stage):
        """One line on what the closed inspections of a stage found (flow tracker)."""
        if not self:
            return ''
        _ = self.env._
        if stage == 'incoming':
            return _('%(lots)s materials · %(rejected)s rejected',
                     lots=sum(self.mapped('item_count')), rejected=sum(self.mapped('item_rejected')))
        if stage == 'fabric':
            length = sum(self.mapped('total_length'))
            points = sum(i.points_per_100 * i.total_length for i in self) / length if length else 0.0
            return _('%(points)s pts / 100 yd² · %(rolls)s rolls',
                     points='%.1f' % points, rolls=sum(self.mapped('roll_count')))
        checked = sum(self.mapped('total_checked'))
        if stage == 'cutting':
            defective = sum(self.mapped('total_defective'))
            return _('Defective %s %%', '%.1f' % (defective * 100.0 / checked if checked else 0.0))
        if stage in DHU_STAGES:
            defects = sum(self.mapped('total_defects'))
            return _('DHU %s', '%.2f' % (defects * 100.0 / checked if checked else 0.0))
        last = self.sorted(lambda i: (i.date, i.id))[-1]
        if stage == 'final':
            return _('Major %(major)s / Re %(re)s · Minor %(minor)s / Re %(mre)s',
                     major=last.major_found, re=last.major_re, minor=last.minor_found, mre=last.minor_re)
        if stage == 'packing':
            return _('%(checked)s cartons · %(failed)s failed', checked=last.cartons_checked, failed=last.cartons_failed)
        return ''

    @api.model
    def get_page_view_ids(self):
        """View ids of the stage pages (quality_modern list_pages.js): "<stage>_list"…"""
        def ref(xmlid):
            record = self.env.ref('quality_modern.%s' % xmlid, raise_if_not_found=False)
            return record.id if record else False
        ids = {}
        form, kanban, search = ref('qm_inspection_view_form'), ref('qm_inspection_view_kanban'), ref('qm_inspection_view_search')
        for stage, _label in STAGES:
            ids.update({
                '%s_list' % stage: ref('qm_inspection_view_list_%s' % stage) or ref('qm_inspection_view_list'),
                '%s_form' % stage: form,
                '%s_kanban' % stage: kanban,
                '%s_search' % stage: search,
            })
        return ids

    # ------------------------------------------------------------------ actions

    def action_start(self):
        for inspection in self.filtered(lambda i: i.state == 'draft'):
            vals = {'state': 'progress'}
            if inspection.stage in AQL_STAGES and not inspection.checked_qty and inspection.sample_size:
                vals['checked_qty'] = inspection.sample_size
            inspection.write(vals)
        return True

    def action_all_ok(self):
        """Every checklist item not answered yet is OK."""
        self.check_ids.filtered(lambda c: c.result == 'todo').write({'result': 'pass'})
        return True

    def _check_can_close(self):
        self.ensure_one()
        _ = self.env._
        problems = []
        if self.check_todo:
            problems.append(_('Answer every checklist item (OK, Not OK or N/A): %s left.', self.check_todo))
        if self.test_pending:
            problems.append(_('Enter the result of every test: %s left.', self.test_pending))
        stage = self.stage
        if stage == 'incoming' and not self.item_ids:
            problems.append(_('Add the materials received (or take them from the receipt).'))
        elif stage == 'fabric' and not self.roll_ids and not self.test_ids:
            problems.append(_('Add the rolls inspected or the tests made.'))
        elif stage == 'inline' and not self.operator_ids:
            problems.append(_('Add the operators checked in this round.'))
        elif stage == 'endline' and not self.total_checked:
            problems.append(_('Enter the pieces checked, hour by hour.'))
        elif stage in ('cutting', 'finishing') and not self.checked_qty:
            problems.append(_('Enter the number of pieces checked.'))
        elif stage == 'final':
            if not self.lot_size:
                problems.append(_('Enter the lot (shipment) quantity: it sets the AQL sample.'))
            elif self.checked_qty < self.sample_size:
                problems.append(_('Check at least the AQL sample: %(sample)s pieces (code letter %(letter)s).',
                                  sample=self.sample_size, letter=self.code_letter))
        elif stage == 'packing':
            if not self.carton_ids:
                problems.append(_('Add the cartons opened.'))
            elif self.cartons_checked < self.cartons_to_open:
                problems.append(_('Open at least %(n)s cartons (√ of %(total)s): %(done)s checked.',
                                  n=self.cartons_to_open, total=self.carton_total, done=self.cartons_checked))
        if problems:
            raise UserError(_('%(name)s cannot be closed yet:\n%(problems)s',
                              name=self.name, problems='\n'.join('• %s' % p for p in problems)))

    def action_done(self):
        for inspection in self:
            if inspection.state == 'draft':
                inspection.action_start()
            inspection._check_can_close()
            inspection.write({'state': 'done'})
            result = dict(self._fields['result'].selection).get(inspection.result)
            inspection.message_post(body=self.env._(
                '%(stage)s closed: %(result)s — %(defects)s defects on %(pieces)s pieces checked.',
                stage=STAGE_LABELS[inspection.stage], result=result, defects=inspection.total_defects,
                pieces=inspection.total_checked))
            if inspection.result == 'fail':
                inspection._raise_alert()
        return True

    def action_reset(self):
        self.write({'state': 'draft'})
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def _alert_values(self):
        self.ensure_one()
        worst = self.defect_ids.sorted(lambda d: (d.severity != 'critical', d.severity != 'major', -d.qty))[:1]
        critical = bool(self.critical_found or self.check_failed_critical)
        return {
            'inspection_id': self.id,
            'plan_id': self.plan_id.id,
            'title': self.env._('%(stage)s failed: %(name)s', stage=STAGE_LABELS[self.stage], name=self.name),
            'product_id': self.product_id.id,
            'partner_id': self.vendor_id.id if self.stage in RECEIPT_STAGES and self.vendor_id else self.partner_id.id,
            'line_id': self.line_id.id,
            'production_id': self.production_id.id,
            'picking_id': self.picking_id.id,
            'lot_id': self.lot_id.id,
            'defect_id': worst.defect_id.id,
            'severity': 'critical' if critical else (worst.severity or 'major'),
            'priority': '2' if critical else '1',
            'affected_qty': self.total_defective or self.item_rejected or self.rejected_rolls or self.cartons_failed,
            'user_id': (self.plan_id.user_id or self.inspector_id or self.env.user).id,
        }

    def _raise_alert(self):
        """A failed inspection opens an alert (CAPA) for the plan's QA responsible."""
        for inspection in self:
            if inspection.alert_ids.filtered(lambda a: not a.done):
                continue
            alert = self.env['qm.alert'].create(inspection._alert_values())
            alert.activity_schedule(
                'mail.mail_activity_data_todo', user_id=alert.user_id.id,
                summary=self.env._('Find the root cause and act: %s', alert.title))
        return True

    def action_create_alert(self):
        self.ensure_one()
        context = {'default_%s' % name: value for name, value in self._alert_values().items()}
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.alert',
            'views': [[False, 'form']],
            'target': 'current',
            'context': context,
        }

    def action_reinspect(self):
        """Inspect again after rework: a new inspection of the same stage and goods."""
        self.ensure_one()
        copy = self.copy({
            'origin_id': self.id,
            'date': fields.Datetime.now(),
            'checked_qty': 0,
            'defective_qty': 0,
            'inspector_id': self.env.user.id,
            'check_ids': [Command.create({'sequence': c.sequence, 'name': c.name, 'critical': c.critical,
                                          'instructions': c.instructions}) for c in self.check_ids],
            'test_ids': [Command.create({'sequence': t.sequence, 'method_id': t.method_id.id,
                                         'min_value': t.min_value, 'max_value': t.max_value}) for t in self.test_ids],
            'measure_ids': [Command.create({'sequence': m.sequence, 'pom': m.pom, 'size': m.size, 'spec': m.spec,
                                            'tol_minus': m.tol_minus, 'tol_plus': m.tol_plus})
                            for m in self.measure_ids],
            'item_ids': [Command.create({'product_id': i.product_id.id, 'description': i.description,
                                         'received_qty': i.received_qty}) for i in self.item_ids],
            'operator_ids': [Command.create({'employee_id': o.employee_id.id, 'operation': o.operation,
                                             'machine_no': o.machine_no}) for o in self.operator_ids],
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.inspection',
            'views': [[False, 'form']],
            'res_id': copy.id,
            'target': 'current',
        }

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('inspection_id', '=', self.id)]
        action['context'] = {'default_inspection_id': self.id, 'default_plan_id': self.plan_id.id}
        return action

    def action_view_reinspections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_inspection_window')
        action['domain'] = [('origin_id', '=', self.id)]
        return action

    def action_open_plan(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.plan',
            'views': [[False, 'form']],
            'res_id': self.plan_id.id,
            'target': 'current',
        }
