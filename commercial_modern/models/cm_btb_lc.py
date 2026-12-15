from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, format_amount

from .cm_export_lc import convert
from .constants import BTB_KINDS, PAYMENT_TERMS

STATES = [
    ('draft', 'Draft'),
    ('open', 'Opened'),
    ('accepted', 'Accepted'),
    ('paid', 'Paid'),
    ('cancel', 'Cancelled'),
]


class CmBtbLc(models.Model):
    _name = 'cm.btb.lc'
    _description = 'Back-to-Back LC'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'lc_date desc, id desc'
    _rec_names_search = ['name', 'lc_no', 'partner_id']

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New', index=True)
    lc_no = fields.Char('BTB LC No.', tracking=True, index=True, copy=False,
                        help='The number the bank gives when the LC is opened')
    lc_date = fields.Date('Opening Date', default=fields.Date.context_today, tracking=True)
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    export_lc_id = fields.Many2one('cm.export.lc', string='Export LC', required=True, tracking=True, index=True,
                                   domain="[('state', '=', 'open')]")
    company_id = fields.Many2one(related='export_lc_id.company_id', store=True, index=True)
    buyer_id = fields.Many2one(related='export_lc_id.partner_id', store=True, string='Buyer')
    partner_id = fields.Many2one('res.partner', string='Supplier (Beneficiary)', required=True, tracking=True, index=True)
    opening_bank_id = fields.Many2one('res.bank', string='Opening Bank',
                                      compute='_compute_opening_bank', store=True, readonly=False)
    lc_kind = fields.Selection(BTB_KINDS, string='LC Type', default='local', required=True)
    pi_ids = fields.One2many('cm.pi', 'btb_lc_id', string='Proforma Invoices')
    currency_id = fields.Many2one('res.currency', required=True,
                                  default=lambda self: self.env.ref('base.USD', raise_if_not_found=False)
                                  or self.env.company.currency_id)
    amount = fields.Monetary('LC Value', compute='_compute_amount', store=True, readonly=False, tracking=True)
    payment_term = fields.Selection(PAYMENT_TERMS, default='usance', required=True)
    tenor_days = fields.Integer('Tenor (days)', default=120)
    last_shipment_date = fields.Date('Last Shipment Date')
    expiry_date = fields.Date('Expiry Date')
    acceptance_date = fields.Date('Acceptance Date', tracking=True, copy=False,
                                  help='The date the bank accepted the supplier documents')
    maturity_date = fields.Date('Maturity Date', compute='_compute_maturity_date', store=True, readonly=False,
                                tracking=True, copy=False)
    paid_date = fields.Date('Payment Date', tracking=True, copy=False)
    paid_amount = fields.Monetary('Paid Amount', copy=False)
    margin_pct = fields.Float('Margin %', digits=(16, 2), help='Cash margin the bank kept at opening')
    ud_ids = fields.Many2many('cm.ud', 'cm_ud_btb_rel', 'btb_id', 'ud_id', string='UD / UP', copy=False)
    note = fields.Text()

    export_lc_btb_available = fields.Monetary(related='export_lc_id.btb_available', string='Export LC BTB Available',
                                              currency_field='export_lc_currency_id')
    export_lc_currency_id = fields.Many2one(related='export_lc_id.currency_id', string='Export LC Currency')
    days_to_maturity = fields.Integer(compute='_compute_days_to_maturity')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('cm.btb.lc') or 'New'
        return super().create(vals_list)

    @api.depends('lc_no', 'name', 'partner_id')
    def _compute_display_name(self):
        for btb in self:
            btb.display_name = ' · '.join(filter(None, [btb.lc_no or btb.name, btb.partner_id.name]))

    @api.depends('export_lc_id')
    def _compute_opening_bank(self):
        for btb in self:
            btb.opening_bank_id = btb.opening_bank_id or btb.export_lc_id.advising_bank_id

    @api.depends('pi_ids.amount', 'pi_ids.currency_id', 'currency_id')
    def _compute_amount(self):
        for btb in self:
            if btb.pi_ids:
                btb.amount = sum(convert(p.amount, p.currency_id, btb.currency_id, btb.company_id or self.env.company,
                                         btb.lc_date) for p in btb.pi_ids)
            else:
                btb.amount = btb.amount or 0.0

    @api.depends('acceptance_date', 'tenor_days', 'payment_term')
    def _compute_maturity_date(self):
        for btb in self:
            if btb.acceptance_date:
                days = btb.tenor_days if btb.payment_term == 'usance' else 0
                btb.maturity_date = btb.acceptance_date + timedelta(days=days)
            else:
                btb.maturity_date = btb.maturity_date

    def _compute_days_to_maturity(self):
        today = fields.Date.context_today(self)
        for btb in self:
            btb.days_to_maturity = (btb.maturity_date - today).days if btb.maturity_date else 0

    # ------------------------------------------------------------------ workflow
    def _check_limit(self):
        """The export LC's back-to-back limit (e.g. 75% of its value) may not be passed."""
        for btb in self:
            lc = btb.export_lc_id
            others = lc.btb_lc_ids.filtered(lambda b: b != btb and b.state not in ('draft', 'cancel'))
            used = sum(convert(b.amount, b.currency_id, lc.currency_id, lc.company_id, lc.lc_date) for b in others)
            this = convert(btb.amount, btb.currency_id, lc.currency_id, lc.company_id, lc.lc_date)
            if float_compare(used + this, lc.btb_limit, precision_rounding=lc.currency_id.rounding) > 0:
                raise UserError(_(
                    'Back-to-back limit of %(lc)s is passed.\n\nLimit (%(pct)s%%): %(limit)s\nAlready opened: '
                    '%(used)s\nThis LC: %(this)s\n\nAmend the export LC or reduce the PI value.',
                    lc=lc.display_name, pct=lc.btb_limit_pct,
                    limit=format_amount(self.env, lc.btb_limit, lc.currency_id),
                    used=format_amount(self.env, used, lc.currency_id),
                    this=format_amount(self.env, this, lc.currency_id)))

    def action_open(self):
        for btb in self:
            if not btb.lc_no:
                raise UserError(_('Enter the BTB LC number the bank gave.'))
            if not btb.amount:
                raise UserError(_('The LC value is zero: add the PIs.'))
            if btb.export_lc_id.state != 'open':
                raise UserError(_('Export LC %s is not running.', btb.export_lc_id.display_name))
        self._check_limit()
        self.write({'state': 'open'})
        self.pi_ids.write({'state': 'lc_opened'})

    def action_accept(self):
        for btb in self:
            btb.acceptance_date = btb.acceptance_date or fields.Date.context_today(btb)
        self.state = 'accepted'

    def action_pay(self):
        for btb in self:
            btb.paid_date = btb.paid_date or fields.Date.context_today(btb)
            btb.paid_amount = btb.paid_amount or btb.amount
        self.state = 'paid'

    def action_cancel(self):
        self.pi_ids.write({'btb_lc_id': False, 'state': 'confirmed'})
        self.state = 'cancel'

    def action_draft(self):
        self.state = 'draft'
