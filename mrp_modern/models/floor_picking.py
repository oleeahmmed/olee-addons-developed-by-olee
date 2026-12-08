from markupsafe import escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command, Domain

OPEN_STATES = ('confirmed', 'progress', 'to_close')


class StockPicking(models.Model):
    """Odoo's Internal Transfer, with production orders on it: the components of each one go
    from section to section and its Components Location follows them."""
    _name = 'stock.picking'
    _inherit = ['stock.picking', 'barcodes.barcode_events_mixin']

    floor_line_ids = fields.One2many('stock.picking.floor.line', 'picking_id', 'Production Orders', copy=False)
    floor_scan = fields.Char('Scan', store=False,
                             help="Scan a production order's barcode (on its PDF), or type a production no or an order no.")
    floor_order_names = fields.Char('Orders', compute='_compute_floor_order_names')

    @api.depends('floor_line_ids.production_id')
    def _compute_floor_order_names(self):
        for picking in self:
            names = picking.floor_line_ids.sudo().production_id.floor_sale_order_id.mapped('name')
            picking.floor_order_names = ', '.join(dict.fromkeys(names))

    @api.model
    def default_get(self, fields):
        # a new Section Transfer is an Internal Transfer of the warehouse, whatever type was used last
        if self.env.context.get('floor_transfer') and not self.env.context.get('default_picking_type_id'):
            warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
            if warehouse.int_type_id:
                self = self.with_context(default_picking_type_id=warehouse.int_type_id.id)
        return super(StockPicking, self).default_get(fields)

    # ------------------------------------------------------------------ scanning
    def on_barcode_scanned(self, barcode):
        if self.picking_type_code == 'internal' and self.state in ('draft', 'confirmed', 'waiting', 'assigned'):
            return self._floor_add_code(barcode)

    @api.onchange('floor_scan')
    def _onchange_floor_scan(self):
        if self.floor_scan:
            code, self.floor_scan = self.floor_scan, False
            return self._floor_add_code(code)

    def _floor_find(self, code):
        code = (code or '').strip()
        Production = self.env['mrp.production']
        if not code:
            return Production
        production = Production.search(Domain('name', '=ilike', code) & Domain('state', 'in', OPEN_STATES), limit=1)
        if production:
            return production
        order = self.env['sale.order'].sudo().search(
            (Domain('name', '=ilike', code) | Domain('client_order_ref', '=ilike', code))
            & Domain('company_id', 'in', self.env.companies.ids), limit=1)
        if order:
            domain = Domain('floor_sale_order_id', '=', order.id) & Domain('state', 'in', OPEN_STATES)
            if self.location_id.floor_section:
                domain &= Domain('location_src_id', '=', self.location_id.id)
            productions = Production.search(domain)
            if productions and not self.location_id.floor_section:
                # no section chosen yet: the order's goods of one section (the first ready one)
                ready = productions.filtered(lambda p: not p._floor_pending_picks()) or productions
                productions = productions.filtered(lambda p: p.location_src_id == ready[0].location_src_id)
            return productions
        return Production

    def _floor_add_code(self, code):
        productions = self._floor_find(code)
        if not productions:
            return {'warning': {'title': _("Not found"),
                                'message': _("No open production order in this section matches “%s”.", code)}}
        problems = self._floor_add_productions(productions)
        if problems:
            return {'warning': {'title': _("Not added"), 'message': '\n'.join(problems)}}
        return None

    def _floor_add_productions(self, productions):
        problems = []
        present = set(self.floor_line_ids.production_id._origin.ids)
        if not self.floor_line_ids and self.location_id and not self.location_id.floor_section:
            self.location_id = False  # the type's default (WH/Stock): the first order scanned says where from
        for production in productions:
            if production.id in present:
                problems.append(_("%s is already on this transfer.", production.name))
                continue
            if not self.location_id:
                self.location_id = production.location_src_id
            problem = production._floor_cannot_leave(self.location_id)
            if problem:
                problems.append(problem)
                continue
            self.floor_line_ids = [Command.create({'production_id': production.id, 'qty': production.product_qty})]
            present.add(production.id)
        if self.floor_line_ids and self.location_dest_id and (
                not self.location_dest_id.floor_section or self.location_dest_id == self.location_id):
            self.location_dest_id = False  # the user chooses the next section
        return problems

    def action_floor_add_all(self):
        self.ensure_one()
        if not self.location_id:
            raise UserError(_("Choose the section the goods leave (Source Location) first."))
        productions = self.env['mrp.production'].search(
            [('location_src_id', '=', self.location_id.id), ('state', 'in', OPEN_STATES)])
        productions = productions.filtered(lambda p: not p._floor_cannot_leave(self.location_id))
        productions -= self.floor_line_ids.production_id
        if not productions:
            raise UserError(_("No other production order is ready to leave %s.", self.location_id.display_name))
        self._floor_add_productions(productions)
        return True

    # ------------------------------------------------------------------ validation
    def button_validate(self):
        floor = self.filtered(lambda p: p.floor_line_ids and p.state not in ('done', 'cancel'))
        for picking in floor:
            picking._floor_prepare()
        res = super().button_validate()
        for picking in floor.filtered(lambda p: p.state == 'done'):
            picking._floor_after_done()
        return res

    def _floor_prepare(self):
        """Split partly moved orders, free their components and put them on this transfer."""
        self.ensure_one()
        if not self.location_dest_id.floor_section:
            raise UserError(_("Choose the section the goods go to (Destination Location). Finished goods go to "
                              "stock with “Produce” on the production order, not with a transfer."))
        if self.location_id == self.location_dest_id:
            raise UserError(_("Source and destination are the same location."))
        moves_to_add = []
        for line in self.floor_line_ids.filtered(lambda l: not l.prepared):
            production = line.production_id
            uom = production.product_uom_id
            problem = production._floor_cannot_leave(self.location_id)
            if problem:
                raise UserError(problem)
            if uom.compare(line.qty, 0) <= 0:
                raise UserError(_("%s: enter the quantity that goes.", production.name))
            if uom.compare(line.qty, production.product_qty) > 0:
                raise UserError(_("%(name)s is %(qty)s %(uom)s: you can't send more.", name=production.name,
                                  qty=production._floor_fmt(production.product_qty), uom=uom.name))
            if uom.compare(line.qty, production.product_qty) < 0:
                # Odoo's own split: the part that goes keeps this name, the rest stays here
                productions = production._split_productions(
                    {production: [line.qty, production.product_qty - line.qty]})
                production = productions.filtered(lambda p: uom.compare(p.product_qty, line.qty) == 0)[:1] or productions[0]
                line.production_id = production
            open_raw = production.move_raw_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
            open_raw._do_unreserve()
            # from now on the components are taken from the stock of the section they are in,
            # not from what the raw material issue (or the last transfer) brought
            open_raw.write({'move_orig_ids': [Command.clear()], 'procure_method': 'make_to_stock'})
            for raw in production.move_raw_ids.filtered(lambda m: m.state not in ('done', 'cancel') and m.product_id.is_storable):
                quantity = raw.product_uom_qty - (raw.quantity if raw.picked else 0.0)
                if raw.product_uom.compare(quantity, 0) <= 0:
                    continue
                moves_to_add.append({
                    'picking_id': self.id,
                    'picking_type_id': self.picking_type_id.id,
                    'product_id': raw.product_id.id,
                    'product_uom_qty': quantity,
                    'product_uom': raw.product_uom.id,
                    'location_id': self.location_id.id,
                    'location_dest_id': self.location_dest_id.id,
                    'origin': production.name,
                    'company_id': self.company_id.id,
                    'production_group_id': production.production_group_id.id,
                    'floor_production_id': production.id,
                })
            line.prepared = True
        if moves_to_add:
            moves = self.env['stock.move'].create(moves_to_add)
            moves._action_confirm()
            moves._action_assign()
            short = moves.filtered(lambda m: m.product_uom.compare(m.quantity, m.product_uom_qty) < 0)
            if short:
                details = ', '.join('%s %s (%s)' % (m.product_id.display_name, m.product_uom_qty - m.quantity,
                                                     m.floor_production_id.name) for m in short)
                raise UserError(_("Missing in %(src)s: %(details)s. Issue the raw materials first (Pick Components "
                                  "of the production order) or check the section's stock.",
                                  src=self.location_id.display_name, details=details))
            moves.picked = True
        self.move_ids.filtered(lambda m: m.state not in ('done', 'cancel')).picked = True

    def _floor_after_done(self):
        for line in self.floor_line_ids:
            production = line.production_id
            if production.state in ('done', 'cancel'):
                continue
            production.location_src_id = self.location_dest_id
            production.action_assign()
            production.message_post(body=escape(_("%(transfer)s: %(qty)s %(uom)s moved %(src)s → %(dest)s",
                                                  transfer=self.name, qty=production._floor_fmt(production.product_qty),
                                                  uom=production.product_uom_id.name, src=self.location_id.name,
                                                  dest=self.location_dest_id.name)))

    def action_floor_print(self):
        return self.env.ref('mrp_modern.action_report_floor_transfer').report_action(self)


