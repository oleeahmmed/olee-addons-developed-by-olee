import math

from odoo import api, fields, models
from odoo.exceptions import UserError

from . import aql
from .qm_defect import DEFECT_AREAS, SEVERITIES

INSPECTION_TYPES = [
    ('incoming', 'Incoming (Trims / Accessories)'),
    ('inline', 'Inline (Sewing)'),
    ('endline', 'End-line'),
    ('pre_final', 'Pre-final'),
    ('final', 'Final / Pre-shipment'),
]
# inspections judged on an AQL sample; the others on the line's DHU target
AQL_TYPES = ('incoming', 'pre_final', 'final')


class QmInspection(models.Model):
    """A garment inspection: AQL (ISO 2859-1) for incoming / pre-final / final lots,
    DHU (defects per hundred units) for inline and end-line checks on a sewing line."""
    _name = 'qm.inspection'
    _description = 'Quality Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    inspection_type = fields.Selection(INSPECTION_TYPES, string='Type', required=True, default='final',
                                       tracking=True, index=True)
    use_aql = fields.Boolean(compute='_compute_use_aql')
    state = fields.Selection(
        [('draft', 'Draft'), ('progress', 'In Progress'), ('done', 'Done'), ('cancel', 'Cancelled')],
        default='draft', required=True, tracking=True, copy=False, index=True)
    result = fields.Selection([('pending', 'Pending'), ('pass', 'Passed'), ('fail', 'Failed')],
                              compute='_compute_result', store=True, tracking=True, index=True)
    date = fields.Datetime(default=fields.Datetime.now, required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    inspector_id = fields.Many2one('res.users', string='Inspector', default=lambda self: self.env.user,
                                   domain="[('share', '=', False)]", tracking=True)
    team_id = fields.Many2one('qm.team', string='Team', check_company=True)
    partner_id = fields.Many2one('res.partner', string='Buyer / Vendor', tracking=True)
    product_id = fields.Many2one('product.product', string='Style / Product', check_company=True, tracking=True)
    style_ref = fields.Char(string='Style No.')
    buyer_po = fields.Char(string='Buyer PO')
    color = fields.Char(string='Colour')
    sizes = fields.Char(string='Sizes')
    line_id = fields.Many2one('qm.line', string='Line / Section')
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True)
    picking_id = fields.Many2one('stock.picking', string='Transfer', check_company=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / Serial', check_company=True,
                             domain="[('product_id', '=', product_id)]")

    # ---- AQL sampling ----------------------------------------------------
    lot_size = fields.Integer(string='Lot / Order Qty', tracking=True,
                              help='Pieces offered for inspection (the whole shipment for a final inspection).')
    level = fields.Selection([('I', 'I'), ('II', 'II'), ('III', 'III')], string='Inspection Level',
                             default='II', required=True)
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

    # ---- what was found --------------------------------------------------
    checked_qty = fields.Integer(string='Pieces Checked',
                                 help='AQL: defaults to the sample size. Inline / end-line: pieces checked.')
    defective_pieces = fields.Integer(string='Defective Pieces')
    defect_ids = fields.One2many('qm.inspection.defect', 'inspection_id', string='Defects', copy=False)
    measure_ids = fields.One2many('qm.inspection.measure', 'inspection_id', string='Measurements', copy=True)
    critical_found = fields.Integer(compute='_compute_found', store=True)
    major_found = fields.Integer(compute='_compute_found', store=True)
    minor_found = fields.Integer(compute='_compute_found', store=True)
    total_defects = fields.Integer(compute='_compute_found', store=True)
    measure_out = fields.Integer(string='Out of Tolerance', compute='_compute_measure_out', store=True)
    dhu = fields.Float(string='DHU', compute='_compute_rates', store=True, digits=(16, 2),
                       help='Defects per hundred units: total defects × 100 / pieces checked.')
    defect_rate = fields.Float(string='Defective %', compute='_compute_rates', store=True, digits=(16, 2),
                               help='Defective pieces × 100 / pieces checked.')
    target_dhu = fields.Float(string='Target DHU', compute='_compute_target_dhu', store=True, readonly=False)

    # ---- final inspection: cartons and packing -----------------------------
    carton_qty = fields.Integer(string='Total Cartons')
    cartons_to_open = fields.Integer(compute='_compute_cartons_to_open',
                                     help='√ total cartons, rounded up: the usual carton audit sample.')
    cartons_opened = fields.Integer()
    check_shipping_mark = fields.Boolean(string='Shipping Marks OK')
    check_packing = fields.Boolean(string='Packing / Assortment OK')
    check_labels = fields.Boolean(string='Labels & Hangtags OK')
    check_shade = fields.Boolean(string='Shade / Colour OK')
    check_barcode = fields.Boolean(string='Barcode Scan OK')

    note = fields.Html(string='Inspector Remarks')
    alert_ids = fields.One2many('qm.alert', 'inspection_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.inspection') or 'New'
        return super().create(vals_list)

    def _compute_display_name(self):
        for inspection in self:
            label = inspection.style_ref or inspection.product_id.display_name
            inspection.display_name = ' - '.join(part for part in (inspection.name, label) if part)

    @api.depends('inspection_type')
    def _compute_use_aql(self):
        for inspection in self:
            inspection.use_aql = inspection.inspection_type in AQL_TYPES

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

    @api.onchange('sample_size', 'inspection_type')
    def _onchange_sample_size(self):
        if self.use_aql and self.sample_size:
            self.checked_qty = self.sample_size

    @api.depends('defect_ids.qty', 'defect_ids.severity')
    def _compute_found(self):
        for inspection in self:
            found = {'critical': 0, 'major': 0, 'minor': 0}
            for line in inspection.defect_ids:
                found[line.severity] = found.get(line.severity, 0) + line.qty
            inspection.critical_found = found['critical']
            inspection.major_found = found['major']
            inspection.minor_found = found['minor']
            inspection.total_defects = sum(found.values())

    @api.depends('measure_ids.within_tolerance', 'measure_ids.actual')
    def _compute_measure_out(self):
        for inspection in self:
            inspection.measure_out = len(inspection.measure_ids.filtered(lambda m: m.measured and not m.within_tolerance))

    @api.depends('total_defects', 'defective_pieces', 'checked_qty')
    def _compute_rates(self):
        for inspection in self:
            checked = inspection.checked_qty
            inspection.dhu = inspection.total_defects * 100.0 / checked if checked else 0.0
            inspection.defect_rate = inspection.defective_pieces * 100.0 / checked if checked else 0.0

    @api.depends('line_id')
    def _compute_target_dhu(self):
        for inspection in self:
            if inspection.line_id:
                inspection.target_dhu = inspection.line_id.target_dhu
            elif not inspection.target_dhu:
                inspection.target_dhu = 5.0

    @api.depends('state', 'inspection_type', 'critical_found', 'major_found', 'minor_found', 'critical_re',
                 'major_re', 'minor_re', 'dhu', 'target_dhu', 'checked_qty')
    def _compute_result(self):
        for inspection in self:
            if inspection.state == 'draft' or (not inspection.checked_qty and not inspection.total_defects):
                inspection.result = 'pending'
            elif inspection.inspection_type in AQL_TYPES:
                failed = (
                    inspection.critical_found >= max(inspection.critical_re, 1)
                    or (inspection.major_re and inspection.major_found >= inspection.major_re)
                    or (inspection.minor_re and inspection.minor_found >= inspection.minor_re)
                )
                inspection.result = 'fail' if failed else 'pass'
            else:
                failed = inspection.critical_found or inspection.dhu > inspection.target_dhu
                inspection.result = 'fail' if failed else 'pass'

    @api.depends('carton_qty')
    def _compute_cartons_to_open(self):
        for inspection in self:
            inspection.cartons_to_open = math.ceil(math.sqrt(inspection.carton_qty)) if inspection.carton_qty else 0

    def _compute_alert_count(self):
        for inspection in self:
            inspection.alert_count = len(inspection.alert_ids)

    @api.onchange('production_id')
    def _onchange_production(self):
        production = self.production_id
        if production:
            self.product_id = production.product_id
            self.lot_size = int(production.product_qty)

    @api.onchange('picking_id')
    def _onchange_picking(self):
        picking = self.picking_id
        if picking:
            self.partner_id = picking.partner_id
            products = picking.move_ids.product_id
            if len(products) == 1:
                self.product_id = products
            self.lot_size = int(sum(picking.move_ids.mapped('product_uom_qty')))

    # ---- actions --------------------------------------------------------

    def action_start(self):
        for inspection in self:
            vals = {'state': 'progress'}
            if inspection.use_aql and not inspection.checked_qty:
                vals['checked_qty'] = inspection.sample_size
            inspection.write(vals)
        return True

    def action_done(self):
        for inspection in self:
            if not inspection.checked_qty:
                raise UserError(self.env._('Enter the number of pieces checked of %s.', inspection.name))
            inspection.write({'state': 'done'})
            result = dict(self._fields['result'].selection).get(inspection.result)
            inspection.message_post(body=self.env._(
                'Inspection closed: %(result)s — %(defects)s defects on %(pieces)s pieces (DHU %(dhu)s).',
                result=result, defects=inspection.total_defects, pieces=inspection.checked_qty,
                dhu='%.2f' % inspection.dhu))
        return True

    def action_reset(self):
        self.write({'state': 'draft'})
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_create_alert(self):
        self.ensure_one()
        worst = self.defect_ids.sorted(lambda d: (d.severity != 'critical', d.severity != 'major', -d.qty))[:1]
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.alert',
            'views': [[False, 'form']],
            'target': 'current',
            'context': {
                'default_inspection_id': self.id,
                'default_title': self.env._('%(type)s inspection failed: %(name)s',
                                            type=dict(INSPECTION_TYPES)[self.inspection_type], name=self.name),
                'default_product_id': self.product_id.id,
                'default_partner_id': self.partner_id.id,
                'default_line_id': self.line_id.id,
                'default_team_id': self.team_id.id,
                'default_production_id': self.production_id.id,
                'default_picking_id': self.picking_id.id,
                'default_defect_id': worst.defect_id.id,
                'default_severity': worst.severity or 'major',
                'default_priority': '2' if self.critical_found else '1',
            },
        }

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('inspection_id', '=', self.id)]
        action['context'] = {'default_inspection_id': self.id}
        return action


