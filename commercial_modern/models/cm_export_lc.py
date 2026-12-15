from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .constants import PAYMENT_TERMS, TENOR_FROM

STATES = [
    ('draft', 'Draft'),
    ('open', 'Running'),
    ('closed', 'Closed'),
    ('cancel', 'Cancelled'),
]


def convert(amount, from_currency, to_currency, company, date):
    """Amount in another currency (Odoo's rates of that date); same currency → as is."""
    if not amount or not from_currency or not to_currency or from_currency == to_currency:
        return amount or 0.0
    return from_currency._convert(amount, to_currency, company, date or fields.Date.context_today(company))


class CmExportLc(models.Model):
    _name = 'cm.export.lc'
    _description = 'Export LC / Sales Contract'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'lc_date desc, id desc'
    _rec_names_search = ['name', 'lc_no', 'partner_id']

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New', index=True)
    lc_type = fields.Selection([('lc', 'Master LC'), ('contract', 'Sales Contract')], string='Type',
                               default='lc', required=True, tracking=True)
    lc_no = fields.Char('LC / Contract No.', required=True, tracking=True, index=True, copy=False)
    lc_date = fields.Date('Issue Date', required=True, default=fields.Date.context_today, tracking=True)
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one('res.partner', string='Buyer (Applicant)', required=True, tracking=True, index=True)
    issuing_bank_id = fields.Many2one('res.bank', string='Issuing Bank')
    advising_bank_id = fields.Many2one('res.bank', string='Advising / Lien Bank',
                                       help="The factory's bank: export documents go through it and "
                                            "back-to-back LCs are opened against this LC there.")
    user_id = fields.Many2one('res.users', string='Commercial Officer', default=lambda self: self.env.user, tracking=True)

    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self._default_currency())
    lc_value = fields.Monetary('LC Value', required=True, tracking=True)
    tolerance_pct = fields.Float('Tolerance ±%', default=5.0, digits=(16, 2))
    max_value = fields.Monetary('Value with Tolerance', compute='_compute_max_value', store=True)
    payment_term = fields.Selection(PAYMENT_TERMS, default='sight', required=True)
    tenor_days = fields.Integer('Tenor (days)', help='Usance days, e.g. 90 or 120 days')
    tenor_from = fields.Selection(TENOR_FROM, default='bl', string='Tenor Counted From')
    incoterm_id = fields.Many2one('account.incoterms', string='Incoterm')
    port_of_loading_id = fields.Many2one('cm.port', string='Port of Loading')
    port_of_discharge = fields.Char('Port of Discharge')
    destination_country_id = fields.Many2one('res.country', string='Destination Country')
    partial_shipment = fields.Boolean('Partial Shipment Allowed', default=True)
    transhipment = fields.Boolean('Transhipment Allowed', default=True)
    last_shipment_date = fields.Date('Last Shipment Date', tracking=True)
    expiry_date = fields.Date('Expiry Date', tracking=True)
    presentation_days = fields.Integer('Presentation Period (days)', default=21,
                                       help='Days after shipment to present the documents to the bank')
    btb_limit_pct = fields.Float('Back-to-Back Limit %', digits=(16, 2),
                                 default=lambda self: self.env.company.cm_btb_limit_pct)
    note = fields.Html('Special Conditions')

    sale_order_ids = fields.One2many('sale.order', 'cm_export_lc_id', string='Buyer Orders')
    amendment_ids = fields.One2many('cm.export.lc.amendment', 'lc_id', string='Amendments')
    btb_lc_ids = fields.One2many('cm.btb.lc', 'export_lc_id', string='Back-to-Back LCs')
    pi_ids = fields.One2many('cm.pi', 'export_lc_id', string='Proforma Invoices')
    ud_ids = fields.One2many('cm.ud', 'export_lc_id', string='UD / UP')
    invoice_ids = fields.One2many('cm.export.invoice', 'export_lc_id', string='Export Invoices')

    order_value = fields.Monetary('Order Value', compute='_compute_position', store=True)
    btb_limit = fields.Monetary('BTB Limit', compute='_compute_position', store=True)
    btb_value = fields.Monetary('BTB Opened', compute='_compute_position', store=True)
    btb_available = fields.Monetary('BTB Available', compute='_compute_position', store=True)
    btb_used_pct = fields.Float('BTB Used %', compute='_compute_position', store=True, digits=(16, 1))
    shipped_value = fields.Monetary('Shipped', compute='_compute_position', store=True)
    realized_value = fields.Monetary('Realized', compute='_compute_position', store=True)
    balance_value = fields.Monetary('Balance to Ship', compute='_compute_position', store=True)
    shipped_pct = fields.Float('Shipped %', compute='_compute_position', store=True, digits=(16, 1))
    amendment_count = fields.Integer(compute='_compute_counts')
    btb_count = fields.Integer(compute='_compute_counts')
    invoice_count = fields.Integer(compute='_compute_counts')
    order_count = fields.Integer(compute='_compute_counts')
    ud_count = fields.Integer(compute='_compute_counts')
    days_left = fields.Integer('Days to Expiry', compute='_compute_days_left')

    _lc_no_uniq = models.Constraint('unique(lc_no, partner_id, company_id)',
                                    'This LC / contract number already exists for this buyer.')

    @api.model
    def _default_currency(self):
        return self.env.ref('base.USD', raise_if_not_found=False) or self.env.company.currency_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('cm.export.lc') or 'New'
        return super().create(vals_list)

    @api.depends('lc_no', 'partner_id')
    def _compute_display_name(self):
        for lc in self:
            lc.display_name = ' · '.join(filter(None, [lc.lc_no or lc.name, lc.partner_id.name]))

    @api.depends('lc_value', 'tolerance_pct')
    def _compute_max_value(self):
        for lc in self:
            lc.max_value = lc.lc_value * (1 + (lc.tolerance_pct or 0.0) / 100)

    @api.depends('lc_value', 'btb_limit_pct', 'currency_id', 'lc_date',
                 'sale_order_ids.amount_total', 'sale_order_ids.state',
                 'btb_lc_ids.amount', 'btb_lc_ids.state', 'btb_lc_ids.currency_id',
                 'invoice_ids.amount_total', 'invoice_ids.state', 'invoice_ids.realized_amount')
    def _compute_position(self):
        for lc in self:
            date, company, cur = lc.lc_date, lc.company_id, lc.currency_id
            orders = lc.sale_order_ids.filtered(lambda o: o.state == 'sale')
            lc.order_value = sum(convert(o.amount_total, o.currency_id, cur, company, date) for o in orders)
            lc.btb_limit = lc.lc_value * (lc.btb_limit_pct or 0.0) / 100
            lc.btb_value = sum(convert(b.amount, b.currency_id, cur, company, date)
                               for b in lc.btb_lc_ids if b.state not in ('draft', 'cancel'))
            lc.btb_available = lc.btb_limit - lc.btb_value
            lc.btb_used_pct = lc.lc_value and lc.btb_value * 100 / lc.lc_value
            invoices = lc.invoice_ids.filtered(lambda i: i.state not in ('draft', 'cancel'))
            lc.shipped_value = sum(convert(i.amount_total, i.currency_id, cur, company, date) for i in invoices)
            lc.realized_value = sum(convert(i.realized_amount, i.currency_id, cur, company, date)
                                    for i in invoices if i.state == 'realized')
            lc.balance_value = lc.lc_value - lc.shipped_value
            lc.shipped_pct = lc.lc_value and lc.shipped_value * 100 / lc.lc_value

    def _compute_counts(self):
        for lc in self:
            lc.amendment_count = len(lc.amendment_ids)
            lc.btb_count = len(lc.btb_lc_ids)
            lc.invoice_count = len(lc.invoice_ids)
            lc.order_count = len(lc.sale_order_ids)
            lc.ud_count = len(lc.ud_ids)

    @api.depends('expiry_date')
    def _compute_days_left(self):
        today = fields.Date.context_today(self)
        for lc in self:
            lc.days_left = (lc.expiry_date - today).days if lc.expiry_date else 0

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        if self.partner_id and self.partner_id.country_id and not self.destination_country_id:
            self.destination_country_id = self.partner_id.country_id

    @api.onchange('lc_date')
    def _onchange_lc_date(self):
        if self.lc_date and not self.expiry_date:
            self.last_shipment_date = self.lc_date + relativedelta(months=4)
            self.expiry_date = self.last_shipment_date + relativedelta(days=21)

    # ------------------------------------------------------------------ workflow
    def action_open(self):
        for lc in self:
            if not lc.lc_value:
                raise UserError(_('Enter the LC value of %s first.', lc.display_name))
        self.state = 'open'

    def action_close(self):
        self.state = 'closed'

    def action_cancel(self):
        if self.btb_lc_ids.filtered(lambda b: b.state not in ('draft', 'cancel')):
            raise UserError(_('Back-to-back LCs are open against this LC: cancel them first.'))
        self.state = 'cancel'

    def action_draft(self):
        self.state = 'draft'

    # ------------------------------------------------------------------ smart buttons
    def _open_list(self, model, name, records, ctx=None):
        action = {
            'type': 'ir.actions.act_window', 'name': name, 'res_model': model,
            'domain': [('id', 'in', records.ids)], 'view_mode': 'list,form',
            'context': dict({'default_export_lc_id': self.id}, **(ctx or {})),
        }
        if len(records) == 1:
            action.update(view_mode='form', res_id=records.id)
        return action

    def action_view_orders(self):
        return self._open_list('sale.order', _('Buyer Orders'), self.sale_order_ids,
                               {'default_cm_export_lc_id': self.id, 'default_partner_id': self.partner_id.id})

    def action_view_btb(self):
        return self._open_list('cm.btb.lc', _('Back-to-Back LCs'), self.btb_lc_ids)

    def action_view_invoices(self):
        return self._open_list('cm.export.invoice', _('Export Invoices'), self.invoice_ids,
                               {'default_partner_id': self.partner_id.id})

    def action_view_ud(self):
        return self._open_list('cm.ud', _('UD / UP'), self.ud_ids)

    def action_new_amendment(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('LC Amendment'), 'res_model': 'cm.export.lc.amendment',
            'view_mode': 'form', 'target': 'new',
            'context': {'default_lc_id': self.id},
        }


