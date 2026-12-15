from odoo import api, fields, models

from .constants import STAGE_LABELS


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    qm_plan_id = fields.Many2one(
        'qm.plan', string='Quality Plan', compute='_compute_qm_plan_id', store=True, readonly=False,
        index='btree_not_null', check_company=True,
        help="The order's quality plan: cutting, inline, end-line and finishing inspections of this "
             'manufacturing order follow it.')
    qm_inspection_ids = fields.One2many('qm.inspection', 'production_id', string='Quality Inspections')
    qm_inspection_count = fields.Integer(compute='_compute_qm_counts')
    qm_alert_count = fields.Integer(compute='_compute_qm_counts')

    @api.depends('origin', 'product_id')
    def _compute_qm_plan_id(self):
        """From the sales order the manufacturing order was made for (its origin)."""
        for production in self:
            if production.qm_plan_id or not production.origin:
                production.qm_plan_id = production.qm_plan_id
                continue
            plan = self.env['qm.plan'].search([
                ('sale_order_id.name', '=', production.origin), ('state', 'not in', ('done', 'cancel')),
                ('company_id', '=', production.company_id.id),
            ], limit=1)
            production.qm_plan_id = plan

    def _compute_qm_counts(self):
        alerts = dict(self.env['qm.alert']._read_group(
            [('production_id', 'in', self.ids)], ['production_id'], ['__count']))
        for production in self:
            production.qm_inspection_count = len(production.qm_inspection_ids.filtered(lambda i: i.state != 'cancel'))
            production.qm_alert_count = alerts.get(production, 0)

    def action_qm_new_inspection(self):
        self.ensure_one()
        stage = self.env.context.get('qm_stage') or 'inline'
        return {
            'type': 'ir.actions.act_window',
            'name': STAGE_LABELS[stage],
            'res_model': 'qm.inspection',
            'views': [(False, 'form')],
            'target': 'current',
            'context': {
                'default_stage': stage,
                'default_production_id': self.id,
                'default_plan_id': self.qm_plan_id.id,
            },
        }

    def action_qm_inspections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_inspection_window')
        action['domain'] = [('production_id', '=', self.id)]
        action['context'] = {
            'default_production_id': self.id,
            'default_plan_id': self.qm_plan_id.id,
            'default_stage': 'inline',
            'search_default_group_stage': 1,
        }
        return action

    def action_qm_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('production_id', '=', self.id)]
        action['context'] = {'default_production_id': self.id}
        return action


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    qm_plan_ids = fields.One2many('qm.plan', 'sale_order_id', string='Quality Plans')
    qm_plan_count = fields.Integer(compute='_compute_qm_plan_count')

    def _compute_qm_plan_count(self):
        counts = dict(self.env['qm.plan']._read_group(
            [('sale_order_id', 'in', self.ids), ('state', '!=', 'cancel')], ['sale_order_id'], ['__count']))
        for order in self:
            order.qm_plan_count = counts.get(order, 0)

    def action_qm_plan(self):
        """The order's quality plan, or a new one filled in from the order."""
        self.ensure_one()
        plans = self.qm_plan_ids.filtered(lambda p: p.state != 'cancel')
        if len(plans) > 1:
            action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_plan_window')
            action['domain'] = [('sale_order_id', '=', self.id)]
            action['context'] = {'default_sale_order_id': self.id, 'default_partner_id': self.partner_id.id}
            return action
        lines = self.order_line.filtered(lambda l: not l.display_type and l.product_id.type != 'service')
        products = lines.product_id
        ship_date = self.commitment_date or self.expected_date
        templates = products.product_tmpl_id
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Quality Plan'),
            'res_model': 'qm.plan',
            'views': [(False, 'form')],
            'res_id': plans.id,
            'target': 'current',
            'context': {
                'default_sale_order_id': self.id,
                'default_partner_id': self.partner_id.commercial_partner_id.id,
                'default_buyer_po': self.client_order_ref,
                'default_order_qty': int(sum(lines.mapped('product_uom_qty'))),
                'default_product_id': products.id if len(products) == 1 else False,
                'default_style_ref': (templates.default_code or templates.name) if len(templates) == 1 else False,
                'default_ship_date': fields.Date.to_string(ship_date.date()) if ship_date else False,
            },
        }
