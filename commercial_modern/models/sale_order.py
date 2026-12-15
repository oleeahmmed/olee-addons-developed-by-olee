from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    cm_export_lc_id = fields.Many2one('cm.export.lc', string='Export LC / Contract', copy=False, index='btree_not_null',
                                      tracking=True, domain="[('partner_id', 'child_of', partner_id)]",
                                      help='The master LC or sales contract this buyer order ships under')

    def action_cm_open_lc(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'cm.export.lc',
                'res_id': self.cm_export_lc_id.id, 'view_mode': 'form'}
