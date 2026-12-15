"""Material booking of a style: fabric, trims, yarn and subcontract services (knitting, dyeing,
AOP…) from the tech pack BOM × the colour breakdown, then purchase orders; the material position
of the order (required, booked, ordered, in-house, issued, left over)."""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .constants import BOOKING_KINDS, BOOKING_TYPES, DEFAULT_PROCESS_LOSS, SERVICE_KINDS

STATES = [
    ('draft', 'Draft'),
    ('confirmed', 'Confirmed'),
    ('ordered', 'PO Created'),
    ('cancel', 'Cancelled'),
]
# BOM category → booking type
BOM_BOOKING_TYPE = {'fabric': 'fabric'}
# TNA task that closes / dates each booking type
TNA_BOOKED = {'fabric': 'fabric_booking', 'yarn': 'fabric_booking', 'service': 'fabric_booking'}
TNA_INHOUSE = {'fabric': 'fabric_inhouse', 'yarn': 'fabric_inhouse', 'service': 'fabric_inhouse',
               'trims': 'trims_inhouse'}


class TpBooking(models.Model):
    _name = 'tp.booking'
    _description = 'Material Booking'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char('Booking No.', required=True, copy=False, readonly=True, default='New', index=True)
    booking_type = fields.Selection(BOOKING_TYPES, string='Booking', required=True, default='fabric', tracking=True)
    booking_kind = fields.Selection(BOOKING_KINDS, string='Kind', required=True, default='main', tracking=True)
    service_kind = fields.Selection(SERVICE_KINDS, string='Service')
    short_reason = fields.Char('Reason (Short Booking)', help='Why more material is needed: cutting wastage, rejection…')
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    techpack_id = fields.Many2one('tp.techpack', string='Tech Pack', required=True, index=True, tracking=True,
                                  domain="[('state', 'not in', ('superseded', 'cancel'))]")
    style_no = fields.Char(related='techpack_id.style_no', store=True, string='Style')
    buyer_id = fields.Many2one(related='techpack_id.partner_id', store=True, string='Buyer')
    company_id = fields.Many2one(related='techpack_id.company_id', store=True, index=True)
    sale_order_ids = fields.Many2many('sale.order', 'tp_booking_sale_order_rel', 'booking_id', 'order_id',
                                      string='Buyer Orders')
    partner_id = fields.Many2one('res.partner', string='Supplier', tracking=True, index=True)
    user_id = fields.Many2one('res.users', string='Merchandiser', default=lambda self: self.env.user)
    date = fields.Date('Booking Date', required=True, default=fields.Date.context_today)
    inhouse_date = fields.Date('In-house Required', tracking=True,
                               help='When the material must be in the factory (from the TNA plan)')
    currency_id = fields.Many2one(related='techpack_id.currency_id')
    line_ids = fields.One2many('tp.booking.line', 'booking_id', string='Materials', copy=True)
    amount_total = fields.Monetary('Booking Value', compute='_compute_amount_total', store=True)
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order', copy=False, readonly=True)
    purchase_state = fields.Selection(related='purchase_order_id.state', string='PO Status')
    note = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('tp.booking') or 'New'
        return super().create(vals_list)

    @api.depends('line_ids.amount')
    def _compute_amount_total(self):
        for booking in self:
            booking.amount_total = sum(booking.line_ids.mapped('amount'))

    @api.onchange('techpack_id', 'booking_type')
    def _onchange_techpack_id(self):
        tp = self.techpack_id
        if tp:
            self.sale_order_ids = tp.sale_order_ids
            self.inhouse_date = tp._tp_tna_date(TNA_INHOUSE.get(self.booking_type)) or self.inhouse_date

    # ------------------------------------------------------------------ workflow
    def action_confirm(self):
        for booking in self:
            if not booking.line_ids:
                raise UserError(self.env._('Booking %s has no material.', booking.name))
            if booking.booking_kind == 'short' and not booking.short_reason:
                raise UserError(self.env._('Write why the short booking %s is needed.', booking.name))
        self.filtered(lambda b: b.state == 'draft').state = 'confirmed'
        for booking in self:
            booking.techpack_id._tna_done(TNA_BOOKED.get(booking.booking_type))
        return True

    def action_cancel(self):
        if self.purchase_order_id.filtered(lambda po: po.state not in ('draft', 'sent', 'cancel')):
            raise UserError(self.env._('The purchase order is confirmed: cancel it first.'))
        self.purchase_order_id.filtered(lambda po: po.state != 'cancel').button_cancel()
        self.state = 'cancel'

    def action_draft(self):
        self.filtered(lambda b: b.state == 'cancel').write({'state': 'draft', 'purchase_order_id': False})

    def action_create_po(self):
        """Purchase order to the supplier for the booked materials (one per booking)."""
        for booking in self:
            if booking.purchase_order_id:
                continue
            if not booking.partner_id:
                raise UserError(self.env._('Pick the supplier of booking %s.', booking.name))
            lines = booking.line_ids.filtered(lambda l: l.qty > 0)
            if not lines:
                raise UserError(self.env._('Booking %s has nothing to order.', booking.name))
            if lines.filtered(lambda l: not l.product_id):
                raise UserError(self.env._('Every material of booking %s needs a product.', booking.name))
            if booking.state == 'draft':
                booking.action_confirm()
            planned = fields.Datetime.to_datetime(booking.inhouse_date) if booking.inhouse_date else fields.Datetime.now()
            po = self.env['purchase.order'].create({
                'partner_id': booking.partner_id.id,
                'origin': ' · '.join(filter(None, [booking.name, booking.style_no])),
                'company_id': booking.company_id.id,
                'tp_booking_id': booking.id,
                'tp_techpack_ids': [Command.set(booking.techpack_id.ids)],
                'tp_sale_order_ids': [Command.set(booking.sale_order_ids.ids)],
                'tp_inhouse_date': booking.inhouse_date,
                'order_line': [Command.create({
                    'product_id': line.product_id.id,
                    'name': line._po_description(),
                    'product_qty': line.qty,
                    'product_uom_id': (line.uom_id or line.product_id.uom_id).id,
                    'price_unit': line.price_unit,
                    'date_planned': planned,
                    'tp_booking_line_id': line.id,
                    'tp_color': line.color,
                    'tp_gsm': line.gsm,
                    'tp_width': line.width,
                }) for line in lines],
            })
            po._tp_apply_analytic()
            booking.write({'purchase_order_id': po.id, 'state': 'ordered'})
        if len(self) == 1:
            return self.action_view_po()
        return True

    def action_view_po(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'purchase.order',
                'res_id': self.purchase_order_id.id, 'views': [[False, 'form']]}

    def action_print(self):
        return self.env.ref('techpack_modern.action_report_booking').report_action(self)


