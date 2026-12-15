"""Garment fields on purchase orders: which booking, style and buyer order the material is for."""
from odoo import api, fields, models

from .constants import BOOKING_KINDS, BOOKING_TYPES


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    tp_booking_id = fields.Many2one('tp.booking', string='Booking', copy=False, index='btree_not_null', readonly=True)
    tp_booking_type = fields.Selection(BOOKING_TYPES, string='Booking Type', compute='_compute_tp_booking',
                                       store=True, readonly=False)
    tp_booking_kind = fields.Selection(BOOKING_KINDS, string='Booking Kind', compute='_compute_tp_booking',
                                       store=True, readonly=False)
    tp_techpack_ids = fields.Many2many('tp.techpack', 'tp_purchase_techpack_rel', 'order_id', 'techpack_id',
                                       string='Styles', copy=False)
    tp_sale_order_ids = fields.Many2many('sale.order', 'tp_purchase_sale_order_rel', 'purchase_id', 'sale_id',
                                         string='Buyer Orders', copy=False)
    tp_inhouse_date = fields.Date('In-house Required')

    @api.depends('tp_booking_id')
    def _compute_tp_booking(self):
        for order in self:
            booking = order.tp_booking_id
            order.tp_booking_type = booking.booking_type or order.tp_booking_type
            order.tp_booking_kind = booking.booking_kind or order.tp_booking_kind

    def action_tp_view_booking(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'tp.booking', 'res_id': self.tp_booking_id.id,
                'views': [[False, 'form']]}


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    tp_booking_line_id = fields.Many2one('tp.booking.line', string='Booking Line', copy=False,
                                         index='btree_not_null', ondelete='set null')
    tp_color = fields.Char('Colour')
    tp_size = fields.Char('Size')
    tp_gsm = fields.Float('GSM', digits=(16, 1))
    tp_width = fields.Char('Width')

    @api.onchange('product_id')
    def _onchange_tp_product(self):
        tmpl = self.product_id.product_tmpl_id
        if tmpl.tp_item_type:
            self.tp_gsm = self.tp_gsm or tmpl.tp_gsm
            self.tp_width = self.tp_width or tmpl.tp_width
            self.tp_color = self.tp_color or tmpl.tp_color