class StockPickingFloorLine(models.Model):
    _name = 'stock.picking.floor.line'
    _description = 'Production Order on an Internal Transfer'
    _order = 'id'

    picking_id = fields.Many2one('stock.picking', required=True, ondelete='cascade', index=True)
    state = fields.Selection(related='picking_id.state')
    production_id = fields.Many2one('mrp.production', 'Production Order', required=True, index=True,
                                    domain="[('state', 'in', ('confirmed', 'progress', 'to_close'))]")
    product_id = fields.Many2one(related='production_id.product_id', string='Product')
    product_uom_id = fields.Many2one(related='production_id.product_uom_id', string='Unit')
    available_qty = fields.Float(related='production_id.product_qty', string='Order Quantity')
    sale_order_id = fields.Many2one(related='production_id.floor_sale_order_id', string='Order')
    partner_id = fields.Many2one(related='production_id.floor_partner_id', string='Buyer')
    qty = fields.Float('Quantity', digits='Product Unit', required=True,
                       help="Less than the order quantity splits the production order: this part goes, the rest stays.")
    prepared = fields.Boolean(readonly=True, copy=False)
    problem = fields.Char('Problem', compute='_compute_problem')

    @api.depends('production_id', 'picking_id.location_id', 'state')
    def _compute_problem(self):
        for line in self:
            production = line.production_id._origin or line.production_id
            if not production or line.state in ('done', 'cancel') or line.prepared:
                line.problem = False
            else:
                line.problem = production._floor_cannot_leave(line.picking_id.location_id) or False

    @api.onchange('production_id')
    def _onchange_production_id(self):
        if self.production_id and not self.qty:
            self.qty = self.production_id.product_qty


class StockMove(models.Model):
    _inherit = 'stock.move'

    floor_production_id = fields.Many2one('mrp.production', 'Moved for Production Order', index='btree_not_null',
                                          readonly=True, copy=False)

    def _prepare_merge_moves_distinct_fields(self):
        # one move per production order on a section transfer: its history stays its own
        return super()._prepare_merge_moves_distinct_fields() + ['floor_production_id']