class TpBookingLine(models.Model):
    _name = 'tp.booking.line'
    _description = 'Material Booking Line'
    _order = 'booking_id, sequence, id'

    booking_id = fields.Many2one('tp.booking', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    techpack_id = fields.Many2one(related='booking_id.techpack_id', store=True, index=True)
    booking_type = fields.Selection(related='booking_id.booking_type', store=True, string='Booking Type')
    booking_kind = fields.Selection(related='booking_id.booking_kind', store=True)
    state = fields.Selection(related='booking_id.state', store=True, string='Booking Status')
    currency_id = fields.Many2one(related='booking_id.currency_id')
    bom_line_id = fields.Many2one('tp.bom.line', string='Tech Pack Material', ondelete='set null', index='btree_not_null')
    colorway_id = fields.Many2one('tp.colorway', string='Garment Colour', ondelete='set null')
    product_id = fields.Many2one('product.product', string='Product', index='btree_not_null')
    name = fields.Char('Material', required=True)
    color = fields.Char('Colour')
    gsm = fields.Float('GSM', digits=(16, 1))
    width = fields.Char('Width')
    uom_id = fields.Many2one('uom.uom', string='Unit')
    garment_qty = fields.Integer('Garment Qty (pcs)')
    qty_per_pc = fields.Float('Qty / pc', digits=(16, 4), help='With wastage')
    process_loss = fields.Float('Process Loss %', digits=(16, 1),
                                help='Yarn and services: knitting / dyeing loss on top of the fabric need')
    required_qty = fields.Float('Required', compute='_compute_required_qty', store=True, digits=(16, 2))
    qty = fields.Float('Booked', digits=(16, 2))
    price_unit = fields.Monetary('Unit Price', currency_field='currency_id')
    amount = fields.Monetary(compute='_compute_amount', store=True, currency_field='currency_id')
    purchase_line_ids = fields.One2many('purchase.order.line', 'tp_booking_line_id', string='Purchase Lines')
    ordered_qty = fields.Float('Ordered', compute='_compute_position', digits=(16, 2))
    received_qty = fields.Float('In-house', compute='_compute_position', digits=(16, 2))
    issued_qty = fields.Float('Issued', compute='_compute_position', digits=(16, 2),
                              help='Consumed by the manufacturing orders of the style')
    leftover_qty = fields.Float('Left Over', compute='_compute_position', digits=(16, 2))
    balance_qty = fields.Float('To Receive', compute='_compute_position', digits=(16, 2))

    @api.depends('garment_qty', 'qty_per_pc', 'process_loss')
    def _compute_required_qty(self):
        for line in self:
            need = line.garment_qty * line.qty_per_pc
            if line.process_loss:
                need = need / (1 - min(line.process_loss, 90.0) / 100)
            line.required_qty = round(need, 2)

    @api.depends('qty', 'price_unit')
    def _compute_amount(self):
        for line in self:
            line.amount = line.qty * line.price_unit

    def _compute_position(self):
        issued_by_key = self._issued_quantities()
        remaining = dict(issued_by_key)
        for line in self:
            po_lines = line.purchase_line_ids.filtered(lambda l: l.order_id.state in ('purchase', 'done'))
            line.ordered_qty = sum(l.product_uom_id._compute_quantity(l.product_qty, line.uom_id or l.product_uom_id)
                                   for l in po_lines)
            line.received_qty = sum(l.product_uom_id._compute_quantity(l.qty_received, line.uom_id or l.product_uom_id)
                                    for l in po_lines)
            key = (line.techpack_id.id, line.product_id.id)
            issued = min(remaining.get(key, 0.0), line.received_qty) if line.booking_type != 'service' else 0.0
            remaining[key] = remaining.get(key, 0.0) - issued
            line.issued_qty = issued
            line.leftover_qty = line.received_qty - issued
            line.balance_qty = max(line.ordered_qty - line.received_qty, 0.0)

    def _issued_quantities(self):
        """{(tech pack id, product id): qty consumed by the done raw moves of the style's MOs}."""
        result = {}
        techpacks = self.techpack_id.filtered('product_tmpl_id')
        if not techpacks:
            return result
        moves = self.env['stock.move'].sudo().search([
            ('raw_material_production_id.product_id.product_tmpl_id', 'in', techpacks.product_tmpl_id.ids),
            ('product_id', 'in', self.product_id.ids),
            ('state', '=', 'done'),
        ])
        by_template = {tp.product_tmpl_id.id: tp.id for tp in techpacks}
        for move in moves:
            tp_id = by_template.get(move.raw_material_production_id.product_id.product_tmpl_id.id)
            key = (tp_id, move.product_id.id)
            result[key] = result.get(key, 0.0) + move.product_qty
        return result

    @api.onchange('product_id')
    def _onchange_product_id(self):
        product = self.product_id
        if product:
            self.name = self.name or product.display_name
            self.uom_id = self.uom_id or product.uom_id
            self.gsm = self.gsm or product.tp_gsm
            self.width = self.width or product.tp_width
            self.price_unit = self.price_unit or product.standard_price

    @api.onchange('required_qty')
    def _onchange_required_qty(self):
        if self.required_qty and not self.qty:
            self.qty = self.required_qty

    def _po_description(self):
        self.ensure_one()
        details = [self.color, f'{self.gsm:g} GSM' if self.gsm else '', self.width]
        extra = ', '.join(filter(None, details))
        return f'{self.name} ({extra})' if extra else self.name


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    booking_ids = fields.One2many('tp.booking', 'techpack_id', string='Bookings', copy=False)
    booking_count = fields.Integer(compute='_compute_booking_count')

    def _compute_booking_count(self):
        for tp in self:
            tp.booking_count = len(tp.booking_ids)

    def _tp_tna_date(self, code):
        self.ensure_one()
        return code and self.tna_line_ids.filtered(lambda l: l.code == code)[:1].planned_date or False

    def _tp_booked_qty(self):
        """{(bom line id, colourway id): qty already booked (not cancelled), by booking type}."""
        booked = {}
        for line in self.booking_ids.filtered(lambda b: b.state != 'cancel').line_ids:
            key = (line.booking_type, line.bom_line_id.id, line.colorway_id.id)
            booked[key] = booked.get(key, 0.0) + line.qty
        return booked

    def action_generate_bookings(self):
        """Main bookings from the BOM × the colour breakdown: fabric and trims per supplier; a knit
        fabric with a yarn price is made in-house from yarn: yarn booking + knitting / dyeing
        service booking. Materials already booked are not booked again."""
        self.ensure_one()
        if not self.bom_ids:
            raise UserError(self.env._('Add the fabric & trims of %s first.', self.display_name))
        if not self.order_qty and not any(self.colorway_ids.mapped('qty')):
            raise UserError(self.env._('Enter the order quantity (or the colour / size breakdown) first.'))
        self._tp_material_products()
        booked = self._tp_booked_qty()
        groups = {}  # (booking type, supplier, service kind) → line values

        def add(booking_type, supplier, vals, service=False):
            key = (booking_type, supplier.id, service)
            done = booked.get((booking_type, vals['bom_line_id'], vals.get('colorway_id') or False), 0.0)
            line = self.env['tp.booking.line'].new(vals)
            todo = round(line.required_qty - done, 2)
            if todo > 0:
                vals['qty'] = todo
                groups.setdefault(key, []).append(vals)

        garment_qty = self._tp_garment_qty()
        total_pieces = sum(garment_qty.values())
        for bom in self.bom_ids.filtered(lambda l: l.qty_per_pc > 0):
            per_colour = bom._tp_per_colourway()
            splits = garment_qty.items() if per_colour else [(None, total_pieces)]
            knit_inhouse = bom.category == 'fabric' and self.fabric_kind == 'knit' and bom.yarn_price > 0
            base = {
                'bom_line_id': bom.id,
                'name': bom.name,
                'gsm': bom.gsm,
                'width': bom.width,
                'qty_per_pc': bom.qty_per_pc,
                'price_unit': bom.unit_price,
            }
            if knit_inhouse:
                # grey: yarn and knitting for the whole order, bought / subcontracted
                grey = dict(base, garment_qty=total_pieces, colorway_id=False, color=False, product_id=False,
                            uom_id=self.env.ref('uom.product_uom_kgm').id)
                add('yarn', self.env['res.partner'],
                    dict(grey, name=f'Yarn for {bom.name}', price_unit=bom.yarn_price, process_loss=DEFAULT_PROCESS_LOSS))
                if bom.knit_charge:
                    add('service', self.env['res.partner'],
                        dict(grey, name=f'Knitting · {bom.name}', price_unit=bom.knit_charge,
                             process_loss=DEFAULT_PROCESS_LOSS / 2), 'knitting')
            for colorway, pieces in splits:
                material = bom._tp_material_variant(colorway)
                vals = dict(base, colorway_id=colorway.id if colorway else False, product_id=material.id,
                            color=colorway.name if colorway else (bom.color or False),
                            uom_id=(bom.uom_id or material.uom_id).id, garment_qty=pieces)
                if not knit_inhouse:
                    add(BOM_BOOKING_TYPE.get(bom.category, 'trims'), bom.supplier_id, vals)
                    continue
                # coloured: dyeing and AOP per colour, subcontracted
                if bom.dye_charge:
                    add('service', self.env['res.partner'],
                        dict(vals, name=f'Dyeing & Finishing · {bom.name}', price_unit=bom.dye_charge,
                             product_id=False), 'dyeing')
                if bom.finish_charge:
                    add('service', self.env['res.partner'],
                        dict(vals, name=f'AOP / Finishing · {bom.name}', price_unit=bom.finish_charge,
                             product_id=False), 'aop')
        if not groups:
            raise UserError(self.env._('Everything of %s is already booked.', self.display_name))
        bookings = self.env['tp.booking']
        for (booking_type, supplier_id, service), lines in groups.items():
            bookings |= self.env['tp.booking'].create({
                'booking_type': booking_type,
                'booking_kind': 'main',
                'service_kind': service or False,
                'techpack_id': self.id,
                'partner_id': supplier_id or False,
                'sale_order_ids': [Command.set(self.sale_order_ids.ids)],
                'inhouse_date': self._tp_tna_date(TNA_INHOUSE.get(booking_type)),
                'line_ids': [Command.create(vals) for vals in lines],
            })
        bookings.line_ids.filtered(lambda l: not l.product_id)._tp_service_products()
        return self.action_view_bookings()

    def action_view_bookings(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Bookings · %s', self.style_no),
            'res_model': 'tp.booking', 'views': [[False, 'list'], [False, 'form']],
            'domain': [('techpack_id', '=', self.id)],
            'context': {'default_techpack_id': self.id},
        }

    def action_view_material_status(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Material Status · %s', self.style_no),
            'res_model': 'tp.booking.line',
            'views': [[self.env.ref('techpack_modern.tp_booking_line_view_status').id, 'list']],
            'domain': [('techpack_id', '=', self.id), ('state', '!=', 'cancel')],
            'context': {'group_by': ['booking_type']},
        }


class TpBookingLineProducts(models.Model):
    _inherit = 'tp.booking.line'

    def _tp_service_products(self):
        """Yarn and service lines get a product of their own (to buy them on a purchase order)."""
        Template = self.env['product.template']
        for line in self:
            booking = line.booking_id
            is_service = booking.booking_type == 'service'
            name = line.name if is_service else ' '.join(filter(None, [
                'Yarn', line.bom_line_id.composition, line.bom_line_id.construction]))
            product = self.env['product.product'].search([
                ('name', '=', name), ('tp_item_type', '=', 'service' if is_service else 'yarn')], limit=1)
            if not product:
                product = Template.create({
                    'name': name,
                    'type': 'service' if is_service else 'consu',
                    'is_storable': not is_service,
                    'sale_ok': False,
                    'purchase_ok': True,
                    'uom_id': self.env.ref('uom.product_uom_kgm').id,
                    'tp_item_type': 'service' if is_service else 'yarn',
                    'tp_composition': line.bom_line_id.composition,
                    'company_id': booking.company_id.id,
                }).product_variant_id
            line.write({'product_id': product.id, 'uom_id': product.uom_id.id})