class QmInspectionDefect(models.Model):
    _name = 'qm.inspection.defect'
    _description = 'Inspection Defect'
    _order = 'inspection_id, sequence, id'

    sequence = fields.Integer(default=10)
    inspection_id = fields.Many2one('qm.inspection', required=True, ondelete='cascade', index=True)
    defect_id = fields.Many2one('qm.defect', string='Defect', required=True)
    area = fields.Selection(DEFECT_AREAS, related='defect_id.area', store=True)
    severity = fields.Selection(SEVERITIES, compute='_compute_severity', store=True, readonly=False, required=True,
                                precompute=True)
    qty = fields.Integer(string='Qty', default=1, required=True)
    size = fields.Char()
    location = fields.Char(help='Where on the garment, e.g. "left sleeve", "back neck".')
    note = fields.Char()
    picture = fields.Image(max_width=1024, max_height=1024)

    @api.depends('defect_id')
    def _compute_severity(self):
        for line in self:
            line.severity = line.defect_id.severity or line.severity or 'major'

    _qty_positive = models.Constraint('CHECK(qty >= 0)', 'Defect quantities cannot be negative.')


class QmInspectionMeasure(models.Model):
    """One point of measure (POM) of the measurement chart, for one size."""
    _name = 'qm.inspection.measure'
    _description = 'Inspection Measurement'
    _order = 'inspection_id, sequence, id'

    sequence = fields.Integer(default=10)
    inspection_id = fields.Many2one('qm.inspection', required=True, ondelete='cascade', index=True)
    pom = fields.Char(string='Point of Measure', required=True)
    size = fields.Char()
    spec = fields.Float(string='Spec', digits=(16, 2))
    tol_minus = fields.Float(string='Tol −', digits=(16, 2))
    tol_plus = fields.Float(string='Tol +', digits=(16, 2))
    actual = fields.Float(digits=(16, 2))
    measured = fields.Boolean(compute='_compute_deviation', store=True)
    deviation = fields.Float(compute='_compute_deviation', store=True, digits=(16, 2))
    within_tolerance = fields.Boolean(string='OK', compute='_compute_deviation', store=True)

    @api.depends('spec', 'tol_minus', 'tol_plus', 'actual')
    def _compute_deviation(self):
        for line in self:
            line.measured = bool(line.actual)
            line.deviation = line.actual - line.spec if line.actual else 0.0
            line.within_tolerance = not line.actual or (-abs(line.tol_minus) <= line.deviation <= abs(line.tol_plus))
