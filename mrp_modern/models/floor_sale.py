from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    floor_production_count = fields.Integer('Floor Production Count', compute='_compute_floor_production_count')

    def _compute_floor_production_count(self):
        data = dict(self.env['mrp.production'].sudo()._read_group(
            [('floor_sale_order_id', 'in', self.ids), ('state', '!=', 'cancel')],
            ['floor_sale_order_id'], ['__count']))
        for order in self:
            order.floor_production_count = data.get(order, 0)

    def action_floor_create_productions(self):
        """One Manufacturing Order per product line, for the quantity not yet in production."""
        self.ensure_one()
        if self.state != 'sale':
            raise UserError(_("Confirm the order first."))
        Production = self.env['mrp.production']
        created = Production
        for line in self.order_line.filtered(lambda l: not l.display_type and l.product_id.type == 'consu'):
            product = line.product_id
            ordered = line.product_uom_id._compute_quantity(line.product_uom_qty, product.uom_id)
            existing = Production.search([('sale_line_id', '=', line.id), ('state', '!=', 'cancel')])
            planned = sum(p.product_uom_id._compute_quantity(p.product_qty, product.uom_id) for p in existing)
            remaining = ordered - planned
            if product.uom_id.compare(remaining, 0) <= 0:
                continue
            bom = self.env['mrp.bom']._bom_find(product, company_id=self.company_id.id, bom_type='normal').get(product)
            picking_type = self.warehouse_id.manu_type_id or Production._get_default_picking_type_id(self.company_id.id)
            created |= Production.create({
                'product_id': product.id,
                'product_qty': remaining,
                'product_uom_id': product.uom_id.id,
                'bom_id': bom.id if bom else False,
                'picking_type_id': picking_type if isinstance(picking_type, int) else picking_type.id,
                'origin': self.name,
                'sale_line_id': line.id,
                'floor_sale_order_id': self.id,
                'company_id': self.company_id.id,
            })
        if not created:
            raise UserError(_("Every product of %s is already in production.", self.name))
        return self.action_floor_view_productions()

    def action_floor_view_productions(self):
        self.ensure_one()
        productions = self.env['mrp.production'].search([('floor_sale_order_id', '=', self.id), ('state', '!=', 'cancel')])
        action = self.env['ir.actions.act_window']._for_xml_id('mrp.mrp_production_action')
        action.update(domain=[('id', 'in', productions.ids)], context={'default_floor_sale_order_id': self.id})
        if len(productions) == 1:
            action.update(views=[(False, 'form')], view_mode='form', res_id=productions.id)
        return action

    def action_floor_tracking(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'mrp_modern.tracking',
            'name': _('Order Tracking'),
            'params': {'kind': 'order', 'id': self.id},
        }
