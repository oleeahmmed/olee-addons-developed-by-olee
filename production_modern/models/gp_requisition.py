"""Store requisition: a floor (cutting, sewing, finishing) asks for material, the manager approves,
the store issues it (an internal transfer from the store to the floor)."""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .constants import SECTIONS

STATES = [
    ('draft', 'Draft'),
    ('requested', 'Requested'),
    ('approved', 'Approved'),
    ('issued', 'Issued'),
    ('cancel', 'Cancelled'),
]
SECTION_FLOOR = {'cutting': 'cutting', 'sewing': 'sewing', 'finishing': 'finishing', 'packing': 'finishing'}


class GpRequisition(models.Model):
    _name = 'gp.requisition'
    _description = 'Store Requisition'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char('Requisition No.', required=True, copy=False, readonly=True, default='New', index=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    section = fields.Selection(SECTIONS, required=True, default='cutting', tracking=True)
    techpack_id = fields.Many2one('tp.techpack', string='Style', index=True, tracking=True)
    buyer_id = fields.Many2one(related='techpack_id.partner_id', string='Buyer')
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', index='btree_not_null')
    requested_by_id = fields.Many2one('res.users', string='Requested By', default=lambda self: self.env.user)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)
    location_id = fields.Many2one('stock.location', string='From Store', required=True,
                                  domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]",
                                  default=lambda self: self._default_store())
    location_dest_id = fields.Many2one('stock.location', string='To Floor', required=True,
                                       compute='_compute_location_dest_id', store=True, readonly=False, precompute=True,
                                       domain="[('usage', '=', 'internal'), ('company_id', 'in', (company_id, False))]")
    line_ids = fields.One2many('gp.requisition.line', 'requisition_id', string='Materials', copy=True)
    picking_id = fields.Many2one('stock.picking', string='Issue Transfer', readonly=True, copy=False)
    picking_state = fields.Selection(related='picking_id.state', string='Transfer Status')
    note = fields.Text()

    @api.model
    def _default_store(self):
        return self.env['stock.location']._gp_floor_location('fabric_store')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('gp.requisition') or 'New'
        return super().create(vals_list)

    @api.depends('section', 'company_id')
    def _compute_location_dest_id(self):
        for req in self:
            req.location_dest_id = self.env['stock.location']._gp_floor_location(
                SECTION_FLOOR.get(req.section, 'cutting'), req.company_id)

    def action_load_bookings(self):
        """The style's booked materials still to issue (in-house minus issued)."""
        for req in self:
            if not req.techpack_id:
                raise UserError(self.env._('Pick the style first.'))
            lines = self.env['tp.booking.line'].search([
                ('techpack_id', '=', req.techpack_id.id), ('state', '=', 'ordered'),
                ('booking_type', 'in', ('fabric', 'trims'))])
            commands = []
            for line in lines.filtered(lambda l: l.product_id and l.received_qty - l.issued_qty > 0):
                commands.append(Command.create({
                    'product_id': line.product_id.id, 'booking_line_id': line.id,
                    'qty': line.received_qty - line.issued_qty, 'uom_id': (line.uom_id or line.product_id.uom_id).id,
                }))
            req.line_ids = [Command.clear()] + commands
        return True

    def action_request(self):
        for req in self:
            if not req.line_ids:
                raise UserError(self.env._('Add the materials of requisition %s.', req.name))
        self.state = 'requested'

    def action_approve(self):
        self.write({'state': 'approved', 'approved_by_id': self.env.uid})

    def _picking_type(self):
        self.ensure_one()
        warehouse = self.location_id.warehouse_id or self.env['stock.warehouse'].search(
            [('company_id', '=', self.company_id.id)], limit=1)
        return warehouse.int_type_id

    def action_issue(self):
        """Internal transfer store → floor, reserved; the store validates it (lots / rolls)."""
        for req in self:
            if req.state != 'approved':
                raise UserError(self.env._('Requisition %s is not approved.', req.name))
            if req.picking_id:
                continue
            picking = self.env['stock.picking'].create({
                'picking_type_id': req._picking_type().id,
                'location_id': req.location_id.id,
                'location_dest_id': req.location_dest_id.id,
                'origin': ' · '.join(filter(None, [req.name, req.techpack_id.style_no])),
                'company_id': req.company_id.id,
                'move_ids': [Command.create({
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.qty,
                    'product_uom': (line.uom_id or line.product_id.uom_id).id,
                    'location_id': req.location_id.id,
                    'location_dest_id': req.location_dest_id.id,
                    'gp_requisition_line_id': line.id,
                }) for line in req.line_ids.filtered(lambda l: l.qty > 0)],
            })
            picking.action_confirm()
            picking.action_assign()
            req.picking_id = picking
        return self.action_view_picking() if len(self) == 1 else True

    def action_view_picking(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.picking', 'res_id': self.picking_id.id,
                'views': [[False, 'form']]}

    def action_cancel(self):
        if self.picking_id.filtered(lambda p: p.state == 'done'):
            raise UserError(self.env._('The material is already issued: return it with a transfer instead.'))
        self.picking_id.filtered(lambda p: p.state != 'cancel').action_cancel()
        self.state = 'cancel'

    def action_draft(self):
        self.filtered(lambda r: r.state == 'cancel').write({'state': 'draft', 'picking_id': False})

    def _gp_check_issued(self):
        """Issued when its transfer is done."""
        for req in self.filtered(lambda r: r.state == 'approved' and r.picking_id.state == 'done'):
            req.state = 'issued'


class GpRequisitionLine(models.Model):
    _name = 'gp.requisition.line'
    _description = 'Store Requisition Line'
    _order = 'requisition_id, sequence, id'

    requisition_id = fields.Many2one('gp.requisition', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one('product.product', string='Material', required=True)
    booking_line_id = fields.Many2one('tp.booking.line', string='Booking Line', index='btree_not_null')
    qty = fields.Float('Requested', digits=(16, 2), required=True)
    uom_id = fields.Many2one('uom.uom', string='Unit')
    issued_qty = fields.Float('Issued', compute='_compute_issued_qty', digits=(16, 2))
    stock_qty = fields.Float('In Store', compute='_compute_stock_qty', digits=(16, 2))
    note = fields.Char()

    def _compute_issued_qty(self):
        for line in self:
            moves = self.env['stock.move'].search([('gp_requisition_line_id', '=', line.id), ('state', '=', 'done')])
            line.issued_qty = sum(moves.mapped('quantity'))

    @api.depends('product_id', 'requisition_id.location_id')
    def _compute_stock_qty(self):
        for line in self:
            location = line.requisition_id.location_id
            line.stock_qty = line.product_id.with_context(location=location.id).qty_available if location else 0.0

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id and not self.uom_id:
            self.uom_id = self.product_id.uom_id


class StockMove(models.Model):
    _inherit = 'stock.move'

    gp_requisition_line_id = fields.Many2one('gp.requisition.line', string='Requisition Line',
                                             index='btree_not_null', copy=False)

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves.gp_requisition_line_id.requisition_id._gp_check_issued()
        return moves
