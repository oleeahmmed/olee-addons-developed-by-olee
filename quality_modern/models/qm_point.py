import random
from datetime import timedelta

from odoo import api, fields, models

TEST_TYPES = [
    ('instructions', 'Instructions'),
    ('pass_fail', 'Pass - Fail'),
    ('measure', 'Measure'),
    ('picture', 'Take a Picture'),
]


class QmPoint(models.Model):
    """What to check, where and how often.

    A point applies to operation types (receipts, deliveries, manufacturing…), optionally
    narrowed to products or product categories. Each matching transfer / manufacturing
    order gets one quality check per point (and per product for transfers).
    """
    _name = 'qm.point'
    _description = 'Quality Control Point'
    _inherit = ['mail.thread']
    _order = 'sequence, id'

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    title = fields.Char(required=True, translate=True, tracking=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    team_id = fields.Many2one('qm.team', string='Team', check_company=True)
    user_id = fields.Many2one('res.users', string='Responsible', domain="[('share', '=', False)]")
    picking_type_ids = fields.Many2many(
        'stock.picking.type', string='Operations', required=True, check_company=True,
        help='Receipts, deliveries, manufacturing… where this check is done.')
    product_ids = fields.Many2many('product.product', string='Products',
                                   help='Leave empty to check every product.')
    product_category_ids = fields.Many2many('product.category', string='Product Categories')
    test_type = fields.Selection(TEST_TYPES, required=True, default='pass_fail', tracking=True)
    frequency = fields.Selection(
        [('all', 'Every operation'), ('random', 'Randomly'), ('periodic', 'Periodically'),
         ('manual', 'Only on demand')],
        required=True, default='all')
    periodic_interval = fields.Integer(string='Every', default=1)
    periodic_unit = fields.Selection([('day', 'Days'), ('week', 'Weeks'), ('month', 'Months')],
                                     string='Period', default='day')
    random_percent = fields.Float(string='Check (%)', default=10.0)
    norm = fields.Float(string='Norm', digits='Quality Tests')
    tolerance_min = fields.Float(string='Min', digits='Quality Tests')
    tolerance_max = fields.Float(string='Max', digits='Quality Tests')
    norm_unit = fields.Char(string='Unit', default='cm')
    instructions = fields.Html(translate=True)
    failure_message = fields.Html(string='Message If Failure', translate=True)
    block_validation = fields.Boolean(
        string='Block Until Passed',
        help='Transfers and manufacturing orders cannot be validated while one of these checks '
             'is not done or has failed. Off by default, so Odoo works as usual.')
    check_count = fields.Integer(compute='_compute_check_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.point') or 'New'
        return super().create(vals_list)

    def _compute_display_name(self):
        for point in self:
            point.display_name = '%s %s' % (point.name, point.title or '')

    def _compute_check_count(self):
        counts = dict(self.env['qm.check']._read_group([('point_id', 'in', self.ids)], ['point_id'], ['__count']))
        for point in self:
            point.check_count = counts.get(point, 0)

    def _applies_to(self, product):
        self.ensure_one()
        if not self.product_ids and not self.product_category_ids:
            return True
        if product in self.product_ids:
            return True
        return any(product.categ_id.parent_path.startswith(categ.parent_path) for categ in self.product_category_ids
                   if product.categ_id.parent_path and categ.parent_path)

    def _should_check(self):
        self.ensure_one()
        if self.frequency == 'manual':
            return False
        if self.frequency == 'random':
            return random.random() * 100 < (self.random_percent or 0.0)
        if self.frequency == 'periodic':
            days = max(self.periodic_interval, 1) * {'day': 1, 'week': 7, 'month': 30}[self.periodic_unit or 'day']
            since = fields.Datetime.now() - timedelta(days=days)
            return not self.env['qm.check'].sudo().search_count(
                [('point_id', '=', self.id), ('create_date', '>', since)], limit=1)
        return True

    @api.model
    def _for_operation(self, picking_type, company):
        return self.search([
            ('picking_type_ids', 'in', picking_type.ids),
            ('company_id', '=', company.id),
        ])

    def action_view_checks(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_check_window')
        action['domain'] = [('point_id', '=', self.id)]
        action['context'] = {'default_point_id': self.id}
        return action
