from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from .constants import FLOW_STAGES_ORDER, FLOW_STEPS, STAGE_LABELS, STAGES
from .qm_requirement import REQUIREMENT_FIELDS, REQUIREMENT_LINES

STEP_STATUSES = [('todo', 'Not started'), ('progress', 'In progress'), ('pass', 'Passed'), ('fail', 'Failed')]


class QmPlan(models.Model):
    """Step 1 of the flow: one order's (style's) quality plan.

    What the buyer wants for this order (AQL, defect criteria, measurement chart, tests,
    checklists, packing), copied from the buyer's standard and adjusted. Every inspection of
    steps 2-9 belongs to a plan and follows it; the plan shows where the order stands, from
    incoming fabric to the shipment, and (when asked) holds the delivery until the final
    inspection and the packing check have passed."""
    _name = 'qm.plan'
    _inherit = ['qm.requirement.mixin', 'mail.thread', 'mail.activity.mixin']
    _description = 'Quality Plan'
    _order = 'id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    state = fields.Selection(
        [('draft', 'Draft'), ('approved', 'Approved'), ('running', 'In Production'), ('done', 'Shipped'),
         ('cancel', 'Cancelled')],
        default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    standard_id = fields.Many2one('qm.standard', string='Buyer Standard', tracking=True,
                                  domain="['|', ('partner_id', '=', False), ('partner_id', '=', partner_id)]")
    partner_id = fields.Many2one('res.partner', string='Buyer', required=True, tracking=True, index=True)
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', check_company=True, tracking=True,
                                    index='btree_not_null')
    product_id = fields.Many2one('product.product', string='Style / Product', check_company=True, tracking=True)
    style_ref = fields.Char(string='Style No.', tracking=True)
    buyer_po = fields.Char(string='Buyer PO')
    order_qty = fields.Integer(string='Order Qty (pcs)')
    ship_date = fields.Date(string='Ship Date', tracking=True)
    colors = fields.Char(string='Colours')
    sizes = fields.Char(string='Sizes')
    user_id = fields.Many2one('res.users', string='QA Responsible', default=lambda self: self.env.user,
                              domain="[('share', '=', False)]", tracking=True)
    block_shipment = fields.Boolean(
        string='Hold Shipment Until Passed', default=True,
        help='Deliveries of the sales order cannot be validated before the final inspection (AQL) and '
             'the packing check of this plan have passed.')
    test_ids = fields.One2many('qm.requirement.test', 'plan_id', string='Testing Requirements', copy=True)
    check_ids = fields.One2many('qm.requirement.check', 'plan_id', string='Checklists', copy=True)
    defect_ids = fields.One2many('qm.requirement.defect', 'plan_id', string='Defect Criteria', copy=True)
    measure_ids = fields.One2many('qm.requirement.measure', 'plan_id', string='Measurement Chart', copy=True)
    note = fields.Html(string='Notes')

    inspection_ids = fields.One2many('qm.inspection', 'plan_id', string='Inspections')
    alert_ids = fields.One2many('qm.alert', 'plan_id', string='Alerts')
    production_ids = fields.One2many('mrp.production', 'qm_plan_id', string='Manufacturing Orders')
    inspection_count = fields.Integer(compute='_compute_counts')
    alert_count = fields.Integer(compute='_compute_counts', string='Open Alerts')
    production_count = fields.Integer(compute='_compute_counts')

    # where the order stands (stored: lists, tiles and the overview filter on them)
    progress = fields.Integer(compute='_compute_flow_state', store=True, string='Progress (%)')
    has_failure = fields.Boolean(compute='_compute_flow_state', store=True, string='Failing Stage')
    shipment_status = fields.Selection(
        [('open', 'Not cleared'), ('cleared', 'Cleared to ship')], compute='_compute_flow_state', store=True,
        string='Shipment')
    current_stage = fields.Selection(STAGES, compute='_compute_flow_state', store=True, string='Next Step',
                                     help='The first stage not passed yet.')
    flow_data = fields.Json(compute='_compute_flow_data', string='Quality Flow')

    # ------------------------------------------------------------------ create / defaults

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.plan') or 'New'
            if not vals.get('standard_id') and vals.get('partner_id'):
                standard = self._standard_of(self.env['res.partner'].browse(vals['partner_id']))
                if standard:
                    vals['standard_id'] = standard.id
            standard = self.env['qm.standard'].browse(vals.get('standard_id'))
            for name, value in self._requirements_from(standard).items():
                vals.setdefault(name, value)
        return super().create(vals_list)

    @api.model
    def _standard_of(self, partner):
        partner = partner.commercial_partner_id
        return self.env['qm.standard'].search(
            [('partner_id', 'in', (partner | partner.child_ids).ids)], limit=1)

    @api.model
    def _requirements_from(self, standard):
        """Settings and lines of a standard (or of the libraries when there is none) as plan values."""
        values = {}
        if standard:
            values.update(standard._convert_to_write({name: standard[name] for name in REQUIREMENT_FIELDS}))
            for name in REQUIREMENT_LINES:
                values[name] = [Command.create(line) for line in standard[name]._values_for_plan()]
        else:
            items = self.env['qm.checklist.item'].search([])
            values['check_ids'] = [
                Command.create({'stage': item.stage, 'name': item.name, 'critical': item.critical,
                                'instructions': item.instructions, 'sequence': item.sequence})
                for item in items
            ]
        return values

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        if self.partner_id and not self.standard_id:
            self.standard_id = self._standard_of(self.partner_id)

    @api.onchange('standard_id')
    def _onchange_standard_id(self):
        if self.standard_id:
            values = self._requirements_from(self.standard_id)
            for name in REQUIREMENT_LINES:
                values[name] = [Command.clear()] + values[name]
            self.update(values)

    @api.onchange('sale_order_id')
    def _onchange_sale_order_id(self):
        order = self.sale_order_id
        if not order:
            return
        self.partner_id = order.partner_id.commercial_partner_id
        self.buyer_po = order.client_order_ref or self.buyer_po
        lines = order.order_line.filtered(lambda l: not l.display_type and l.product_id.type != 'service')
        self.order_qty = int(sum(lines.mapped('product_uom_qty')))
        products = lines.product_id
        if len(products) == 1:
            self.product_id = products
        templates = products.product_tmpl_id
        if len(templates) == 1 and not self.style_ref:
            self.style_ref = templates.default_code or templates.name
        ship_date = order.commitment_date or order.expected_date
        if ship_date:
            self.ship_date = ship_date.date()

    def _compute_display_name(self):
        for plan in self:
            label = plan.style_ref or plan.product_id.display_name or plan.partner_id.display_name
            plan.display_name = ' - '.join(part for part in (plan.name, label) if part)

    def _compute_counts(self):
        inspections = dict(self.env['qm.inspection']._read_group(
            [('plan_id', 'in', self.ids), ('state', '!=', 'cancel')], ['plan_id'], ['__count']))
        alerts = dict(self.env['qm.alert']._read_group(
            [('plan_id', 'in', self.ids), ('done', '=', False)], ['plan_id'], ['__count']))
        productions = dict(self.env['mrp.production']._read_group(
            [('qm_plan_id', 'in', self.ids)], ['qm_plan_id'], ['__count']))
        for plan in self:
            plan.inspection_count = inspections.get(plan, 0)
            plan.alert_count = alerts.get(plan, 0)
            plan.production_count = productions.get(plan, 0)

    # ------------------------------------------------------------------ the flow

    def _stage_summary(self):
        """{stage: {...}} of one plan: counts and status of each inspection stage.

        A stage has failed while its last closed inspection failed (until a re-inspection
        passes); it is in progress while an inspection is open; it has passed when its last
        closed inspection passed."""
        self.ensure_one()
        inspections = self.inspection_ids.filtered(lambda i: i.state != 'cancel')
        summary = {}
        for stage, _label in STAGES:
            records = inspections.filtered(lambda i: i.stage == stage)
            done = records.filtered(lambda i: i.state == 'done').sorted(lambda i: (i.date, i.id))
            opened = records.filtered(lambda i: i.state in ('draft', 'progress'))
            last = done[-1:] if done else done
            if last and last.result == 'fail':
                status = 'fail'
            elif opened:
                status = 'progress'
            elif last:
                status = 'pass'
            else:
                status = 'todo'
            summary[stage] = {
                'status': status,
                'records': records,
                'done': done,
                'open': opened,
                'passed': len(done.filtered(lambda i: i.result == 'pass')),
                'failed': len(done.filtered(lambda i: i.result == 'fail')),
            }
        return summary

    @api.depends('state', 'inspection_ids.state', 'inspection_ids.result', 'inspection_ids.stage',
                 'inspection_ids.date')
    def _compute_flow_state(self):
        for plan in self:
            if not plan.id:
                plan.update({'progress': 0, 'has_failure': False, 'shipment_status': 'open',
                             'current_stage': False})
                continue
            summary = plan._stage_summary()
            passed = sum(1 for stage in summary.values() if stage['status'] == 'pass')
            steps = passed + (1 if plan.state not in ('draft', 'cancel') else 0)
            plan.progress = round(steps * 100 / len(FLOW_STEPS))
            plan.has_failure = any(stage['status'] == 'fail' for stage in summary.values())
            cleared = summary['final']['status'] == 'pass' and summary['packing']['status'] == 'pass'
            plan.shipment_status = 'cleared' if cleared else 'open'
            plan.current_stage = next(
                (stage for stage in FLOW_STAGES_ORDER if summary[stage]['status'] != 'pass'), False)

    @api.depends('state', 'inspection_ids.state', 'inspection_ids.result', 'inspection_ids.stage',
                 'inspection_ids.date', 'alert_ids.stage_id')
    def _compute_flow_data(self):
        for plan in self:
            plan.flow_data = plan._flow_steps() if plan.id else plan._flow_steps(empty=True)

    def _flow_steps(self, empty=False):
        """The 9 steps for the flow tracker (field widget qm_flow, overview, report)."""
        self.ensure_one()
        summary = {} if empty else self._stage_summary()
        steps = []
        for number, (key, label, short, icon) in enumerate(FLOW_STEPS, start=1):
            if key == 'plan':
                status = 'pass' if self.state in ('approved', 'running', 'done') else 'progress'
                facts = [
                    self.env._('AQL %(major)s / %(minor)s', major=self.aql_major, minor=self.aql_minor),
                    self.env._('%(tests)s tests · %(pom)s POM', tests=len(self.test_ids), pom=len(self.measure_ids)),
                ]
                steps.append({'key': key, 'step': number, 'label': label, 'short': short, 'icon': icon,
                              'status': status, 'facts': facts, 'count': 0, 'open': 0, 'passed': 0, 'failed': 0})
                continue
            info = summary.get(key) or {'status': 'todo', 'records': [], 'open': [], 'passed': 0, 'failed': 0,
                                        'done': self.env['qm.inspection']}
            facts = []
            done = info['done']
            if done:
                facts.append(done._flow_metric(key))
            if info['failed'] or info['passed']:
                facts.append(self.env._('%(passed)s passed · %(failed)s failed',
                                        passed=info['passed'], failed=info['failed']))
            if info['open']:
                facts.append(self.env._('%s open', len(info['open'])))
            steps.append({
                'key': key, 'step': number, 'label': label, 'short': short, 'icon': icon,
                'status': info['status'], 'facts': [fact for fact in facts if fact],
                'count': len(info['records']), 'open': len(info['open']),
                'passed': info['passed'], 'failed': info['failed'],
            })
        return steps

    # ------------------------------------------------------------------ actions

    def action_approve(self):
        for plan in self:
            if plan.state != 'draft':
                continue
            if not plan.aql_major:
                raise UserError(self.env._('Set the AQL of %s before approving it.', plan.name))
            plan.state = 'running' if plan.inspection_ids else 'approved'
        return True

    def action_draft(self):
        self.filtered(lambda p: p.state in ('approved', 'cancel')).write({'state': 'draft'})
        return True

    def action_done(self):
        for plan in self:
            if plan.block_shipment and plan.shipment_status != 'cleared':
                raise UserError(self.env._(
                    '%s is not cleared to ship: the final inspection (AQL) and the packing check must pass first.',
                    plan.name))
        self.write({'state': 'done'})
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_reload_standard(self):
        """Copy the buyer standard again (settings and lines), e.g. after it was updated."""
        for plan in self:
            if not plan.standard_id:
                raise UserError(self.env._('Choose the buyer standard of %s first.', plan.name))
            values = self._requirements_from(plan.standard_id)
            for name in REQUIREMENT_LINES:
                values[name] = [Command.clear()] + values[name]
            plan.write(values)
        return True

    def _inspection_context(self, stage):
        self.ensure_one()
        return {
            'default_plan_id': self.id,
            'default_stage': stage,
            'default_partner_id': self.partner_id.id,
        }

    def action_open_stage(self, stage):
        """A step of the flow tracker: its inspections, or a new one when there is none."""
        self.ensure_one()
        if stage == 'plan':
            return False
        if stage not in STAGE_LABELS:
            raise UserError(self.env._('Unknown quality stage: %s', stage))
        inspections = self.inspection_ids.filtered(lambda i: i.stage == stage and i.state != 'cancel')
        if not inspections:
            return self.action_new_inspection(stage)
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_inspection_window')
        action.update({
            'name': '%s · %s' % (STAGE_LABELS[stage], self.name),
            'domain': [('plan_id', '=', self.id), ('stage', '=', stage)],
            'context': self._inspection_context(stage),
        })
        if len(inspections) == 1:
            action.update({'views': [(False, 'form')], 'res_id': inspections.id, 'view_mode': 'form'})
        return action

    def action_new_inspection(self, stage):
        self.ensure_one()
        if self.state in ('done', 'cancel'):
            raise UserError(self.env._('%s is closed: reopen it to add inspections.', self.name))
        return {
            'type': 'ir.actions.act_window',
            'name': STAGE_LABELS.get(stage, self.env._('Inspection')),
            'res_model': 'qm.inspection',
            'views': [(False, 'form')],
            'target': 'current',
            'context': self._inspection_context(stage),
        }

    def action_view_inspections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_inspection_window')
        action['domain'] = [('plan_id', '=', self.id)]
        action['context'] = {'default_plan_id': self.id, 'search_default_group_stage': 1}
        return action

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('plan_id', '=', self.id)]
        action['context'] = {'default_plan_id': self.id}
        return action

    def action_view_productions(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('mrp.mrp_production_action')
        action['domain'] = [('qm_plan_id', '=', self.id)]
        action['context'] = {'default_qm_plan_id': self.id}
        return action

    def action_view_sale_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'views': [(False, 'form')],
            'res_id': self.sale_order_id.id,
        }
