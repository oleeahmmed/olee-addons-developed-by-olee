from odoo import api, fields, models


class SmCustomerVisit(models.Model):
    _name = 'sm.customer.visit'
    _description = 'Customer Visit'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'visit_date desc, id desc'
    _check_company_auto = True

    name = fields.Char(
        string='Reference',
        required=True,
        copy=False,
        readonly=True,
        default='New',
        index=True,
    )
    summary = fields.Char(string='Agenda', tracking=True)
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
    contact_id = fields.Many2one(
        'res.partner',
        string='Contact Person',
        domain="[('parent_id', '=', partner_id)]",
    )
    user_id = fields.Many2one(
        'res.users',
        string='Salesperson',
        required=True,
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
    visit_date = fields.Datetime(
        string='Visit Date',
        required=True,
        default=fields.Datetime.now,
        index=True,
        tracking=True,
    )
    duration_hours = fields.Float(string='Duration (Hours)', default=1.0)
    visit_type = fields.Selection(
        [
            ('in_person', 'In-Person'),
            ('online', 'Online Meeting'),
            ('phone', 'Phone Call'),
        ],
        default='in_person',
        required=True,
        tracking=True,
    )
    purpose = fields.Selection(
        [
            ('intro', 'Introduction'),
            ('sales_pitch', 'Sales Pitch'),
            ('follow_up', 'Follow-up'),
            ('collection', 'Payment Collection'),
            ('support', 'Support / Complaint'),
            ('other', 'Other'),
        ],
        default='follow_up',
        required=True,
        tracking=True,
    )
    location = fields.Char()
    outcome = fields.Selection(
        [
            ('positive', 'Positive'),
            ('neutral', 'Neutral'),
            ('order_expected', 'Order Expected'),
            ('not_interested', 'Not Interested'),
            ('reschedule', 'Reschedule'),
        ],
        tracking=True,
    )
    state = fields.Selection(
        [
            ('planned', 'Planned'),
            ('done', 'Completed'),
            ('cancel', 'Cancelled'),
        ],
        default='planned',
        required=True,
        copy=False,
        index=True,
        tracking=True,
    )
    completed_date = fields.Datetime(readonly=True, copy=False)
    sale_order_id = fields.Many2one(
        'sale.order',
        string='Linked Order',
        check_company=True,
    )
    next_visit_date = fields.Datetime(string='Next Visit Date')
    notes = fields.Text(string='Meeting Notes & Outcome')

    _check_duration = models.Constraint(
        'CHECK(duration_hours >= 0)',
        'Visit duration cannot be negative.',
    )

    @api.depends('user_id', 'partner_id')
    def _compute_team_id(self):
        for visit in self:
            partner_team = visit.partner_id.team_id if 'team_id' in visit.partner_id._fields else False
            if partner_team:
                visit.team_id = partner_team
            elif visit.user_id and 'sale_team_id' in visit.user_id._fields and visit.user_id.sale_team_id:
                visit.team_id = visit.user_id.sale_team_id
            elif visit.user_id:
                visit.team_id = self.env['crm.team']._get_default_team_id(user_id=visit.user_id.id)
            else:
                visit.team_id = False

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        if self.contact_id and self.contact_id.parent_id != self.partner_id:
            self.contact_id = False
        if self.partner_id and not self.location:
            parts = [p for p in (self.partner_id.street, self.partner_id.city) if p]
            if parts:
                self.location = ', '.join(parts)

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence'].sudo()
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                company_id = vals.get('company_id') or self.env.company.id
                vals['name'] = seq.with_company(company_id).next_by_code('sm.customer.visit') or 'New'
        return super().create(vals_list)

    def action_complete(self):
        now = fields.Datetime.now()
        for visit in self.filtered(lambda v: v.state == 'planned'):
            visit.write({'state': 'done', 'completed_date': now})
        return True

    def action_cancel(self):
        self.filtered(lambda v: v.state != 'cancel').write({'state': 'cancel'})
        return True

    def action_reset_planned(self):
        self.filtered(lambda v: v.state in ('done', 'cancel')).write({
            'state': 'planned',
            'completed_date': False,
        })
        return True

    def action_create_quotation(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('New Quotation'),
            'res_model': 'sale.order',
            'view_mode': 'form',
            'context': {
                'default_partner_id': self.partner_id.id,
                'default_user_id': self.user_id.id,
                'default_team_id': self.team_id.id if self.team_id else False,
                'default_origin': self.name,
            },
        }
