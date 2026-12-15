from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .cm_export_lc import convert
from .constants import CONTAINERS, COO_TYPES, SHIP_MODES, SUBMISSION_KINDS

STATES = [
    ('draft', 'Draft'),
    ('shipped', 'Shipped'),
    ('submitted', 'Docs Submitted'),
    ('accepted', 'Accepted'),
    ('realized', 'Realized'),
    ('cancel', 'Cancelled'),
]


class CmExportInvoice(models.Model):
    """One export shipment: commercial invoice, packing, EXP, B/L, certificate of origin,
    document submission to the bank and the realization of the proceeds."""
    _name = 'cm.export.invoice'
    _description = 'Export Invoice / Shipment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'invoice_date desc, id desc'
    _rec_names_search = ['name', 'exp_no', 'bl_no', 'partner_id']

    name = fields.Char('Invoice No.', required=True, copy=False, readonly=True, default='New', index=True)
    invoice_date = fields.Date('Invoice Date', required=True, default=fields.Date.context_today, tracking=True)
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one('res.partner', string='Buyer', required=True, tracking=True, index=True)
    consignee_id = fields.Many2one('res.partner', string='Consignee')
    notify_party_id = fields.Many2one('res.partner', string='Notify Party')
    export_lc_id = fields.Many2one('cm.export.lc', string='Export LC / Contract', tracking=True, index=True,
                                   domain="[('partner_id', '=', partner_id), ('state', '=', 'open')]")
    sale_order_ids = fields.Many2many('sale.order', 'cm_export_invoice_sale_order_rel', 'invoice_id', 'order_id',
                                      string='Buyer Orders',
                                      domain="[('partner_id', 'child_of', partner_id), ('state', '=', 'sale')]")
    currency_id = fields.Many2one('res.currency', required=True, compute='_compute_currency_id', store=True,
                                  readonly=False, precompute=True)
    incoterm_id = fields.Many2one('account.incoterms', string='Incoterm')
    user_id = fields.Many2one('res.users', string='Commercial Officer', default=lambda self: self.env.user)
    line_ids = fields.One2many('cm.export.invoice.line', 'invoice_id', string='Goods', copy=True)

    total_qty = fields.Float('Total Qty (pcs)', compute='_compute_totals', store=True, digits=(16, 0))
    total_cartons = fields.Integer('Cartons', compute='_compute_totals', store=True)
    net_weight = fields.Float('Net Weight (kg)', compute='_compute_totals', store=True, digits=(16, 2))
    gross_weight = fields.Float('Gross Weight (kg)', compute='_compute_totals', store=True, digits=(16, 2))
    cbm = fields.Float('Volume (CBM)', compute='_compute_totals', store=True, digits=(16, 3))
    amount_total = fields.Monetary('Invoice Value', compute='_compute_totals', store=True, tracking=True)

    # EXP & customs
    exp_no = fields.Char('EXP No.', tracking=True, copy=False)
    exp_date = fields.Date('EXP Date', copy=False)
    sb_no = fields.Char('Shipping Bill / Bill of Export No.', copy=False)
    sb_date = fields.Date('Shipping Bill Date', copy=False)

    # shipment
    ship_mode = fields.Selection(SHIP_MODES, default='sea', required=True)
    forwarder_id = fields.Many2one('res.partner', string='Freight Forwarder')
    cnf_agent_id = fields.Many2one('res.partner', string='C&F Agent')
    vessel = fields.Char('Vessel / Flight')
    voyage = fields.Char('Voyage No.')
    container_kind = fields.Selection(CONTAINERS, string='Container')
    container_no = fields.Char('Container No.')
    seal_no = fields.Char('Seal No.')
    port_of_loading_id = fields.Many2one('cm.port', string='Port of Loading',
                                         compute='_compute_from_lc', store=True, readonly=False)
    port_of_discharge = fields.Char('Port of Discharge', compute='_compute_from_lc', store=True, readonly=False)
    destination_country_id = fields.Many2one('res.country', string='Destination Country',
                                             compute='_compute_from_lc', store=True, readonly=False)
    ex_factory_date = fields.Date('Ex-Factory Date')
    etd = fields.Date('ETD')
    eta = fields.Date('ETA')
    bl_no = fields.Char('B/L or AWB No.', tracking=True, copy=False)
    bl_date = fields.Date('B/L or AWB Date', tracking=True, copy=False)

    # certificate of origin
    coo_type = fields.Selection(COO_TYPES, string='Certificate of Origin')
    coo_no = fields.Char('Certificate No.', copy=False)
    coo_date = fields.Date('Certificate Date', copy=False)

    # bank: documents and proceeds
    submission_date = fields.Date('Submitted to Bank', tracking=True, copy=False)
    submission_kind = fields.Selection(SUBMISSION_KINDS, default='collection', string='Submitted For')
    bank_ref = fields.Char('Bank Ref. (FDBC / Bill No.)', copy=False)
    submission_deadline = fields.Date('Presentation Deadline', compute='_compute_submission_deadline',
                                      help='B/L date + the presentation period of the LC')
    discrepancy = fields.Boolean('Discrepant Documents', tracking=True, copy=False)
    discrepancy_note = fields.Text('Discrepancies', copy=False)
    discrepancy_fee = fields.Monetary('Discrepancy Fee', copy=False)
    acceptance_date = fields.Date('Accepted On', tracking=True, copy=False)
    maturity_date = fields.Date('Maturity Date', compute='_compute_maturity_date', store=True, readonly=False,
                                tracking=True, copy=False)
    realized_date = fields.Date('Realized On', tracking=True, copy=False)
    realized_amount = fields.Monetary('Realized Amount', tracking=True, copy=False)
    deduction_amount = fields.Monetary('Bank Charges & Deductions', copy=False)
    short_realized = fields.Monetary('Short Realization', compute='_compute_short_realized', store=True)
    exchange_rate = fields.Float('Exchange Rate (BDT)', digits=(16, 4), copy=False,
                                 help='Rate the bank paid for one unit of the invoice currency')
    realized_bdt = fields.Monetary('Realized in BDT', compute='_compute_short_realized', store=True,
                                   currency_field='company_currency_id')
    company_currency_id = fields.Many2one(related='company_id.currency_id', string='Company Currency')
    incentive_claim_id = fields.Many2one('cm.incentive.claim', string='Cash Incentive Claim', copy=False, index=True)
    account_move_id = fields.Many2one('account.move', string='Customer Invoice', copy=False, readonly=True)
    overdue = fields.Boolean(compute='_compute_overdue')
    note = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('cm.export.invoice') or 'New'
        return super().create(vals_list)

    @api.depends('export_lc_id')
    def _compute_currency_id(self):
        for inv in self:
            inv.currency_id = (inv.export_lc_id.currency_id or inv.currency_id
                               or self.env.ref('base.USD', raise_if_not_found=False) or self.env.company.currency_id)

    @api.depends('export_lc_id')
    def _compute_from_lc(self):
        for inv in self:
            lc = inv.export_lc_id
            inv.port_of_loading_id = inv.port_of_loading_id or lc.port_of_loading_id
            inv.port_of_discharge = inv.port_of_discharge or lc.port_of_discharge
            inv.destination_country_id = inv.destination_country_id or lc.destination_country_id

    @api.depends('line_ids.quantity', 'line_ids.amount', 'line_ids.cartons', 'line_ids.net_weight',
                 'line_ids.gross_weight', 'line_ids.cbm')
    def _compute_totals(self):
        for inv in self:
            lines = inv.line_ids
            inv.total_qty = sum(lines.mapped('quantity'))
            inv.total_cartons = sum(lines.mapped('cartons'))
            inv.net_weight = sum(lines.mapped('net_weight'))
            inv.gross_weight = sum(lines.mapped('gross_weight'))
            inv.cbm = sum(lines.mapped('cbm'))
            inv.amount_total = sum(lines.mapped('amount'))

    @api.depends('bl_date', 'export_lc_id.presentation_days')
    def _compute_submission_deadline(self):
        for inv in self:
            days = inv.export_lc_id.presentation_days or 21
            inv.submission_deadline = inv.bl_date and inv.bl_date + timedelta(days=days)

    @api.depends('export_lc_id.payment_term', 'export_lc_id.tenor_days', 'export_lc_id.tenor_from',
                 'bl_date', 'acceptance_date', 'submission_date')
    def _compute_maturity_date(self):
        for inv in self:
            lc = inv.export_lc_id
            if lc.payment_term == 'usance':
                start = {'bl': inv.bl_date, 'acceptance': inv.acceptance_date,
                         'submission': inv.submission_date}.get(lc.tenor_from or 'bl')
                inv.maturity_date = start and start + timedelta(days=lc.tenor_days or 0) or inv.maturity_date
            elif lc.payment_term == 'sight':
                inv.maturity_date = inv.acceptance_date or inv.submission_date or inv.maturity_date
            else:
                inv.maturity_date = inv.maturity_date

    @api.depends('amount_total', 'realized_amount', 'deduction_amount', 'state', 'exchange_rate')
    def _compute_short_realized(self):
        for inv in self:
            done = inv.state == 'realized'
            inv.short_realized = inv.amount_total - inv.realized_amount - inv.deduction_amount if done else 0.0
            inv.realized_bdt = inv.realized_amount * (inv.exchange_rate or 0.0)

    def _compute_overdue(self):
        today = fields.Date.context_today(self)
        for inv in self:
            inv.overdue = bool(inv.state == 'accepted' and inv.maturity_date and inv.maturity_date < today) or bool(
                inv.state == 'shipped' and inv.submission_deadline and inv.submission_deadline < today)

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        if self.partner_id:
            self.consignee_id = self.consignee_id or self.partner_id
            if self.export_lc_id.partner_id != self.partner_id:
                lcs = self.env['cm.export.lc'].search([('partner_id', '=', self.partner_id.id), ('state', '=', 'open')])
                self.export_lc_id = lcs if len(lcs) == 1 else False

    @api.onchange('export_lc_id')
    def _onchange_export_lc_id(self):
        lc = self.export_lc_id
        if lc:
            self.incoterm_id = self.incoterm_id or lc.incoterm_id
            if not self.sale_order_ids:
                self.sale_order_ids = lc.sale_order_ids.filtered(lambda o: o.state == 'sale')

    # ------------------------------------------------------------------ goods from the orders
    def action_load_orders(self):
        """Fill the goods from the buyer orders: what is still not on another export invoice."""
        for inv in self:
            if not inv.sale_order_ids:
                raise UserError(_('Pick the buyer orders first.'))
            taken = {}
            others = self.env['cm.export.invoice.line'].search([
                ('sale_line_id', 'in', inv.sale_order_ids.order_line.ids),
                ('invoice_id', '!=', inv.id), ('invoice_id.state', '!=', 'cancel')])
            for line in others:
                taken[line.sale_line_id.id] = taken.get(line.sale_line_id.id, 0.0) + line.quantity
            vals = []
            for order in inv.sale_order_ids:
                for sl in order.order_line.filtered(lambda l: not l.display_type and l.product_id.type != 'service'):
                    qty = (sl.qty_delivered or sl.product_uom_qty) - taken.get(sl.id, 0.0)
                    if qty <= 0:
                        continue
                    vals.append(Command.create({
                        'sale_line_id': sl.id,
                        'product_id': sl.product_id.id,
                        'name': sl.product_id.display_name,
                        'buyer_po': order.client_order_ref or order.name,
                        'hs_code': sl.product_id.product_tmpl_id._fields.get('hs_code')
                        and sl.product_id.product_tmpl_id.hs_code or False,
                        'quantity': qty,
                        'price_unit': convert(sl.price_unit, order.currency_id, inv.currency_id,
                                              inv.company_id, inv.invoice_date),
                    }))
            inv.line_ids = [Command.clear()] + vals
        return True

    # ------------------------------------------------------------------ workflow
    def action_ship(self):
        for inv in self:
            if not inv.line_ids:
                raise UserError(_('Add the goods of invoice %s.', inv.name))
            if not inv.exp_no:
                raise UserError(_('Enter the EXP number of invoice %s.', inv.name))
        self.state = 'shipped'

    def action_submit(self):
        for inv in self:
            if not inv.bl_no:
                raise UserError(_('Enter the B/L or AWB number of invoice %s before submitting.', inv.name))
            inv.submission_date = inv.submission_date or fields.Date.context_today(inv)
        self.state = 'submitted'

    def action_accept(self):
        for inv in self:
            inv.acceptance_date = inv.acceptance_date or fields.Date.context_today(inv)
        self.state = 'accepted'

    def action_realize(self):
        for inv in self:
            if not inv.realized_amount:
                raise UserError(_('Enter the realized amount of invoice %s.', inv.name))
            inv.realized_date = inv.realized_date or fields.Date.context_today(inv)
        self.state = 'realized'

    def action_cancel(self):
        if self.filtered('incentive_claim_id'):
            raise UserError(_('This invoice is in a cash incentive claim.'))
        self.state = 'cancel'

    def action_draft(self):
        self.state = 'draft'

    def action_create_move(self):
        """Odoo customer invoice for the shipment (links the sales order lines: they become invoiced)."""
        self.ensure_one()
        if self.account_move_id:
            return self.action_view_move()
        if not self.line_ids:
            raise UserError(_('Add the goods first.'))
        lines = []
        for line in self.line_ids:
            vals = {
                'product_id': line.product_id.id,
                'name': line.name,
                'quantity': line.quantity,
                'price_unit': line.price_unit,
            }
            if line.sale_line_id:
                vals['sale_line_ids'] = [Command.link(line.sale_line_id.id)]
                vals['tax_ids'] = [Command.set(line.sale_line_id.tax_ids.ids)]
            lines.append(Command.create(vals))
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'currency_id': self.currency_id.id,
            'invoice_date': self.invoice_date,
            'ref': ' · '.join(filter(None, [self.name, self.exp_no])),
            'invoice_incoterm_id': self.incoterm_id.id,
            'company_id': self.company_id.id,
            'invoice_line_ids': lines,
        })
        self.account_move_id = move
        return self.action_view_move()

    def action_view_move(self):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move',
                'res_id': self.account_move_id.id, 'view_mode': 'form'}

    def action_print_invoice(self):
        return self.env.ref('commercial_modern.action_report_commercial_invoice').report_action(self)

    def action_print_packing(self):
        return self.env.ref('commercial_modern.action_report_packing_list').report_action(self)


