from odoo import api, fields, models


class MxPartLine(models.Model):
    _name = 'mx.part.line'
    _description = 'Maintenance Spare Part'
    _order = 'request_id, id'

    request_id = fields.Many2one('maintenance.request', string='Request', required=True,
                                 ondelete='cascade', index=True)
    equipment_id = fields.Many2one(related='request_id.equipment_id', store=True, string='Machine')
    company_id = fields.Many2one(related='request_id.company_id', store=True)
    product_id = fields.Many2one('product.product', string='Part', required=True,
                                 domain=[('type', '=', 'consu')])
    qty = fields.Float('Quantity', default=1.0, digits='Product Unit')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    unit_cost = fields.Float('Unit Cost', digits='Product Price', copy=False,
                             help="Store cost when the part was issued.")
    cost = fields.Float('Cost', compute='_compute_cost', store=True, digits='Product Price')
    state = fields.Selection([('draft', 'Requested'), ('issued', 'Issued')], default='draft',
                             required=True, copy=False, string='Status')
    move_id = fields.Many2one('stock.move', string='Stock Move', readonly=True, copy=False)

    @api.depends('qty', 'unit_cost', 'state', 'product_id')
    def _compute_cost(self):
        for line in self:
            unit = line.unit_cost if line.state == 'issued' else line.product_id.standard_price
            line.cost = unit * line.qty
