"""Garment fields on sales orders (buyer orders): job, season, merchandiser, ex-factory and
shipment schedule, tolerance, agent commission, colour × size lines from the tech pack, and the
order's production / shipment status. On confirmation the tech packs get their TNA plan and
quality plan by themselves."""
from odoo import api, fields, models
from odoo.fields import Command

from .constants import SHIP_MODES


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    tp_job_no = fields.Char('Job No.', copy=False, readonly=True, index='btree_not_null',
                            help="The factory's own number of this buyer order, given at confirmation")
    tp_order_status = fields.Selection([('projection', 'Projection'), ('confirmed', 'Confirmed')],
                                       string='Order Status', default='confirmed', tracking=True)
    tp_season_id = fields.Many2one('tp.season', string='Season')
    tp_merchandiser_id = fields.Many2one('res.users', string='Merchandiser', domain="[('share', '=', False)]")
    tp_ex_factory_date = fields.Date('Ex-Factory Date', compute='_compute_tp_ex_factory_date', store=True,
                                     readonly=False, tracking=True)
    tp_ship_mode = fields.Selection(SHIP_MODES, string='Ship Mode', default='sea')
    tp_port_of_loading = fields.Char('Port of Loading')
    tp_destination_country_id = fields.Many2one('res.country', string='Destination Country')
    tp_final_destination = fields.Char('Final Destination')
    tp_tolerance_pct = fields.Float('Ship Tolerance ±%', digits=(16, 1), default=3.0,
                                    help='Excess or short shipment the buyer accepts')
    tp_agent_id = fields.Many2one('res.partner', string='Agent / Buying House',
                                  compute='_compute_tp_agent', store=True, readonly=False)
    tp_commission_pct = fields.Float('Commission %', digits=(16, 2), compute='_compute_tp_agent', store=True,
                                     readonly=False)
    tp_commission_amount = fields.Monetary('Commission', compute='_compute_tp_commission_amount')
    tp_schedule_ids = fields.One2many('tp.shipment.schedule', 'order_id', string='Shipment Schedule', copy=True)

    tp_garment_qty = fields.Float('Order Qty (pcs)', compute='_compute_tp_status', digits=(16, 0))
    tp_produced_qty = fields.Float('Produced', compute='_compute_tp_status', digits=(16, 0))
    tp_delivered_qty = fields.Float('Shipped', compute='_compute_tp_status', digits=(16, 0))
    tp_shipped_pct = fields.Float('Shipped %', compute='_compute_tp_status', digits=(16, 1))
    tp_is_garment = fields.Boolean(compute='_compute_tp_status')
    tp_matrix_html = fields.Html('Colour × Size', compute='_compute_tp_matrix_html', sanitize=False)

    @api.depends('order_line.product_uom_qty', 'order_line.tp_colorway_id', 'order_line.tp_size_id')
    def _compute_tp_matrix_html(self):
        """The order as the buyer writes it: per style, colours down, sizes across, totals."""
        for order in self:
            lines = order.order_line.filtered(lambda l: not l.display_type and l.tp_techpack_id)
            blocks = []
            for tp in lines.tp_techpack_id:
                tp_lines = lines.filtered(lambda l: l.tp_techpack_id == tp)
                sizes = tp_lines.tp_size_id.sorted(lambda s: (s.sequence, s.id))
                colours = tp_lines.tp_colorway_id.sorted(lambda c: (c.sequence, c.id))
                qty = {}
                for line in tp_lines:
                    key = (line.tp_colorway_id.id, line.tp_size_id.id)
                    qty[key] = qty.get(key, 0) + line.product_uom_qty
                head = ''.join('<th class="text-end">%s</th>' % s.name for s in sizes)
                rows = []
                for colour in colours:
                    cells = [qty.get((colour.id, s.id), 0) for s in sizes]
                    swatch = ('<span style="display:inline-block;width:.75rem;height:.75rem;border-radius:50%%;'
                              'margin-right:.375rem;vertical-align:-1px;border:1px solid rgba(0,0,0,.15);'
                              'background:%s"></span>' % colour.hex_color) if colour.hex_color else ''
                    rows.append('<tr><td>%s%s</td>%s<td class="text-end fw-bold">%s</td></tr>' % (
                        swatch, colour.name, ''.join('<td class="text-end">%s</td>' % ('%g' % c if c else '–')
                                                     for c in cells), '%g' % sum(cells)))
                totals = ''.join('<td class="text-end fw-bold">%g</td>' % sum(qty.get((c.id, s.id), 0) for c in colours)
                                 for s in sizes)
                blocks.append(
                    '<div class="mb-3"><div class="fw-bold mb-1">%s%s</div>'
                    '<table class="table table-sm table-bordered mb-0" style="width:auto;min-width:50%%">'
                    '<thead><tr><th>%s</th>%s<th class="text-end">%s</th></tr></thead><tbody>%s</tbody>'
                    '<tfoot><tr><td class="fw-bold">%s</td>%s<td class="text-end fw-bold">%g</td></tr></tfoot>'
                    '</table></div>' % (
                        tp.style_no, (' · %s' % tp.style_name) if tp.style_name else '',
                        self.env._('Colour'), head, self.env._('Total'), ''.join(rows), self.env._('Total'), totals,
                        sum(qty.values())))
            order.tp_matrix_html = ''.join(blocks) or False

    @api.depends('partner_id')
    def _compute_tp_agent(self):
        for order in self:
            partner = order.partner_id.commercial_partner_id
            if partner.tp_agent_id or partner.tp_commission_pct:
                order.tp_agent_id = partner.tp_agent_id
                order.tp_commission_pct = partner.tp_commission_pct
            else:
                order.tp_agent_id = order.tp_agent_id
                order.tp_commission_pct = order.tp_commission_pct

    @api.depends('tp_schedule_ids.ex_factory_date')
    def _compute_tp_ex_factory_date(self):
        for order in self:
            dates = order.tp_schedule_ids.filtered('ex_factory_date').mapped('ex_factory_date')
            order.tp_ex_factory_date = min(dates) if dates else order.tp_ex_factory_date

    @api.depends('amount_untaxed', 'tp_commission_pct')
    def _compute_tp_commission_amount(self):
        for order in self:
            order.tp_commission_amount = order.amount_untaxed * (order.tp_commission_pct or 0.0) / 100

    def _compute_tp_status(self):
        for order in self:
            lines = order.order_line.filtered(lambda l: l.product_id.tp_item_type == 'finished')
            order.tp_is_garment = bool(lines or order.techpack_ids)
            qty = sum(lines.mapped('product_uom_qty'))
            order.tp_garment_qty = qty
            productions = order.mrp_production_ids.filtered(
                lambda p: p.state != 'cancel' and p.product_id.tp_item_type == 'finished')
            order.tp_produced_qty = sum(productions.mapped('qty_produced'))
            order.tp_delivered_qty = sum(lines.mapped('qty_delivered'))
            order.tp_shipped_pct = qty and order.tp_delivered_qty * 100 / qty

    @api.onchange('partner_id')
    def _onchange_tp_partner(self):
        if self.partner_id and not self.tp_destination_country_id:
            self.tp_destination_country_id = self.partner_id.commercial_partner_id.country_id

    # ------------------------------------------------------------------ lines from the tech pack
    def action_tp_load_breakdown(self):
        """One line per colour × size variant of each tech pack, with the breakdown quantity and
        the FOB price of the tech pack (variants are made when missing)."""
        for order in self:
            commands = []
            for tp in order.techpack_ids:
                tp._tp_sync_product()
                rows = (tp.breakdown or {}).get('rows') or {}
                existing = order.order_line.filtered(lambda l, tp=tp: l.product_id.product_tmpl_id == tp.product_tmpl_id)
                cells = []
                for colorway in tp.colorway_ids:
                    for size in tp.size_ids:
                        qty = (rows.get(str(colorway.id)) or {}).get(str(size.id), 0)
                        if qty:
                            cells.append((colorway, size, qty))
                if not cells and tp.order_qty:
                    cells = [(tp.colorway_ids[:1] or None, None, tp.order_qty)]
                for colorway, size, qty in cells:
                    variant = tp._tp_variant(colorway, size) or tp.product_tmpl_id.product_variant_id
                    line = existing.filtered(lambda l, v=variant: l.product_id == v)[:1]
                    if line:
                        line.product_uom_qty = qty
                        continue
                    commands.append(Command.create({
                        'product_id': variant.id, 'product_uom_qty': qty, 'price_unit': tp.fob_pc or 0.0,
                    }))
                if not order.tp_season_id and tp.season_id:
                    order.tp_season_id = tp.season_id
                if not order.tp_merchandiser_id and tp.user_id:
                    order.tp_merchandiser_id = tp.user_id
                if not order.tp_ex_factory_date and tp.ex_factory_date:
                    order.tp_ex_factory_date = tp.ex_factory_date
            if commands:
                order.order_line = commands
        return True

    # ------------------------------------------------------------------ confirmation
    def action_confirm(self):
        result = super().action_confirm()
        for order in self.filtered(lambda o: o.state == 'sale'):
            if not order.tp_job_no and order.tp_is_garment:
                order.tp_job_no = self.env['ir.sequence'].next_by_code('tp.job') or False
            order._tp_plan_techpacks()
        return result

    def _tp_plan_techpacks(self):
        """Tech packs of a confirmed order: style linked from the lines, ex-factory date, TNA plan
        (order confirmed = done) and the quality plan, made once."""
        self.ensure_one()
        styles = self.order_line.product_id.product_tmpl_id.tp_techpack_id
        if styles - self.techpack_ids:
            self.techpack_ids = [Command.link(tp.id) for tp in styles - self.techpack_ids]
        for tp in self.techpack_ids.filtered(lambda t: t.state not in ('superseded', 'cancel')):
            if not tp.ex_factory_date and self.tp_ex_factory_date:
                tp.ex_factory_date = self.tp_ex_factory_date
            if tp.ex_factory_date and not tp.tna_line_ids:
                tp.action_tna_plan()
            tp._tna_done('order_confirm', fields.Date.context_today(self))
            if not tp.qm_plan_count and (tp.spec_sheet or {}).get('rows') and tp.state in ('approved', 'production'):
                tp.sudo().action_create_quality_plan()

    def action_tp_view_bookings(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Bookings'), 'res_model': 'tp.booking',
            'views': [[False, 'list'], [False, 'form']],
            'domain': [('sale_order_ids', 'in', self.ids)],
        }


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    tp_techpack_id = fields.Many2one(related='product_id.product_tmpl_id.tp_techpack_id', string='Tech Pack', store=True)
    tp_style_no = fields.Char(related='tp_techpack_id.style_no', string='Style', store=True)
    tp_colorway_id = fields.Many2one('tp.colorway', string='Colour', compute='_compute_tp_colour_size', store=True)
    tp_size_id = fields.Many2one('tp.size', string='Size', compute='_compute_tp_colour_size', store=True)

    @api.depends('product_id', 'tp_techpack_id')
    def _compute_tp_colour_size(self):
        for line in self:
            tp = line.tp_techpack_id
            colour, size = tp._tp_variant_key(line.product_id) if tp and line.product_id else (False, False)
            line.tp_colorway_id = colour
            line.tp_size_id = size
    tp_fob_pc = fields.Monetary(related='tp_techpack_id.fob_pc', string='Costed FOB / pc',
                                currency_field='tp_currency_id')
    tp_cm_dz = fields.Monetary(related='tp_techpack_id.cm_cost', string='CM / dz', currency_field='tp_currency_id')
    tp_currency_id = fields.Many2one(related='tp_techpack_id.currency_id', string='Style Currency')


class TpShipmentSchedule(models.Model):
    _name = 'tp.shipment.schedule'
    _description = 'Shipment Schedule'
    _order = 'order_id, ex_factory_date, sequence, id'

    order_id = fields.Many2one('sale.order', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char('Lot / PO', help='Buyer PO split, lot or destination name')
    ex_factory_date = fields.Date('Ex-Factory', required=True)
    ship_mode = fields.Selection(SHIP_MODES, default='sea')
    destination_country_id = fields.Many2one('res.country', string='Destination')
    qty = fields.Integer('Qty (pcs)')
    shipped = fields.Boolean()
    note = fields.Char()
