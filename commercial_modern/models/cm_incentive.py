from odoo import _, api, fields, models
from odoo.exceptions import UserError

STATES = [
    ('draft', 'Draft'),
    ('submitted', 'Submitted to Bank'),
    ('audit', 'Under Audit'),
    ('received', 'Received'),
    ('rejected', 'Rejected'),
]


class CmIncentiveClaim(models.Model):
    """Cash incentive on export earnings: realized FOB value of the invoices × the rate."""
    _name = 'cm.incentive.claim'
    _description = 'Cash Incentive Claim'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'claim_date desc, id desc'

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New', index=True)
    claim_date = fields.Date('Claim Date', required=True, default=fields.Date.context_today)
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    bank_id = fields.Many2one('res.bank', string='Bank')
    scheme = fields.Char('Scheme', default='Export of garments (general)',
                         help='e.g. general RMG, new market / new product, SME, green factory')
    invoice_ids = fields.One2many('cm.export.invoice', 'incentive_claim_id', string='Export Invoices',
                                  domain="[('state', '=', 'realized'), ('company_id', '=', company_id)]")
    currency_id = fields.Many2one('res.currency', required=True,
                                  default=lambda self: self.env.ref('base.USD', raise_if_not_found=False)
                                  or self.env.company.currency_id)
    company_currency_id = fields.Many2one(related='company_id.currency_id', string='Company Currency')
    realized_value = fields.Monetary('Realized Value', compute='_compute_amounts', store=True)
    deduction_value = fields.Monetary('Freight & Other Deductions',
                                      help='Freight, insurance and commission paid abroad: not part of the net FOB')
    eligible_value = fields.Monetary('Eligible (Net FOB)', compute='_compute_amounts', store=True)
    rate_pct = fields.Float('Incentive Rate %', digits=(16, 2),
                            default=lambda self: self.env.company.cm_incentive_rate)
    claim_amount = fields.Monetary('Claim', compute='_compute_amounts', store=True)
    exchange_rate = fields.Float('Exchange Rate (BDT)', digits=(16, 4))
    claim_bdt = fields.Monetary('Claim in BDT', compute='_compute_amounts', store=True,
                                currency_field='company_currency_id')
    audit_firm = fields.Char('Audit Firm')
    received_date = fields.Date('Received On', tracking=True, copy=False)
    received_amount = fields.Monetary('Received (BDT)', currency_field='company_currency_id', tracking=True, copy=False)
    invoice_count = fields.Integer(compute='_compute_amounts', store=True)
    note = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('cm.incentive.claim') or 'New'
        return super().create(vals_list)

    @api.depends('invoice_ids.realized_amount', 'invoice_ids.currency_id', 'deduction_value', 'rate_pct',
                 'exchange_rate', 'currency_id')
    def _compute_amounts(self):
        for claim in self:
            claim.realized_value = sum(
                inv.currency_id._convert(inv.realized_amount, claim.currency_id, claim.company_id,
                                         inv.realized_date or claim.claim_date)
                if inv.currency_id != claim.currency_id else inv.realized_amount
                for inv in claim.invoice_ids)
            claim.eligible_value = max(claim.realized_value - (claim.deduction_value or 0.0), 0.0)
            claim.claim_amount = claim.eligible_value * (claim.rate_pct or 0.0) / 100
            claim.claim_bdt = claim.claim_amount * (claim.exchange_rate or 0.0)
            claim.invoice_count = len(claim.invoice_ids)

    def action_add_realized(self):
        """Bring in every realized export invoice that is not in a claim yet."""
        for claim in self:
            invoices = self.env['cm.export.invoice'].search([
                ('state', '=', 'realized'), ('incentive_claim_id', '=', False),
                ('company_id', '=', claim.company_id.id)])
            invoices.incentive_claim_id = claim
        return True

    def action_submit(self):
        for claim in self:
            if not claim.invoice_ids:
                raise UserError(_('Add the realized export invoices to claim %s.', claim.name))
        self.state = 'submitted'

    def action_audit(self):
        self.state = 'audit'

    def action_receive(self):
        for claim in self:
            if not claim.received_amount:
                raise UserError(_('Enter the amount received for claim %s.', claim.name))
            claim.received_date = claim.received_date or fields.Date.context_today(claim)
        self.state = 'received'

    def action_reject(self):
        self.state = 'rejected'

    def action_draft(self):
        self.state = 'draft'
