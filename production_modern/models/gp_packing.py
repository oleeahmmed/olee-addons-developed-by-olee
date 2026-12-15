"""Packing: cartons of a buyer order and style (solid, ratio or mixed assortment), carton labels,
the packing list, and the shipment through the order's delivery."""
from collections import OrderedDict

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.techpack_modern.models.constants import ASSORTMENTS

from .constants import CARTON_STATES, PACKING_STATES


def _fill(items, per_carton):
    """Fill cartons in order with [(colour, size, qty)…]: odd / mixed cartons."""
    cartons, current, room = [], [], per_carton
    for colour, size, qty in items:
        while qty > 0:
            take = min(qty, room)
            current.append((colour, size, take))
            qty -= take
            room -= take
            if room == 0:
                cartons.append(current)
                current, room = [], per_carton
    if current:
        cartons.append(current)
    return cartons


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    def _gp_variant_key(self, product):
        """(colourway, size) of a style variant (techpack_modern's helper)."""
        return self._tp_variant_key(product)


class GpPackingList(models.Model):
    _name = 'gp.packing.list'
    _description = 'Packing List'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _check_company_auto = True

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    state = fields.Selection(PACKING_STATES, default='draft', required=True, tracking=True, index=True, copy=False)
    sale_order_id = fields.Many2one('sale.order', string='Buyer Order', required=True, check_company=True,
                                    index=True, tracking=True, domain="[('state', '=', 'sale')]")
    techpack_id = fields.Many2one('tp.techpack', string='Style', required=True, check_company=True, index=True,
                                  domain="[('sale_order_ids', 'in', sale_order_id)]", tracking=True)
    style_no = fields.Char(related='techpack_id.style_no', store=True)
    buyer_id = fields.Many2one(related='sale_order_id.partner_id', store=True, string='Buyer')
    buyer_po = fields.Char(related='sale_order_id.client_order_ref', string='Buyer PO')
    destination_id = fields.Many2one(related='sale_order_id.tp_destination_country_id', string='Destination')
    ship_date = fields.Date('Ship Date', compute='_compute_from_order', store=True, readonly=False, precompute=True)
    pcs_per_carton = fields.Integer('Pcs / Carton', compute='_compute_from_style', store=True, readonly=False,
                                    precompute=True)
    assortment = fields.Selection(ASSORTMENTS, string='Assortment', compute='_compute_from_style', store=True,
                                  readonly=False, precompute=True, required=True)
    fold_method = fields.Selection(related='techpack_id.fold_method', string='Folding')
    polybag = fields.Char(related='techpack_id.polybag')
    carton_length = fields.Float('Carton L (cm)', default=60.0)
    carton_width = fields.Float('Carton W (cm)', default=40.0)
    carton_height = fields.Float('Carton H (cm)', default=30.0)
    carton_weight = fields.Float('Empty Carton (kg)', default=1.0, digits=(16, 2))
    piece_weight = fields.Float('Garment + Poly (kg / pc)', default=0.2, digits=(16, 3))
    shipping_mark = fields.Text('Shipping Mark', compute='_compute_from_style', store=True, readonly=False,
                                precompute=True)
    carton_ids = fields.One2many('gp.carton', 'packing_list_id', string='Carton List')
    carton_count = fields.Integer('Cartons', compute='_compute_totals', store=True)
    total_qty = fields.Integer('Pieces', compute='_compute_totals', store=True)
    packed_count = fields.Integer('Cartons Packed', compute='_compute_totals', store=True)
    packed_qty = fields.Integer('Pieces Packed', compute='_compute_totals', store=True)
    net_weight = fields.Float('Net Weight (kg)', compute='_compute_totals', store=True, digits=(16, 2))
    gross_weight = fields.Float('Gross Weight (kg)', compute='_compute_totals', store=True, digits=(16, 2))
    cbm = fields.Float('CBM', compute='_compute_totals', store=True, digits=(16, 3))
    picking_id = fields.Many2one('stock.picking', string='Delivery', readonly=True, copy=False, check_company=True)
    check_html = fields.Html('Order Check', compute='_compute_check_html', sanitize=False)
    production_ids = fields.Many2many('mrp.production', 'gp_packing_list_production_rel', 'packing_list_id',
                                      'production_id', string='Finished Goods Posts', copy=False, readonly=True)
    production_count = fields.Integer('Stock Posts', compute='_compute_production_count')
    stocked_qty = fields.Integer('Pieces in Stock', compute='_compute_totals', store=True,
                                 help='Packed pieces posted to the Finished Goods floor')
    note = fields.Text()

    @api.depends('sale_order_id')
    def _compute_from_order(self):
        for plist in self:
            plist.ship_date = plist.sale_order_id.tp_ex_factory_date or plist.ship_date

    @api.depends('techpack_id')
    def _compute_from_style(self):
        for plist in self:
            plist.pcs_per_carton = plist.techpack_id.pcs_per_carton or plist.pcs_per_carton or 24
            plist.shipping_mark = plist.techpack_id.carton_mark or plist.shipping_mark
            plist.assortment = plist.techpack_id.assortment or plist.assortment or 'solid'

    @api.depends('production_ids')
    def _compute_production_count(self):
        for plist in self:
            plist.production_count = len(plist.production_ids)

    @api.depends('carton_ids.qty', 'carton_ids.state', 'carton_ids.net_weight', 'carton_ids.gross_weight',
                 'carton_ids.cbm', 'carton_ids.stocked')
    def _compute_totals(self):
        for plist in self:
            cartons = plist.carton_ids
            packed = cartons.filtered(lambda c: c.state == 'packed')
            plist.update({
                'carton_count': len(cartons),
                'total_qty': sum(cartons.mapped('qty')),
                'packed_count': len(packed),
                'packed_qty': sum(packed.mapped('qty')),
                'stocked_qty': sum(cartons.filtered('stocked').mapped('qty')),
                'net_weight': sum(cartons.mapped('net_weight')),
                'gross_weight': sum(cartons.mapped('gross_weight')),
                'cbm': sum(cartons.mapped('cbm')),
            })

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('gp.packing.list') or 'New'
        return super().create(vals_list)

    # ------------------------------------------------------------------ quantities
    def _gp_order_quantities(self):
        """Ordered pieces per (colourway, size) of the style in the buyer order (the order's
        variant lines; the tech pack breakdown when the order has none)."""
        self.ensure_one()
        tp = self.techpack_id
        result = OrderedDict()
        lines = self.sale_order_id.order_line.filtered(
            lambda l: not l.display_type and l.product_id.product_tmpl_id == tp.product_tmpl_id and tp.product_tmpl_id)
        for line in lines:
            colour, size = tp._gp_variant_key(line.product_id)
            if colour and size:
                result[(colour, size)] = result.get((colour, size), 0) + int(line.product_uom_qty)
        if not result:
            rows = (tp.breakdown or {}).get('rows') or {}
            for colour in tp.colorway_ids:
                for size in tp.size_ids:
                    qty = int((rows.get(str(colour.id)) or {}).get(str(size.id)) or 0)
                    if qty:
                        result[(colour, size)] = qty
        return OrderedDict(sorted(result.items(), key=lambda kv: (kv[0][0].sequence, kv[0][0].id,
                                                                  kv[0][1].sequence, kv[0][1].id)))

    def _gp_listed_quantities(self, cartons):
        result = {}
        for line in cartons.line_ids:
            key = (line.colorway_id, line.size_id)
            result[key] = result.get(key, 0) + line.qty
        return result

    def _gp_remaining(self):
        """What is still to be packed: ordered − other packing lists − cartons already packed here."""
        self.ensure_one()
        others = self.search([('sale_order_id', '=', self.sale_order_id.id), ('techpack_id', '=', self.techpack_id.id),
                              ('state', '!=', 'cancel'), ('id', '!=', self.id)])
        taken = self._gp_listed_quantities(others.carton_ids | self.carton_ids.filtered(lambda c: c.state == 'packed'))
        remaining = OrderedDict()
        for key, qty in self._gp_order_quantities().items():
            rest = qty - taken.get(key, 0)
            if rest > 0:
                remaining[key] = rest
        return remaining

    def _gp_plan_cartons(self, quantities):
        """Carton contents for the quantities, by the style's assortment."""
        self.ensure_one()
        per_carton = self.pcs_per_carton
        items = [(colour, size, qty) for (colour, size), qty in quantities.items()]
        if self.assortment == 'mixed':
            return _fill(items, per_carton)
        cartons = []
        if self.assortment == 'ratio':
            ratio = {int(k): int(v) for k, v in ((self.techpack_id.breakdown or {}).get('ratio') or {}).items()
                     if int(v or 0) > 0}
            unit = sum(ratio.values())
            factor = max(per_carton // unit, 1) if unit else 0
            for colour in OrderedDict.fromkeys(c for c, _s, _q in items):
                rows = {size: qty for c, size, qty in items if c == colour}
                sizes = [s for s in rows if s.id in ratio]
                full = min((rows[s] // (ratio[s.id] * factor) for s in sizes), default=0) if factor and \
                    set(ratio) <= {s.id for s in rows} else 0
                if full:
                    cartons += [[(colour, s, ratio[s.id] * factor) for s in sizes]] * full
                rest = [(colour, s, rows[s] - (ratio[s.id] * factor * full if s.id in ratio else 0)) for s in rows]
                cartons += _fill([r for r in rest if r[2] > 0], per_carton)
            return cartons
        # solid colour, solid size: full cartons, then one odd carton per colour × size
        for colour, size, qty in items:
            full, rest = divmod(qty, per_carton)
            cartons += [[(colour, size, per_carton)]] * full
            if rest:
                cartons.append([(colour, size, rest)])
        return cartons

    def action_generate_cartons(self):
        """Cartons for what is still to pack (planned cartons are made again)."""
        for plist in self:
            if plist.state in ('packed', 'shipped', 'cancel'):
                raise UserError(self.env._("%s is closed.", plist.name))
            if plist.pcs_per_carton <= 0:
                raise UserError(self.env._("%s: give the pieces per carton.", plist.name))
            plist.carton_ids.filtered(lambda c: c.state == 'planned').unlink()
            remaining = plist._gp_remaining()
            if not remaining:
                raise UserError(self.env._("%s: nothing left to pack for this order and style.", plist.name))
            number = max(plist.carton_ids.mapped('carton_no'), default=0)
            vals = []
            for content in plist._gp_plan_cartons(remaining):
                number += 1
                vals.append({
                    'packing_list_id': plist.id, 'carton_no': number,
                    'line_ids': [Command.create({'colorway_id': c.id, 'size_id': s.id, 'qty': q}) for c, s, q in content],
                })
            self.env['gp.carton'].create(vals)
            if plist.state == 'draft':
                plist.state = 'packing'
        return True

    def _compute_check_html(self):
        """Ordered / in this list / packed per colour × size."""
        for plist in self:
            if not plist.sale_order_id or not plist.techpack_id:
                plist.check_html = False
                continue
            ordered = plist._gp_order_quantities()
            listed = plist._gp_listed_quantities(plist.carton_ids)
            packed = plist._gp_listed_quantities(plist.carton_ids.filtered(lambda c: c.state == 'packed'))
            keys = list(ordered) + [k for k in listed if k not in ordered]
            rows = []
            for key in keys:
                diff = listed.get(key, 0) - ordered.get(key, 0)
                colour = 'color: #dc2626;' if diff < 0 else ('color: #d97706;' if diff > 0 else '')
                rows.append(
                    '<tr><td>%s</td><td>%s</td><td class="text-end">%s</td><td class="text-end">%s</td>'
                    '<td class="text-end">%s</td><td class="text-end" style="%s">%+d</td></tr>' % (
                        key[0].name, key[1].name, ordered.get(key, 0), listed.get(key, 0), packed.get(key, 0),
                        colour, diff))
            plist.check_html = (
                '<table class="table table-sm o_gp_check"><thead><tr><th>%s</th><th>%s</th><th class="text-end">%s</th>'
                '<th class="text-end">%s</th><th class="text-end">%s</th><th class="text-end">%s</th></tr></thead>'
                '<tbody>%s</tbody></table>' % (
                    self.env._("Colour"), self.env._("Size"), self.env._("Ordered"), self.env._("In this list"),
                    self.env._("Packed"), self.env._("Difference"), ''.join(rows)))

    def _gp_carton_ranges(self):
        """Consecutive cartons with the same content as one packing list row: CTN 1–25 …"""
        self.ensure_one()
        ranges = []
        for carton in self.carton_ids.sorted('carton_no'):
            signature = tuple(sorted((l.colorway_id.id, l.size_id.id, l.qty) for l in carton.line_ids))
            last = ranges[-1] if ranges else None
            if last and last['signature'] == signature and last['to'] == carton.carton_no - 1:
                last['to'] = carton.carton_no
                last['count'] += 1
                last['qty'] += carton.qty
                last['net'] += carton.net_weight
                last['gross'] += carton.gross_weight
                last['cbm'] += carton.cbm
            else:
                ranges.append({
                    'signature': signature, 'from': carton.carton_no, 'to': carton.carton_no, 'count': 1,
                    'colours': ', '.join(dict.fromkeys(carton.line_ids.colorway_id.mapped('name'))),
                    'sizes': '  '.join('%s×%s' % (l.size_id.name, l.qty) for l in carton.line_ids),
                    'per_carton': carton.qty, 'qty': carton.qty, 'net': carton.net_weight,
                    'gross': carton.gross_weight, 'cbm': carton.cbm,
                })
        return ranges

    def _gp_size_summary(self):
        """Pieces per colour (rows) × size (columns) for the packing list's foot."""
        self.ensure_one()
        sizes = self.carton_ids.line_ids.size_id.sorted(lambda s: (s.sequence, s.id))
        table = OrderedDict()
        for line in self.carton_ids.line_ids.sorted(lambda l: (l.colorway_id.sequence, l.colorway_id.id)):
            row = table.setdefault(line.colorway_id, {})
            row[line.size_id] = row.get(line.size_id, 0) + line.qty
        return sizes, table

    # ------------------------------------------------------------------ finished goods
    def _gp_post_finished(self):
        """Packed cartons not yet in stock → one manufacturing order per colour × size variant:
        the style's materials consumed from the work-in-progress floors (fabric from cutting, the
        rest from sewing, as far as they are there), the pieces received on the Finished Goods floor.
        The orders hang on the buyer order (its produced quantity) and the delivery then ships
        real stock."""
        Location = self.env['stock.location']
        for plist in self:
            cartons = plist.carton_ids.filtered(lambda c: c.state == 'packed' and not c.stocked)
            tp = plist.techpack_id
            if not cartons or not tp.product_tmpl_id:
                continue
            company = plist.company_id
            finished = Location._gp_floor_location('finished', company)
            sewing = Location._gp_floor_location('sewing', company)
            cutting = Location._gp_floor_location('cutting', company)
            if not (finished and sewing and cutting):
                raise UserError(self.env._("%s: the company has no warehouse for the garment floors.", plist.name))
            variants = {tp._gp_variant_key(product): product for product in tp.product_tmpl_id.product_variant_ids}
            references = plist.sale_order_id.stock_reference_ids
            productions = self.env['mrp.production']
            for key, qty in plist._gp_listed_quantities(cartons).items():
                product = variants.get(key)
                if not product or qty <= 0:
                    raise UserError(self.env._("%(list)s: style %(style)s has no variant for %(colour)s / %(size)s.",
                                               list=plist.name, style=tp.style_no, colour=key[0].name, size=key[1].name))
                vals = {
                    'product_id': product.id, 'product_qty': qty, 'product_uom_id': product.uom_id.id,
                    'company_id': company.id, 'origin': plist.name,
                    'location_src_id': sewing.id, 'location_dest_id': finished.id,
                    'bom_id': tp.mrp_bom_id.id if tp.mrp_bom_id.product_tmpl_id == tp.product_tmpl_id else False,
                }
                if references:
                    vals['reference_ids'] = [Command.set(references.ids)]
                productions |= self.env['mrp.production'].create(vals)
            for move in productions.move_raw_ids:
                if move.product_id.product_tmpl_id.tp_item_type == 'fabric':
                    move.location_id = cutting
            productions.action_confirm()
            productions.move_raw_ids._action_assign()
            for move in productions.move_raw_ids:
                # consume what the floor holds (reserved); a missing material is left unconsumed
                move.picked = bool(move.quantity)
            for production in productions:
                production.qty_producing = production.product_qty
            productions.with_context(skip_consumption=True, skip_backorder=True, skip_redirection=True,
                                     mo_ids_to_backorder=[]).button_mark_done()
            cartons.write({'stocked': True})
            plist.production_ids = [Command.link(p.id) for p in productions]
            plist.message_post(body=self.env._("%(qty)s pieces posted to %(floor)s: %(orders)s",
                                               qty=sum(cartons.mapped('qty')), floor=finished.display_name,
                                               orders=', '.join(productions.mapped('name'))))

    def action_post_finished(self):
        self.filtered(lambda p: p.state in ('packing', 'packed'))._gp_post_finished()
        return True

    def action_view_productions(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Finished Goods Posts'),
                'res_model': 'mrp.production', 'views': [[False, 'list'], [False, 'form']],
                'domain': [('id', 'in', self.production_ids.ids)]}

    # ------------------------------------------------------------------ workflow
    def _gp_check_packed(self):
        for plist in self.filtered(lambda p: p.state == 'packing' and p.carton_ids
                                   and all(c.state == 'packed' for c in p.carton_ids)):
            plist.state = 'packed'
            plist.techpack_id._tna_done('packing', fields.Date.context_today(self))
            plist._gp_post_finished()

    def action_pack_all(self):
        self.carton_ids.filtered(lambda c: c.state == 'planned').action_pack()
        return True

    def action_ship(self):
        """Put the packed pieces on the order's delivery (by colour × size variant) and open it."""
        self.ensure_one()
        if self.state not in ('packing', 'packed'):
            raise UserError(self.env._("Pack the cartons of %s first.", self.name))
        if not self.packed_count:
            raise UserError(self.env._("%s: no carton is packed yet.", self.name))
        self._gp_post_finished()
        picking = self.picking_id.filtered(lambda p: p.state not in ('done', 'cancel')) or \
            self.sale_order_id.picking_ids.filtered(
                lambda p: p.picking_type_code == 'outgoing' and p.state not in ('done', 'cancel'))[:1]
        if not picking:
            raise UserError(self.env._("Order %s has no delivery to ship: its products must be storable goods.",
                                       self.sale_order_id.name))
        lists = self | self.search([('picking_id', '=', picking.id), ('state', 'in', ('packing', 'packed'))])
        lists.picking_id = picking
        packed = {}
        for plist in lists:
            for key, qty in plist._gp_listed_quantities(
                    plist.carton_ids.filtered(lambda c: c.state == 'packed')).items():
                packed[(plist.techpack_id, key)] = packed.get((plist.techpack_id, key), 0) + qty
        tp = self.techpack_id
        for move in picking.move_ids.filtered(lambda m: m.product_id.product_tmpl_id == tp.product_tmpl_id):
            key = tp._gp_variant_key(move.product_id)
            move.quantity = packed.get((tp, key), 0)
        picking.message_post(body=self.env._("Packed quantities from %s.", self._get_html_link()))
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.picking', 'res_id': picking.id,
                'views': [[False, 'form']]}

    def action_cancel(self):
        for plist in self:
            if plist.state == 'shipped':
                raise UserError(self.env._("%s is shipped.", plist.name))
            if plist.stocked_qty:
                raise UserError(self.env._("%s: its packed pieces are already in finished goods stock.", plist.name))
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.filtered(lambda p: p.state == 'cancel').write({'state': 'draft'})
        return True

    def action_print(self):
        return self.env.ref('production_modern.action_report_packing_list').report_action(self)

    def action_print_labels(self):
        return self.env.ref('production_modern.action_report_carton_labels').report_action(self.carton_ids)

    def action_view_cartons(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': 'gp.carton',
                'views': [[False, 'list'], [False, 'form']], 'domain': [('packing_list_id', '=', self.id)]}


class GpCarton(models.Model):
    _name = 'gp.carton'
    _description = 'Carton'
    _order = 'packing_list_id, carton_no'

    name = fields.Char('Carton Code', compute='_compute_name', store=True, index=True)
    packing_list_id = fields.Many2one('gp.packing.list', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='packing_list_id.company_id', store=True, index=True)
    sale_order_id = fields.Many2one(related='packing_list_id.sale_order_id', store=True, string='Order')
    techpack_id = fields.Many2one(related='packing_list_id.techpack_id', store=True, string='Style')
    carton_no = fields.Integer('CTN No.', required=True)
    line_ids = fields.One2many('gp.carton.line', 'carton_id', string='Carton Lines')
    qty = fields.Integer('Pieces', compute='_compute_measures', store=True)
    content = fields.Char(compute='_compute_measures', store=True)
    net_weight = fields.Float('N.W. (kg)', compute='_compute_measures', store=True, digits=(16, 2))
    gross_weight = fields.Float('G.W. (kg)', compute='_compute_measures', store=True, digits=(16, 2))
    cbm = fields.Float('CBM', compute='_compute_measures', store=True, digits=(16, 4))
    state = fields.Selection(CARTON_STATES, default='planned', required=True, index=True)
    packed_date = fields.Datetime('Packed At', readonly=True)
    packed_by = fields.Many2one('res.users', string='Packed By', readonly=True)
    stocked = fields.Boolean('In Stock', readonly=True, copy=False,
                             help='The pieces are posted to the Finished Goods floor')

    _list_no_uniq = models.Constraint('unique(packing_list_id, carton_no)', 'Carton numbers are unique in a list.')

    @api.depends('packing_list_id.name', 'carton_no')
    def _compute_name(self):
        for carton in self:
            carton.name = '%s-%04d' % (carton.packing_list_id.name or '', carton.carton_no)

    @api.depends('line_ids.qty', 'line_ids.colorway_id', 'line_ids.size_id', 'packing_list_id.piece_weight',
                 'packing_list_id.carton_weight', 'packing_list_id.carton_length', 'packing_list_id.carton_width',
                 'packing_list_id.carton_height')
    def _compute_measures(self):
        for carton in self:
            plist = carton.packing_list_id
            qty = sum(carton.line_ids.mapped('qty'))
            net = qty * plist.piece_weight
            carton.update({
                'qty': qty,
                'content': ', '.join('%s %s×%s' % (l.colorway_id.name or '', l.size_id.name or '', l.qty)
                                     for l in carton.line_ids),
                'net_weight': net,
                'gross_weight': net + plist.carton_weight if qty else 0.0,
                'cbm': plist.carton_length * plist.carton_width * plist.carton_height / 1e6 if qty else 0.0,
            })

    def action_pack(self):
        self.filtered(lambda c: c.state == 'planned').write(
            {'state': 'packed', 'packed_date': fields.Datetime.now(), 'packed_by': self.env.user.id})
        self.packing_list_id._gp_check_packed()
        return True

    def action_unpack(self):
        for carton in self:
            if carton.packing_list_id.state == 'shipped':
                raise UserError(self.env._("%s is shipped.", carton.packing_list_id.name))
            if carton.stocked:
                raise UserError(self.env._("Carton %s is already in finished goods stock.", carton.name))
        self.write({'state': 'planned', 'packed_date': False, 'packed_by': False})
        self.packing_list_id.filtered(lambda p: p.state == 'packed').write({'state': 'packing'})
        return True

    @api.model
    def gp_carton_scan(self, code):
        """Scan station "Carton": the carton label scanned when the carton is closed."""
        carton = self.search([('name', '=', (code or '').strip())], limit=1)
        if not carton:
            return {'ok': False, 'message': self.env._("No carton %s.", code)}
        if carton.state == 'packed':
            return {'ok': False, 'message': self.env._("Carton %s is already packed.", carton.name)}
        if carton.packing_list_id.state not in ('draft', 'packing'):
            return {'ok': False, 'message': self.env._("Packing list %s is closed.", carton.packing_list_id.name)}
        carton.action_pack()
        plist = carton.packing_list_id
        return {'ok': True,
                'message': self.env._("CTN %(no)s packed · %(content)s · %(done)s of %(total)s cartons",
                                      no=carton.carton_no, content=carton.content, done=plist.packed_count,
                                      total=plist.carton_count),
                'bundle': {'name': carton.name, 'style': plist.style_no or '', 'colour': plist.buyer_po or '',
                           'size': '', 'qty': carton.qty}}


class GpCartonLine(models.Model):
    _name = 'gp.carton.line'
    _description = 'Carton Content'
    _order = 'carton_id, id'

    carton_id = fields.Many2one('gp.carton', required=True, ondelete='cascade', index=True)
    colorway_id = fields.Many2one('tp.colorway', string='Colour', required=True)
    size_id = fields.Many2one('tp.size', string='Size', required=True)
    qty = fields.Integer('Pieces', required=True)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    gp_packing_list_ids = fields.One2many('gp.packing.list', 'sale_order_id', string='Packing Lists')
    gp_finished_qty = fields.Integer('Finished', compute='_compute_gp_packing')
    gp_packed_qty = fields.Integer('Packed', compute='_compute_gp_packing')
    gp_packing_count = fields.Integer(compute='_compute_gp_packing')

    def _compute_gp_packing(self):
        finished = dict(self.env['gp.finishing.entry']._read_group(
            [('sale_order_id', 'in', self.ids), ('process', '=', 'poly')], ['sale_order_id'], ['qty:sum']))
        for order in self:
            lists = order.gp_packing_list_ids.filtered(lambda p: p.state != 'cancel')
            order.gp_finished_qty = finished.get(order, 0)
            order.gp_packed_qty = sum(lists.mapped('packed_qty'))
            order.gp_packing_count = len(lists)

    def action_gp_view_packing(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Packing Lists'), 'res_model': 'gp.packing.list',
                'views': [[False, 'list'], [False, 'form']], 'domain': [('sale_order_id', '=', self.id)],
                'context': {'default_sale_order_id': self.id,
                            'default_techpack_id': self.techpack_ids[:1].id}}


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    gp_packing_list_ids = fields.One2many('gp.packing.list', 'picking_id', string='Packing Lists')

    def _action_done(self):
        result = super()._action_done()
        lists = self.gp_packing_list_ids.filtered(lambda p: p.state in ('packing', 'packed'))
        for plist in lists:
            plist.state = 'shipped'
            plist.techpack_id._tna_done('ex_factory', fields.Date.context_today(self))
        return result