class CmExportLcAmendment(models.Model):
    _name = 'cm.export.lc.amendment'
    _description = 'Export LC Amendment'
    _order = 'lc_id, number'

    lc_id = fields.Many2one('cm.export.lc', string='LC', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='lc_id.company_id', store=True)
    currency_id = fields.Many2one(related='lc_id.currency_id')
    number = fields.Integer('Amendment No.', readonly=True, copy=False)
    date = fields.Date(required=True, default=fields.Date.context_today)
    value_change = fields.Monetary('Value Change (±)', help='Positive to increase the LC value, negative to reduce it')
    new_last_shipment_date = fields.Date('New Last Shipment Date')
    new_expiry_date = fields.Date('New Expiry Date')
    note = fields.Text('What Changed')
    state = fields.Selection([('draft', 'Draft'), ('applied', 'Applied')], default='draft', required=True, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            rec.number = len(rec.lc_id.amendment_ids)
        return records

    def action_apply(self):
        for rec in self.filtered(lambda r: r.state == 'draft'):
            lc = rec.lc_id
            vals = {'lc_value': lc.lc_value + rec.value_change}
            if rec.new_last_shipment_date:
                vals['last_shipment_date'] = rec.new_last_shipment_date
            if rec.new_expiry_date:
                vals['expiry_date'] = rec.new_expiry_date
            lc.write(vals)
            rec.state = 'applied'
            lc.message_post(body=_('Amendment %(no)s applied: %(note)s', no=rec.number, note=rec.note or ''))
        return {'type': 'ir.actions.act_window_close'}
