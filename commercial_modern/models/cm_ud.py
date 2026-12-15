from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .cm_export_lc import convert
from .constants import ASSOCIATIONS

STATES = [
    ('draft', 'Draft'),
    ('applied', 'Applied'),
    ('approved', 'Approved'),
    ('rejected', 'Rejected'),
    ('cancel', 'Cancelled'),
]


class CmUd(models.Model):
    _name = 'cm.ud'
    _description = 'Utilization Declaration / Permission'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'application_date desc, id desc'

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New', index=True)
    doc_type = fields.Selection([('ud', 'UD (Utilization Declaration)'), ('up', 'UP (Utilization Permission)')],
                                string='Document', default='ud', required=True)
    association = fields.Selection(ASSOCIATIONS, default='bgmea', required=True)
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    export_lc_id = fields.Many2one('cm.export.lc', string='Export LC', required=True, tracking=True, index=True)
    company_id = fields.Many2one(related='export_lc_id.company_id', store=True, index=True)
    buyer_id = fields.Many2one(related='export_lc_id.partner_id', store=True, string='Buyer')
    currency_id = fields.Many2one(related='export_lc_id.currency_id')
    lc_value = fields.Monetary(related='export_lc_id.lc_value')
    application_no = fields.Char('Application No.', tracking=True)
    application_date = fields.Date('Applied On', tracking=True)
    ud_no = fields.Char('UD / UP No.', tracking=True, copy=False)
    approval_date = fields.Date('Approved On', tracking=True, copy=False)
    amendment_no = fields.Integer('Amendment', default=0, readonly=True, copy=False)
    parent_id = fields.Many2one('cm.ud', string='Amendment Of', readonly=True, copy=False)
    btb_lc_ids = fields.Many2many('cm.btb.lc', 'cm_ud_btb_rel', 'ud_id', 'btb_id', string='Back-to-Back LCs',
                                  domain="[('export_lc_id', '=', export_lc_id), ('state', '!=', 'cancel')]")
    import_value = fields.Monetary('Import Value (BTB)', compute='_compute_import_value', store=True)
    value_added_pct = fields.Float('Value Addition %', compute='_compute_import_value', store=True, digits=(16, 1))
    fabric_qty = fields.Float('Fabric Qty', digits=(16, 2))
    fabric_uom = fields.Selection([('kg', 'Kg'), ('yds', 'Yards'), ('m', 'Metres')], default='kg')
    garment_qty = fields.Integer('Garment Qty (pcs)')
    note = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('cm.ud') or 'New'
        return super().create(vals_list)

    @api.depends('name', 'ud_no', 'amendment_no')
    def _compute_display_name(self):
        for ud in self:
            label = ud.ud_no or ud.name
            ud.display_name = f'{label} (Amd {ud.amendment_no})' if ud.amendment_no else label

    @api.depends('btb_lc_ids.amount', 'btb_lc_ids.currency_id', 'export_lc_id.lc_value')
    def _compute_import_value(self):
        for ud in self:
            lc = ud.export_lc_id
            ud.import_value = sum(convert(b.amount, b.currency_id, lc.currency_id, lc.company_id, lc.lc_date)
                                  for b in ud.btb_lc_ids)
            ud.value_added_pct = lc.lc_value and (lc.lc_value - ud.import_value) * 100 / lc.lc_value

    def action_apply(self):
        for ud in self:
            ud.application_date = ud.application_date or fields.Date.context_today(ud)
        self.state = 'applied'

    def action_approve(self):
        for ud in self:
            if not ud.ud_no:
                raise UserError(_('Enter the UD / UP number from the association.'))
            ud.approval_date = ud.approval_date or fields.Date.context_today(ud)
        self.state = 'approved'

    def action_reject(self):
        self.state = 'rejected'

    def action_cancel(self):
        self.state = 'cancel'

    def action_draft(self):
        self.state = 'draft'

    def action_amend(self):
        """A new UD amendment: a copy of this one with the next amendment number."""
        self.ensure_one()
        new = self.copy({
            'parent_id': self.id,
            'amendment_no': self.amendment_no + 1,
            'ud_no': self.ud_no,
            'btb_lc_ids': [(6, 0, self.btb_lc_ids.ids)],
        })
        return {'type': 'ir.actions.act_window', 'res_model': 'cm.ud', 'res_id': new.id, 'view_mode': 'form'}
