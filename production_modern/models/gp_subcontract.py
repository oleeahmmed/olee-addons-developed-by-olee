"""Subcontract (outside processing): cut panels or garments sent to a printer, embroiderer, washing
plant… on a delivery challan that is also the gate pass, received back on return challans
(good / damaged), billed at a rate per piece. Bundles out at a subcontractor cannot be scanned into
sewing or finishing until they are back."""
from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from .constants import SUBCONTRACT_PROCESSES, SUBCONTRACT_STATES


class GpSubcontract(models.Model):
    _name = 'gp.subcontract'
    _description = 'Subcontract Challan'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char('Challan No.', required=True, copy=False, readonly=True, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    state = fields.Selection(SUBCONTRACT_STATES, default='draft', required=True, tracking=True, index=True,
                             copy=False)
    partner_id = fields.Many2one('res.partner', string='Subcontractor', required=True, tracking=True, index=True,
                                 check_company=True)
    process = fields.Selection(SUBCONTRACT_PROCESSES, required=True, default='print', tracking=True, index=True)
    techpack_id = fields.Many2one('tp.techpack', string='Style', required=True, index=True, check_company=True,
                                  tracking=True)
    style_no = fields.Char(related='techpack_id.style_no', store=True)
    buyer_id = fields.Many2one(related='techpack_id.partner_id', store=True, string='Buyer')
    sale_order_id = fields.Many2one('sale.order', string='Buyer Order', index='btree_not_null', check_company=True,
                                    domain="[('techpack_ids', 'in', techpack_id), ('state', '=', 'sale')]")
    date = fields.Date('Sent On', required=True, default=fields.Date.context_today, tracking=True)
    expected_date = fields.Date('Due Back', tracking=True)
    rate = fields.Float('Rate / pc', digits='Product Price', tracking=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    vehicle_no = fields.Char('Vehicle No.')
    carrier = fields.Char('Carried By', help='Driver / person taking the goods out')
    line_ids = fields.One2many('gp.subcontract.line', 'subcontract_id', string='Challan Lines', copy=True)
    receipt_ids = fields.One2many('gp.subcontract.receipt', 'subcontract_id', string='Return Challans')
    sent_qty = fields.Integer('Sent', compute='_compute_totals', store=True)
    received_qty = fields.Integer('Received', compute='_compute_totals', store=True)
    reject_qty = fields.Integer('Damaged', compute='_compute_totals', store=True)
    balance_qty = fields.Integer('At Subcontractor', compute='_compute_totals', store=True)
    amount = fields.Monetary('Bill Amount', compute='_compute_totals', store=True,
                             help='Good pieces received × rate')
    bill_id = fields.Many2one('account.move', string='Vendor Bill', readonly=True, copy=False, check_company=True)
    receipt_count = fields.Integer(compute='_compute_receipt_count')
    late = fields.Boolean(compute='_compute_late', search='_search_late')
    note = fields.Text()

    @api.depends('line_ids.qty', 'line_ids.received_qty', 'line_ids.reject_qty', 'rate')
    def _compute_totals(self):
        for sc in self:
            lines = sc.line_ids
            sc.sent_qty = sum(lines.mapped('qty'))
            sc.received_qty = sum(lines.mapped('received_qty'))
            sc.reject_qty = sum(lines.mapped('reject_qty'))
            sc.balance_qty = sum(lines.mapped('balance_qty'))
            sc.amount = sc.received_qty * sc.rate

    def _compute_receipt_count(self):
        for sc in self:
            sc.receipt_count = len(sc.receipt_ids)

    def _compute_late(self):
        today = fields.Date.context_today(self)
        for sc in self:
            sc.late = sc.state in ('sent', 'partial') and bool(sc.expected_date) and sc.expected_date < today

    def _search_late(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise UserError(self.env._("Unsupported search on Late."))
        domain = [('state', 'in', ('sent', 'partial')), ('expected_date', '<', fields.Date.context_today(self))]
        return Domain(domain) if (operator == '=') == value else ~Domain(domain)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('gp.subcontract') or 'New'
        return super().create(vals_list)

    @api.onchange('techpack_id')
    def _onchange_techpack_id(self):
        if self.techpack_id and self.sale_order_id not in self.techpack_id.sale_order_ids:
            self.sale_order_id = self.techpack_id.sale_order_ids.filtered(lambda o: o.state == 'sale')[:1]

    # ------------------------------------------------------------------ workflow
    def action_send(self):
        """The goods leave the factory: the challan is the gate pass; bundles are marked outside."""
        for sc in self:
            if sc.state != 'draft':
                continue
            if not sc.line_ids or not sc.sent_qty:
                raise UserError(self.env._("%s: add what goes out.", sc.name))
            bundles = sc.line_ids.bundle_id
            for bundle in bundles:
                if bundle.gp_subcontract_id:
                    raise UserError(self.env._("Bundle %(bundle)s is already at %(party)s (%(challan)s).",
                                               bundle=bundle.name, party=bundle.gp_subcontract_id.partner_id.name,
                                               challan=bundle.gp_subcontract_id.name))
                if bundle.state == 'reject':
                    raise UserError(self.env._("Bundle %s is rejected.", bundle.name))
                if bundle.techpack_id != sc.techpack_id:
                    raise UserError(self.env._("Bundle %(bundle)s is not of style %(style)s.",
                                               bundle=bundle.name, style=sc.style_no))
            bundles.gp_subcontract_id = sc
            sc.state = 'sent'
        return True

    def action_receive(self):
        """A return challan with everything still out, to adjust and confirm."""
        self.ensure_one()
        if self.state not in ('sent', 'partial'):
            raise UserError(self.env._("%s is not out.", self.name))
        receipt = self.receipt_ids.filtered(lambda r: r.state == 'draft')[:1]
        if not receipt:
            receipt = self.env['gp.subcontract.receipt'].create({
                'subcontract_id': self.id,
                'line_ids': [Command.create({'line_id': line.id, 'qty': line.balance_qty})
                             for line in self.line_ids if line.balance_qty > 0],
            })
        return {'type': 'ir.actions.act_window', 'res_model': 'gp.subcontract.receipt', 'res_id': receipt.id,
                'views': [[False, 'form']], 'name': self.env._('Return Challan')}

    def _gp_update_state(self):
        for sc in self.filtered(lambda s: s.state in ('sent', 'partial')):
            back = sc.received_qty + sc.reject_qty
            sc.state = 'done' if sc.balance_qty <= 0 else ('partial' if back else 'sent')
        for line in self.line_ids.filtered(lambda l: l.bundle_id and l.balance_qty <= 0):
            if line.bundle_id.gp_subcontract_id == line.subcontract_id:
                line.bundle_id.gp_subcontract_id = False

    def action_create_bill(self):
        """Vendor bill for the good pieces received, on the order's analytic account."""
        self.ensure_one()
        if self.bill_id and self.bill_id.state != 'cancel':
            return self.action_view_bill()
        if not self.received_qty:
            raise UserError(self.env._("%s: nothing received yet to bill.", self.name))
        if not self.rate:
            raise UserError(self.env._("%s: set the rate per piece first.", self.name))
        process = dict(self._fields['process'].selection).get(self.process)
        line = {
            'name': self.env._("%(process)s · %(style)s · %(challan)s",
                               process=process, style=self.style_no or '', challan=self.name),
            'quantity': self.received_qty, 'price_unit': self.rate,
        }
        analytic = self.sale_order_id.tp_analytic_account_id
        if analytic:
            line['analytic_distribution'] = {str(analytic.id): 100}
        self.bill_id = self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'in_invoice', 'partner_id': self.partner_id.id, 'invoice_origin': self.name,
            'ref': self.name, 'company_id': self.company_id.id,
            'invoice_line_ids': [Command.create(line)],
        })
        return self.action_view_bill()

    def action_view_bill(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': self.bill_id.id,
                'views': [[False, 'form']]}

    def action_view_receipts(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Return Challans'),
                'res_model': 'gp.subcontract.receipt', 'views': [[False, 'list'], [False, 'form']],
                'domain': [('subcontract_id', '=', self.id)], 'context': {'default_subcontract_id': self.id}}

    def action_cancel(self):
        for sc in self:
            if sc.receipt_ids.filtered(lambda r: r.state == 'done'):
                raise UserError(self.env._("%s: goods already came back on it.", sc.name))
            sc.line_ids.bundle_id.filtered(lambda b: b.gp_subcontract_id == sc).gp_subcontract_id = False
            sc.receipt_ids.unlink()
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.filtered(lambda s: s.state == 'cancel').write({'state': 'draft'})
        return True

    def action_print(self):
        return self.env.ref('production_modern.action_report_subcontract_challan').report_action(self)


class GpSubcontractLine(models.Model):
    _name = 'gp.subcontract.line'
    _description = 'Subcontract Challan Line'
    _order = 'subcontract_id, sequence, id'

    subcontract_id = fields.Many2one('gp.subcontract', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    techpack_id = fields.Many2one(related='subcontract_id.techpack_id')
    bundle_id = fields.Many2one('gp.bundle', string='Bundle', index='btree_not_null',
                                domain="[('techpack_id', '=', techpack_id), ('gp_subcontract_id', '=', False),"
                                       " ('state', '!=', 'reject')]")
    colorway_id = fields.Many2one('tp.colorway', string='Colour', compute='_compute_from_bundle', store=True,
                                  readonly=False, precompute=True, domain="[('techpack_id', '=', techpack_id)]")
    size_id = fields.Many2one('tp.size', string='Size', compute='_compute_from_bundle', store=True, readonly=False,
                              precompute=True)
    description = fields.Char('Parts / Description', help='e.g. front panel, back panel, full garment')
    qty = fields.Integer('Sent', compute='_compute_from_bundle', store=True, readonly=False, precompute=True)
    receipt_line_ids = fields.One2many('gp.subcontract.receipt.line', 'line_id', string='Returns')
    received_qty = fields.Integer('Received', compute='_compute_received', store=True)
    reject_qty = fields.Integer('Damaged', compute='_compute_received', store=True)
    balance_qty = fields.Integer('Balance', compute='_compute_received', store=True)

    @api.depends('bundle_id')
    def _compute_from_bundle(self):
        for line in self:
            bundle = line.bundle_id
            if bundle:
                line.colorway_id = bundle.colorway_id
                line.size_id = bundle.size_id
                line.qty = bundle.qty - bundle.reject_qty
            else:
                line.qty = line.qty or 0

    @api.depends('qty', 'receipt_line_ids.qty', 'receipt_line_ids.reject_qty', 'receipt_line_ids.receipt_id.state')
    def _compute_received(self):
        for line in self:
            done = line.receipt_line_ids.filtered(lambda r: r.receipt_id.state == 'done')
            line.received_qty = sum(done.mapped('qty'))
            line.reject_qty = sum(done.mapped('reject_qty'))
            line.balance_qty = line.qty - line.received_qty - line.reject_qty

    def _compute_display_name(self):
        for line in self:
            parts = [line.bundle_id.name, line.colorway_id.name, line.size_id.name, line.description]
            line.display_name = ' · '.join(p for p in parts if p) or line.subcontract_id.name


class GpSubcontractReceipt(models.Model):
    _name = 'gp.subcontract.receipt'
    _description = 'Subcontract Return Challan'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char('Receipt No.', required=True, copy=False, readonly=True, default='New')
    subcontract_id = fields.Many2one('gp.subcontract', string='Challan', required=True, ondelete='cascade',
                                     index=True)
    company_id = fields.Many2one(related='subcontract_id.company_id', store=True, index=True)
    partner_id = fields.Many2one(related='subcontract_id.partner_id', store=True, string='Subcontractor')
    techpack_id = fields.Many2one(related='subcontract_id.techpack_id', store=True, string='Style')
    date = fields.Date('Received On', required=True, default=fields.Date.context_today)
    party_ref = fields.Char("Their Challan No.")
    state = fields.Selection([('draft', 'Draft'), ('done', 'Received')], default='draft', required=True,
                             tracking=True, copy=False)
    line_ids = fields.One2many('gp.subcontract.receipt.line', 'receipt_id', string='Returned Lines')
    qty = fields.Integer('Good', compute='_compute_totals', store=True)
    reject_qty = fields.Integer('Damaged', compute='_compute_totals', store=True)
    note = fields.Text()

    @api.depends('line_ids.qty', 'line_ids.reject_qty')
    def _compute_totals(self):
        for receipt in self:
            receipt.qty = sum(receipt.line_ids.mapped('qty'))
            receipt.reject_qty = sum(receipt.line_ids.mapped('reject_qty'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('gp.subcontract.receipt') or 'New'
        return super().create(vals_list)

    def action_done(self):
        """Goods back in: damaged pieces become rejects of their bundle; a bundle fully back is free
        for sewing / finishing again."""
        for receipt in self.filtered(lambda r: r.state == 'draft'):
            lines = receipt.line_ids.filtered(lambda l: l.qty or l.reject_qty)
            if not lines:
                raise UserError(self.env._("%s: enter what came back.", receipt.name))
            for line in lines:
                if line.qty < 0 or line.reject_qty < 0:
                    raise UserError(self.env._("Quantities cannot be negative."))
                if line.qty + line.reject_qty > line.line_id.balance_qty:
                    raise UserError(self.env._("%(line)s: %(back)s back but only %(out)s are out.",
                                               line=line.line_id.display_name, back=line.qty + line.reject_qty,
                                               out=line.line_id.balance_qty))
            (receipt.line_ids - lines).unlink()
            receipt.state = 'done'
            for line in lines.filtered(lambda l: l.reject_qty and l.line_id.bundle_id):
                line.line_id.bundle_id.reject_qty += line.reject_qty
            receipt.subcontract_id._gp_update_state()
            receipt.subcontract_id.message_post(body=self.env._(
                "%(receipt)s: %(good)s good, %(bad)s damaged back.",
                receipt=receipt._get_html_link(), good=receipt.qty, bad=receipt.reject_qty))
        return True


class GpSubcontractReceiptLine(models.Model):
    _name = 'gp.subcontract.receipt.line'
    _description = 'Subcontract Return Line'

    receipt_id = fields.Many2one('gp.subcontract.receipt', required=True, ondelete='cascade', index=True)
    subcontract_id = fields.Many2one(related='receipt_id.subcontract_id')
    line_id = fields.Many2one('gp.subcontract.line', string='Sent Line', required=True, ondelete='cascade',
                              domain="[('subcontract_id', '=', subcontract_id)]")
    out_qty = fields.Integer('Out', related='line_id.balance_qty')
    qty = fields.Integer('Good')
    reject_qty = fields.Integer('Damaged')


class GpBundle(models.Model):
    _inherit = 'gp.bundle'

    gp_subcontract_id = fields.Many2one('gp.subcontract', string='At Subcontractor', readonly=True, copy=False,
                                        index='btree_not_null')

    def _gp_check_inside(self):
        for bundle in self.filtered('gp_subcontract_id'):
            sc = bundle.gp_subcontract_id
            raise UserError(self.env._("Bundle %(bundle)s is out at %(party)s for %(process)s (%(challan)s).",
                                       bundle=bundle.name, party=sc.partner_id.name,
                                       process=dict(sc._fields['process'].selection).get(sc.process),
                                       challan=sc.name))

    def action_gp_receive_finishing(self):
        self._gp_check_inside()
        return super().action_gp_receive_finishing()


class GpSewingOutput(models.Model):
    _inherit = 'gp.sewing.output'

    def _gp_scan_bundle(self, line, bundle, kind):
        bundle._gp_check_inside()
        return super()._gp_scan_bundle(line, bundle, kind)


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    gp_subcontract_ids = fields.One2many('gp.subcontract', 'techpack_id', string='Subcontract Challans')
    gp_subcontract_out_qty = fields.Integer('At Subcontractors', compute='_compute_gp_subcontract')

    def _compute_gp_subcontract(self):
        for tp in self:
            tp.gp_subcontract_out_qty = sum(tp.gp_subcontract_ids.filtered(
                lambda s: s.state in ('sent', 'partial')).mapped('balance_qty'))

    def action_gp_view_subcontracts(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.env._('Subcontract Challans'),
                'res_model': 'gp.subcontract', 'views': [[False, 'list'], [False, 'form']],
                'domain': [('techpack_id', '=', self.id)], 'context': {'default_techpack_id': self.id}}
