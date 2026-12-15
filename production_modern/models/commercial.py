"""Packing lists → export invoices (Modern Commercial): goods, cartons, N.W., G.W. and CBM come
from the packed cartons, so the commercial invoice and its packing list match the floor."""
from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.commercial_modern.models.cm_export_lc import convert


class CmExportInvoice(models.Model):
    _inherit = 'cm.export.invoice'

    gp_packing_list_ids = fields.Many2many('gp.packing.list', 'gp_packing_list_export_invoice_rel', 'invoice_id',
                                           'packing_list_id', string='Packing Lists', copy=False,
                                           domain="[('sale_order_id', 'in', sale_order_ids), "
                                                  "('state', 'in', ('packed', 'shipped'))]")

    def _gp_check_packing_lists(self):
        for inv in self:
            others = self.search([('gp_packing_list_ids', 'in', inv.gp_packing_list_ids.ids), ('id', '!=', inv.id),
                                  ('state', '!=', 'cancel')])
            if others:
                taken = others.gp_packing_list_ids & inv.gp_packing_list_ids
                raise UserError(self.env._("%(lists)s already on export invoice %(invoice)s.",
                                           lists=', '.join(taken.mapped('name')), invoice=others[0].name))
            open_lists = inv.gp_packing_list_ids.filtered(lambda p: p.state not in ('packed', 'shipped'))
            if open_lists:
                raise UserError(self.env._("Pack every carton of %s first.", ', '.join(open_lists.mapped('name'))))

    def action_gp_load_packing(self):
        """Goods from the packed cartons: one line per order line (colour × size), with its pieces,
        cartons (CTN range), net and gross weight and volume."""
        for inv in self:
            if not inv.gp_packing_list_ids:
                raise UserError(self.env._("Pick the packing lists first."))
            inv._gp_check_packing_lists()
            orders = inv.gp_packing_list_ids.sale_order_id
            inv.sale_order_ids = [Command.link(o.id) for o in orders - inv.sale_order_ids]
            vals = []
            for plist in inv.gp_packing_list_ids.sorted('id'):
                vals += [Command.create(v) for v in inv._gp_lines_from_packing(plist)]
            inv.line_ids = [Command.clear()] + vals
            first = inv.gp_packing_list_ids[:1]
            inv.ex_factory_date = inv.ex_factory_date or first.ship_date
            inv.destination_country_id = inv.destination_country_id or first.destination_id
        return True

    def _gp_lines_from_packing(self, plist):
        self.ensure_one()
        tp = plist.techpack_id
        order = plist.sale_order_id
        sale_lines = {}
        for sl in order.order_line.filtered(lambda l: not l.display_type and tp.product_tmpl_id
                                            and l.product_id.product_tmpl_id == tp.product_tmpl_id):
            sale_lines.setdefault(tp._gp_variant_key(sl.product_id), sl)
        # each carton counts once, for the colour × size with the most pieces in it; its weight and
        # volume are shared by pieces
        data = {}
        for carton in plist.carton_ids.filtered(lambda c: c.state == 'packed').sorted('carton_no'):
            lines = carton.line_ids
            if not lines or not carton.qty:
                continue
            owner = max(lines, key=lambda l: (l.qty, -l.id))
            for line in lines:
                key = (line.colorway_id, line.size_id)
                row = data.setdefault(key, {'qty': 0, 'cartons': [], 'net': 0.0, 'gross': 0.0, 'cbm': 0.0})
                share = line.qty / carton.qty
                row['qty'] += line.qty
                row['net'] += carton.net_weight * share
                row['gross'] += carton.gross_weight * share
                row['cbm'] += carton.cbm * share
                if line == owner:
                    row['cartons'].append(carton.carton_no)
        vals = []
        for key, row in data.items():
            sl = sale_lines.get(key)
            if not sl:
                raise UserError(self.env._(
                    "%(list)s: order %(order)s has no line for %(colour)s / %(size)s.",
                    list=plist.name, order=order.name, colour=key[0].name, size=key[1].name))
            tmpl = sl.product_id.product_tmpl_id
            vals.append({
                'sale_line_id': sl.id,
                'product_id': sl.product_id.id,
                'name': sl.product_id.display_name,
                'buyer_po': order.client_order_ref or order.name,
                'style_no': tp.style_no,
                'hs_code': tmpl.hs_code if 'hs_code' in tmpl._fields else False,
                'quantity': row['qty'],
                'price_unit': convert(sl.price_unit, order.currency_id, self.currency_id, self.company_id,
                                      self.invoice_date),
                'cartons': len(row['cartons']),
                'carton_from': min(row['cartons'], default=0),
                'carton_to': max(row['cartons'], default=0),
                'net_weight': round(row['net'], 2),
                'gross_weight': round(row['gross'], 2),
                'cbm': round(row['cbm'], 4),
            })
        # rounding rest on the largest line, so the invoice totals are the packing list's
        if vals:
            biggest = max(vals, key=lambda v: v['quantity'])
            for field, total in (('net_weight', plist.net_weight), ('gross_weight', plist.gross_weight),
                                 ('cbm', plist.cbm)):
                biggest[field] = round(biggest[field] + total - sum(v[field] for v in vals), 4)
        return vals

    def action_ship(self):
        self._gp_check_packing_lists()
        return super().action_ship()


class GpPackingList(models.Model):
    _inherit = 'gp.packing.list'

    cm_export_invoice_ids = fields.Many2many('cm.export.invoice', 'gp_packing_list_export_invoice_rel',
                                             'packing_list_id', 'invoice_id', string='Export Invoices', copy=False)
    cm_export_invoice_id = fields.Many2one('cm.export.invoice', string='Export Invoice',
                                           compute='_compute_cm_export_invoice')

    @api.depends('cm_export_invoice_ids.state')
    def _compute_cm_export_invoice(self):
        for plist in self:
            plist.cm_export_invoice_id = plist.cm_export_invoice_ids.filtered(lambda i: i.state != 'cancel')[:1]

    def action_cm_export_invoice(self):
        """One export invoice for the selected packed lists (same buyer), goods loaded."""
        lists = self.filtered(lambda p: p.state in ('packed', 'shipped'))
        if lists != self:
            raise UserError(self.env._("Only packed or shipped packing lists go on an export invoice."))
        invoiced = lists.filtered('cm_export_invoice_id')
        if invoiced:
            raise UserError(self.env._("%s already on an export invoice.", ', '.join(invoiced.mapped('name'))))
        buyers = lists.sale_order_id.partner_id.commercial_partner_id
        if len(buyers) != 1 or len(lists.company_id) != 1:
            raise UserError(self.env._("Pick packing lists of one buyer and one company."))
        orders = lists.sale_order_id
        lc = orders.cm_export_lc_id[:1]
        invoice = self.env['cm.export.invoice'].create({
            'partner_id': buyers.id,
            'company_id': lists.company_id.id,
            'export_lc_id': lc.id,
            'sale_order_ids': [Command.set(orders.ids)],
            'gp_packing_list_ids': [Command.set(lists.ids)],
        })
        invoice.action_gp_load_packing()
        return {'type': 'ir.actions.act_window', 'res_model': 'cm.export.invoice', 'res_id': invoice.id,
                'views': [[False, 'form']]}

    def action_cm_view_export_invoice(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'cm.export.invoice',
                'res_id': self.cm_export_invoice_id.id, 'views': [[False, 'form']]}