class CmExportInvoiceLine(models.Model):
    _name = 'cm.export.invoice.line'
    _description = 'Export Invoice Line'
    _order = 'invoice_id, sequence, id'

    invoice_id = fields.Many2one('cm.export.invoice', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    currency_id = fields.Many2one(related='invoice_id.currency_id')
    sale_line_id = fields.Many2one('sale.order.line', string='Order Line', index='btree_not_null')
    product_id = fields.Many2one('product.product', string='Product')
    name = fields.Char('Description', required=True)
    buyer_po = fields.Char('Buyer PO')
    style_no = fields.Char('Style')
    hs_code = fields.Char('HS Code')
    quantity = fields.Float('Qty (pcs)', digits=(16, 0))
    price_unit = fields.Monetary('Unit Price', currency_field='currency_id')
    amount = fields.Monetary(compute='_compute_amount', store=True, currency_field='currency_id')
    cartons = fields.Integer()
    carton_from = fields.Integer('Carton From')
    carton_to = fields.Integer('Carton To')
    net_weight = fields.Float('N.W. (kg)', digits=(16, 2))
    gross_weight = fields.Float('G.W. (kg)', digits=(16, 2))
    cbm = fields.Float('CBM', digits=(16, 3))

    @api.depends('quantity', 'price_unit')
    def _compute_amount(self):
        for line in self:
            line.amount = line.quantity * line.price_unit

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.name = self.name or self.product_id.display_name
            self.style_no = self.style_no or self.product_id.default_code
            tmpl = self.product_id.product_tmpl_id
            if 'hs_code' in tmpl._fields and not self.hs_code:
                self.hs_code = tmpl.hs_code

    @api.onchange('carton_from', 'carton_to')
    def _onchange_carton_range(self):
        if self.carton_from and self.carton_to >= self.carton_from:
            self.cartons = self.carton_to - self.carton_from + 1
