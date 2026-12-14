from odoo import api, fields, models
from odoo.exceptions import UserError

from .qm_point import TEST_TYPES

CHECK_STATES = [('none', 'To Do'), ('pass', 'Passed'), ('fail', 'Failed')]


class QmCheck(models.Model):
    """One check done on one transfer / manufacturing order (or on demand)."""
    _name = 'qm.check'
    _description = 'Quality Check'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    title = fields.Char(compute='_compute_from_point', store=True, readonly=False, precompute=True)
    point_id = fields.Many2one('qm.point', string='Control Point', check_company=True, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    team_id = fields.Many2one('qm.team', string='Team', compute='_compute_from_point', store=True,
                              readonly=False, precompute=True, check_company=True)
    user_id = fields.Many2one('res.users', string='Checked By', tracking=True)
    test_type = fields.Selection(TEST_TYPES, compute='_compute_from_point', store=True, readonly=False, precompute=True,
                                 required=True)
    quality_state = fields.Selection(CHECK_STATES, string='Status', default='none', required=True,
                                     tracking=True, copy=False, index=True)
    control_date = fields.Datetime(string='Checked On', copy=False, tracking=True)
    product_id = fields.Many2one('product.product', string='Product', check_company=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / Serial', check_company=True,
                             domain="[('product_id', '=', product_id)]")
    picking_id = fields.Many2one('stock.picking', string='Transfer', check_company=True, index=True)
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True, index=True)
    partner_id = fields.Many2one('res.partner', string='Partner', compute='_compute_partner', store=True,
                                 readonly=False)
    measure = fields.Float(digits='Quality Tests', tracking=True)
    norm = fields.Float(compute='_compute_from_point', store=True, readonly=False, precompute=True, digits='Quality Tests')
    tolerance_min = fields.Float(compute='_compute_from_point', store=True, readonly=False, precompute=True, digits='Quality Tests')
    tolerance_max = fields.Float(compute='_compute_from_point', store=True, readonly=False, precompute=True, digits='Quality Tests')
    norm_unit = fields.Char(compute='_compute_from_point', store=True, readonly=False, precompute=True)
    measure_success = fields.Selection(
        [('none', 'No measure'), ('pass', 'Within tolerance'), ('fail', 'Out of tolerance')],
        compute='_compute_measure_success')
    instructions = fields.Html(related='point_id.instructions')
    failure_message = fields.Html(related='point_id.failure_message')
    note = fields.Html(string='Notes')
    picture = fields.Image(max_width=1024, max_height=1024)
    alert_ids = fields.One2many('qm.alert', 'check_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.check') or 'New'
        return super().create(vals_list)

    @api.depends('point_id')
    def _compute_from_point(self):
        for check in self:
            point = check.point_id
            if not point:
                check.test_type = check.test_type or 'pass_fail'
                continue
            check.title = point.title
            check.team_id = point.team_id
            check.test_type = point.test_type
            check.norm = point.norm
            check.tolerance_min = point.tolerance_min
            check.tolerance_max = point.tolerance_max
            check.norm_unit = point.norm_unit

    @api.depends('picking_id', 'production_id')
    def _compute_partner(self):
        for check in self:
            if check.picking_id:
                check.partner_id = check.picking_id.partner_id

    @api.depends('measure', 'tolerance_min', 'tolerance_max', 'test_type')
    def _compute_measure_success(self):
        for check in self:
            if check.test_type != 'measure':
                check.measure_success = 'none'
            elif check.tolerance_min <= check.measure <= check.tolerance_max:
                check.measure_success = 'pass'
            else:
                check.measure_success = 'fail'

    def _compute_alert_count(self):
        for check in self:
            check.alert_count = len(check.alert_ids)

    def _compute_display_name(self):
        for check in self:
            check.display_name = ' - '.join(part for part in (check.name, check.title) if part)

    # ---- actions --------------------------------------------------------

    def _set_state(self, state):
        self.write({'quality_state': state, 'user_id': self.env.uid, 'control_date': fields.Datetime.now()})

    def do_pass(self):
        if any(check.test_type == 'picture' and not check.picture for check in self):
            raise UserError(self.env._('Take the picture first: this check needs a photo to pass.'))
        self._set_state('pass')
        return True

    def do_fail(self):
        self._set_state('fail')
        return True

    def do_measure(self):
        for check in self:
            if check.test_type != 'measure':
                raise UserError(self.env._('Only measure checks can be judged on a measure.'))
            check._set_state('pass' if check.measure_success == 'pass' else 'fail')
        return True

    def do_reset(self):
        self.write({'quality_state': 'none', 'control_date': False})
        return True

    def action_create_alert(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.alert',
            'views': [[False, 'form']],
            'target': 'current',
            'context': {
                'default_check_id': self.id,
                'default_title': self.title or self.name,
                'default_product_id': self.product_id.id,
                'default_lot_id': self.lot_id.id,
                'default_picking_id': self.picking_id.id,
                'default_production_id': self.production_id.id,
                'default_team_id': self.team_id.id,
                'default_partner_id': self.partner_id.id,
            },
        }

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('check_id', '=', self.id)]
        action['context'] = {'default_check_id': self.id}
        return action
