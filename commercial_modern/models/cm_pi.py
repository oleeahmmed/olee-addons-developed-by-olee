from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .cm_export_lc import convert
from .constants import PAYMENT_TERMS, PI_CATEGORIES

STATES = [
    ('draft', 'Received'),
    ('confirmed', 'Checked'),
    ('lc_opened', 'LC Opened'),
    ('cancel', 'Cancelled'),
]


class CmPi(models.Model):
    _name = 'cm.pi'
    _description = 'Proforma Invoice (Supplier)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'pi_date desc, id desc'

    name = fields.Char('PI No.', required=True, tracking=True, index=True, copy=False)
    pi_date = fields.Date('PI Date', required=True, default=fields.Date.context_today)
    validity_date = fields.Date('Valid Until')
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    partner_id = fields.Many2one('res.partner', string='Supplier', required=True, tracking=True, index=True)
    category = fields.Selection(PI_CATEGORIES, default='fabric', required=True)
    export_lc_id = fields.Many2one('cm.export.lc', string='Export LC', tracking=True, index=True,
                                   domain="[('state', '=', 'open'), ('company_id', '=', company_id)]")
    btb_lc_id = fields.Many2one('cm.btb.lc', string='Back-to-Back LC', copy=False, index=True, readonly=True)
    purchase_order_ids = fields.Many2many(
        'purchase.order', 'cm_pi_purchase_order_rel', 'pi_id', 'order_id', string='Purchase Orders',
        domain="[('partner_id', '=', partner_id), ('state', 'in', ('purchase', 'done'))]")
    currency_id = fields.Many2one('res.currency', required=True,
                                  default=lambda self: self.env.ref('base.USD', raise_if_not_found=False)
                                  or self.env.company.currency_id)
    amount = fields.Monetary('PI Value', required=True, tracking=True)
    po_amount = fields.Monetary('Purchase Order Value', compute='_compute_po_amount',
                                help='Value of the linked purchase orders in the PI currency')
    amount_diff = fields.Monetary('Difference', compute='_compute_po_amount')
    payment_term = fields.Selection(PAYMENT_TERMS, default='usance')
    tenor_days = fields.Integer('Tenor (days)', default=120)
    hs_code = fields.Char('HS Code')
    item_description = fields.Text('Goods Description')
    note = fields.Text()

    _pi_uniq = models.Constraint('unique(name, partner_id, company_id)',
                                 'This PI number already exists for this supplier.')

    @api.depends('name', 'partner_id')
    def _compute_display_name(self):
        for pi in self:
            pi.display_name = ' · '.join(filter(None, [pi.name, pi.partner_id.name]))

    @api.depends('purchase_order_ids.amount_total', 'currency_id', 'amount')
    def _compute_po_amount(self):
        for pi in self:
            pi.po_amount = sum(convert(o.amount_total, o.currency_id, pi.currency_id, pi.company_id, pi.pi_date)
                               for o in pi.purchase_order_ids)
            pi.amount_diff = pi.amount - pi.po_amount if pi.purchase_order_ids else 0.0

    @api.onchange('purchase_order_ids')
    def _onchange_purchase_order_ids(self):
        orders = self.purchase_order_ids
        if orders:
            if len(orders.currency_id) == 1:
                self.currency_id = orders.currency_id
            self.amount = sum(convert(o.amount_total, o.currency_id, self.currency_id, self.company_id, self.pi_date)
                              for o in orders)

    def action_confirm(self):
        for pi in self:
            if not pi.amount:
                raise UserError(_('Enter the value of PI %s.', pi.name))
        self.filtered(lambda p: p.state == 'draft').state = 'confirmed'

    def action_cancel(self):
        if self.filtered('btb_lc_id'):
            raise UserError(_('A back-to-back LC is opened on this PI: cancel the LC first.'))
        self.state = 'cancel'

    def action_draft(self):
        self.filtered(lambda p: not p.btb_lc_id).state = 'draft'

    def action_open_btb(self):
        """New back-to-back LC on the selected PIs (one supplier, one export LC)."""
        pis = self.filtered(lambda p: p.state != 'cancel')
        if not pis:
            raise UserError(_('Select at least one PI.'))
        if pis.filtered('btb_lc_id'):
            raise UserError(_('Some of these PIs already have a back-to-back LC.'))
        if len(pis.partner_id) != 1 or len(pis.currency_id) != 1:
            raise UserError(_('One back-to-back LC is for one supplier in one currency.'))
        if len(pis.export_lc_id) != 1:
            raise UserError(_('Set the same export LC on these PIs first.'))
        btb = self.env['cm.btb.lc'].create({
            'export_lc_id': pis.export_lc_id.id,
            'partner_id': pis.partner_id.id,
            'currency_id': pis.currency_id.id,
            'tenor_days': max(pis.mapped('tenor_days') or [0]),
            'payment_term': pis[:1].payment_term if pis[:1].payment_term != 'tt' else 'usance',
        })
        pis.write({'btb_lc_id': btb.id})
        return {'type': 'ir.actions.act_window', 'res_model': 'cm.btb.lc', 'res_id': btb.id, 'view_mode': 'form'}
