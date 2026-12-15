"""Spare parts on maintenance requests: requisition, issue from the store, cost per machine."""
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class MaintenanceRequest(models.Model):
    _inherit = 'maintenance.request'

    mx_part_ids = fields.One2many('mx.part.line', 'request_id', string='Spare Parts')
    mx_parts_cost = fields.Float('Parts Cost', compute='_compute_mx_parts_cost', store=True,
                                 digits='Product Price')
    mx_parts_to_issue = fields.Boolean(compute='_compute_mx_parts_to_issue')

    @api.depends('mx_part_ids.cost')
    def _compute_mx_parts_cost(self):
        for request in self:
            request.mx_parts_cost = sum(request.mx_part_ids.mapped('cost'))

    @api.depends('mx_part_ids.state')
    def _compute_mx_parts_to_issue(self):
        for request in self:
            request.mx_parts_to_issue = any(line.state == 'draft' for line in request.mx_part_ids)

    @api.model
    def _mx_consume_location(self, company):
        """Virtual 'Maintenance consumption' location of the company (made on first use)."""
        Location = self.env['stock.location'].sudo()
        location = Location.search([('usage', '=', 'inventory'), ('company_id', '=', company.id),
                                    ('name', '=', 'Maintenance consumption')], limit=1)
        return location or Location.create({'name': 'Maintenance consumption', 'usage': 'inventory',
                                            'company_id': company.id})

    def action_mx_issue_parts(self):
        """Store issues the requested parts: stock out from the warehouse, cost fixed on the line."""
        if not self.env.user.has_group('stock.group_stock_user'):
            raise AccessError(self.env._("Only the store (Inventory users) can issue spare parts."))
        for request in self:
            lines = request.mx_part_ids.filtered(lambda l: l.state == 'draft' and l.qty > 0)
            if not lines:
                continue
            warehouse = self.env['stock.warehouse'].search([('company_id', '=', request.company_id.id)], limit=1)
            if not warehouse:
                raise UserError(self.env._("No warehouse for %s: create one in Inventory first.",
                                           request.company_id.name))
            dest = self._mx_consume_location(request.company_id)
            for line in lines:
                move = self.env['stock.move'].create({
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.qty,
                    'product_uom': line.product_id.uom_id.id,
                    'location_id': warehouse.lot_stock_id.id,
                    'location_dest_id': dest.id,
                    'company_id': request.company_id.id,
                    'origin': request.name,
                })
                move._action_confirm()
                move._action_assign()
                move.quantity = line.qty
                move.picked = True
                move._action_done()
                line.write({'move_id': move.id, 'unit_cost': line.product_id.standard_price,
                            'state': 'issued'})
            request.message_post(body=self.env._("Spare parts issued from %(store)s: %(parts)s",
                                                 store=warehouse.lot_stock_id.display_name,
                                                 parts=', '.join('%s × %g' % (l.product_id.display_name, l.qty)
                                                                 for l in lines)))
        return True


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    mx_parts_cost = fields.Float('Parts Cost', compute='_compute_mx_parts_cost', digits='Product Price',
                                 help="Spare parts spent on this machine, all requests.")

    @api.depends('maintenance_ids.mx_parts_cost')
    def _compute_mx_parts_cost(self):
        for machine in self:
            machine.mx_parts_cost = sum(machine.maintenance_ids.mapped('mx_parts_cost'))
