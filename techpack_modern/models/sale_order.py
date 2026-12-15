from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    techpack_ids = fields.Many2many('tp.techpack', 'tp_techpack_sale_order_rel', 'order_id', 'techpack_id',
                                    string='Tech Packs', copy=False)
    techpack_count = fields.Integer(compute='_compute_techpack_count')

    @api.depends('techpack_ids')
    def _compute_techpack_count(self):
        for order in self:
            order.techpack_count = len(order.techpack_ids)

    def action_view_techpacks(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': self.env._('Tech Packs'),
            'res_model': 'tp.techpack',
            'domain': [('id', 'in', self.techpack_ids.ids)],
            'views': [[False, 'list'], [False, 'form']],
            'context': {'default_partner_id': self.partner_id.id, 'default_sale_order_ids': [(6, 0, [self.id])]},
        }
        if len(self.techpack_ids) == 1:
            action.update(res_id=self.techpack_ids.id, views=[[False, 'form']])
        return action
