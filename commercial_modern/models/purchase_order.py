from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    cm_pi_ids = fields.Many2many('cm.pi', 'cm_pi_purchase_order_rel', 'order_id', 'pi_id',
                                 string='Proforma Invoices', copy=False)
    cm_btb_lc_ids = fields.Many2many('cm.btb.lc', string='Back-to-Back LCs', compute='_compute_cm_btb_lc_ids')
    cm_pi_count = fields.Integer(compute='_compute_cm_btb_lc_ids')

    @api.depends('cm_pi_ids.btb_lc_id')
    def _compute_cm_btb_lc_ids(self):
        for order in self:
            order.cm_btb_lc_ids = order.cm_pi_ids.btb_lc_id
            order.cm_pi_count = len(order.cm_pi_ids)

    def action_cm_new_pi(self):
        """Register the supplier's PI for these purchase orders."""
        orders = self
        return {
            'type': 'ir.actions.act_window', 'res_model': 'cm.pi', 'view_mode': 'form',
            'context': {
                'default_partner_id': orders.partner_id[:1].id,
                'default_purchase_order_ids': [(6, 0, orders.ids)],
                'default_currency_id': orders.currency_id[:1].id,
                'default_amount': sum(orders.mapped('amount_total')) if len(orders.currency_id) == 1 else 0.0,
            },
        }

    def action_cm_view_pi(self):
        self.ensure_one()
        action = {'type': 'ir.actions.act_window', 'res_model': 'cm.pi', 'name': 'Proforma Invoices',
                  'domain': [('id', 'in', self.cm_pi_ids.ids)], 'view_mode': 'list,form'}
        if len(self.cm_pi_ids) == 1:
            action.update(view_mode='form', res_id=self.cm_pi_ids.id)
        return action
