from odoo import api, fields, models


class SmCustomerComplaint(models.Model):
    _name = 'sm.customer.complaint'
    _description = 'Customer Complaint'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, date_reported desc, id desc'
    _check_company_auto = True

    name = fields.Char(
        string='Reference',
        required=True,
        copy=False,
        readonly=True,
        default='New',
        index=True,
    )
    subject = fields.Char(required=True, tracking=True)
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Customer',
        required=True,
        index=True,
        tracking=True,
        check_company=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Assigned To',
        default=lambda self: self.env.user,
        index=True,
        tracking=True,
        domain="[('share', '=', False)]",
    )
    team_id = fields.Many2one(
        'crm.team',
        string='Sales Team',
        compute='_compute_team_id',
        store=True,
        readonly=False,
        check_company=True,
    )
    category = fields.Selection(
        [
            ('quality', 'Product Quality'),
            ('delivery', 'Delivery / Delay'),
            ('quantity', 'Short / Wrong Quantity'),
            ('damage', 'Damaged Goods'),
            ('billing', 'Billing / Pricing'),
            ('service', 'Customer Service'),
            ('other', 'Other'),
        ],
        default='other',
        required=True,
        tracking=True,
    )
    priority = fields.Selection(
        [
            ('0', 'Low'),
            ('1', 'Normal'),
            ('2', 'High'),
            ('3', 'Urgent'),
        ],
        default='1',
        index=True,
        tracking=True,
    )
    date_reported = fields.Date(
        string='Reported On',
        required=True,
        default=fields.Date.context_today,
        index=True,
    )
    date_deadline = fields.Date(string='Due Date', tracking=True)
    date_resolved = fields.Datetime(string='Resolved On', readonly=True, copy=False)
    state = fields.Selection(
        [
            ('new', 'New'),
            ('investigating', 'Investigating'),
            ('resolved', 'Resolved'),
            ('closed', 'Closed'),
            ('cancel', 'Cancelled'),
        ],
        default='new',
        required=True,
        copy=False,
        index=True,
        tracking=True,
    )
    sale_order_id = fields.Many2one(
        'sale.order',
        string='Sales Order',
        check_company=True,
    )
    picking_id = fields.Many2one(
        'stock.picking',
        string='Delivery Order',
        domain="[('picking_type_code', '=', 'outgoing')]",
        check_company=True,
    )
    invoice_id = fields.Many2one(
        'account.move',
        string='Invoice',
        domain="[('move_type', 'in', ('out_invoice', 'out_refund'))]",
        check_company=True,
    )
    product_id = fields.Many2one(
        'product.product',
        string='Product',
        check_company=True,
    )
    description = fields.Text(string='Complaint Details')
    root_cause = fields.Text(string='Root Cause')
    resolution = fields.Text(string='Resolution / Action Taken')

    @api.depends('user_id', 'partner_id')
    def _compute_team_id(self):
        for rec in self:
            partner_team = rec.partner_id.team_id if 'team_id' in rec.partner_id._fields else False
            if partner_team:
                rec.team_id = partner_team
            elif rec.user_id and 'sale_team_id' in rec.user_id._fields and rec.user_id.sale_team_id:
                rec.team_id = rec.user_id.sale_team_id
            elif rec.user_id:
                rec.team_id = self.env['crm.team']._get_default_team_id(user_id=rec.user_id.id)
            else:
                rec.team_id = False

    @api.onchange('sale_order_id')
    def _onchange_sale_order_id(self):
        if self.sale_order_id and not self.partner_id:
            self.partner_id = self.sale_order_id.partner_id

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence'].sudo()
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                company_id = vals.get('company_id') or self.env.company.id
                vals['name'] = seq.with_company(company_id).next_by_code('sm.customer.complaint') or 'New'
        return super().create(vals_list)

    def action_investigate(self):
        self.filtered(lambda r: r.state == 'new').write({'state': 'investigating'})
        return True

    def action_resolve(self):
        now = fields.Datetime.now()
        for rec in self.filtered(lambda r: r.state in ('new', 'investigating')):
            rec.write({'state': 'resolved', 'date_resolved': rec.date_resolved or now})
        return True

    def action_close(self):
        now = fields.Datetime.now()
        for rec in self.filtered(lambda r: r.state == 'resolved'):
            rec.write({'state': 'closed', 'date_resolved': rec.date_resolved or now})
        return True

    def action_reopen(self):
        self.filtered(lambda r: r.state in ('resolved', 'closed', 'cancel')).write({
            'state': 'investigating',
            'date_resolved': False,
        })
        return True

    def action_cancel(self):
        self.filtered(lambda r: r.state not in ('closed', 'cancel')).write({'state': 'cancel'})
        return True
