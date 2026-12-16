from odoo import api, fields, models


class SmCustomerGroup(models.Model):
    _name = 'sm.customer.group'
    _description = 'Customer Group'
    _order = 'sequence, name, id'
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    code = fields.Char(copy=False, index=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    color = fields.Integer(default=0)
    company_id = fields.Many2one('res.company', default=False, index=True)
    currency_id = fields.Many2one('res.currency', compute='_compute_currency_id')
    pricelist_id = fields.Many2one(
        'product.pricelist',
        string='Default Pricelist',
        check_company=True,
        help='Filled automatically when assigning a customer to this group if none is set.',
    )
    payment_term_id = fields.Many2one(
        'account.payment.term',
        string='Default Payment Terms',
        check_company=True,
        help='Filled automatically when assigning a customer to this group if none is set.',
    )
    default_credit_limit = fields.Monetary(
        string='Default Credit Limit',
        currency_field='currency_id',
        help='Used in Customer Credit Overview and approval checks when a customer has no individual credit limit.',
    )
    description = fields.Text(string='Notes')
    partner_ids = fields.One2many('res.partner', 'sm_customer_group_id', string='Customers')
    partner_count = fields.Integer(string='Customers', compute='_compute_partner_count')

    _name_company_uniq = models.Constraint(
        'unique(name, company_id)',
        'A customer group with this name already exists for this company.',
    )
    _check_credit_limit = models.Constraint(
        'CHECK(default_credit_limit >= 0)',
        'Default credit limit cannot be negative.',
    )

    @api.depends('company_id')
    @api.depends_context('company')
    def _compute_currency_id(self):
        for group in self:
            group.currency_id = group.company_id.currency_id or self.env.company.currency_id

    def _compute_partner_count(self):
        counts = dict(self.env['res.partner']._read_group(
            [('sm_customer_group_id', 'in', self.ids)],
            ['sm_customer_group_id'],
            ['__count'],
        ))
        for group in self:
            group.partner_count = counts.get(group, 0)

    def action_view_partners(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'res.partner',
            'view_mode': 'list,kanban,form',
            'domain': [('sm_customer_group_id', '=', self.id)],
            'context': {
                'default_sm_customer_group_id': self.id,
                'default_customer_rank': 1,
                'default_is_company': True,
            },
        }
