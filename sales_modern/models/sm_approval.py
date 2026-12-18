from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class SmApprovalRule(models.Model):
    _name = 'sm.approval.rule'
    _description = 'Sales Approval Rule'
    _order = 'sequence, name, id'
    _check_company_auto = True

    name = fields.Char(required=True)
    sequence = fields.Integer(
        default=10,
        help='Rules with a lower sequence must be approved before higher-sequence rules.',
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', readonly=True)

    # Scope filters (AND — leave empty to apply to all orders)
    order_type_ids = fields.Many2many('sm.order.type', string='Order Types', check_company=True)
    customer_group_ids = fields.Many2many('sm.customer.group', string='Customer Groups', check_company=True)
    team_ids = fields.Many2many('crm.team', string='Sales Teams', check_company=True)

    # Trigger conditions (OR — at least one must be active)
    always_require = fields.Boolean(
        string='Always Require Approval',
        help='Trigger for every order matching the scope filters above (for example, sample orders).',
    )
    min_amount = fields.Monetary(
        string='Minimum Order Amount',
        currency_field='currency_id',
        help='Trigger when the order total (in company currency) is at least this amount. Leave 0 to disable.',
    )
    check_discount = fields.Boolean(string='Check Line Discount')
    max_discount_pct = fields.Float(
        string='Max Allowed Discount (%)',
        digits=(16, 2),
        help='Trigger when any order line discount exceeds this percentage.',
    )
    on_credit_exceeded = fields.Boolean(
        string='Credit Limit Exceeded / Hold',
        help='Trigger when the customer is on credit hold or confirming exceeds their credit limit.',
    )

    # Approver (at least one required)
    approver_group_id = fields.Many2one('res.groups', string='Approver Group')
    approver_user_id = fields.Many2one(
        'res.users',
        string='Approver User',
        domain="[('share', '=', False)]",
    )
    notify_approvers = fields.Boolean(string='Schedule To-Do Activity', default=True)
    description = fields.Text(string='Notes')
    request_count = fields.Integer(string='Requests', compute='_compute_request_count')

    _check_thresholds = models.Constraint(
        'CHECK(min_amount >= 0 AND max_discount_pct >= 0 AND max_discount_pct <= 100)',
        'Minimum amount must be non-negative and maximum discount must be between 0% and 100%.',
    )

    @api.constrains(
        'always_require', 'min_amount', 'check_discount', 'on_credit_exceeded',
        'approver_group_id', 'approver_user_id',
    )
    def _check_rule_configuration(self):
        for rule in self:
            if not (rule.always_require or rule.min_amount > 0 or rule.check_discount or rule.on_credit_exceeded):
                raise ValidationError(self.env._(
                    'Rule "%s": enable at least one condition (Always, Minimum Order Amount, Discount, or Credit Limit).',
                    rule.name,
                ))
            if not (rule.approver_group_id or rule.approver_user_id):
                raise ValidationError(self.env._(
                    'Rule "%s": select an Approver Group or an Approver User.',
                    rule.name,
                ))

    def _compute_request_count(self):
        counts = dict(self.env['sm.approval.request'].sudo()._read_group(
            [('rule_id', 'in', self.ids), ('company_id', 'in', self.env.companies.ids)],
            ['rule_id'],
            ['__count'],
        ))
        for rule in self:
            rule.request_count = counts.get(rule, 0)

    def _matches_order(self, order, order_amount_company, max_discount, credit_exceeded, credit_hold):
        """Return (matched, reasons) for a single unconfirmed sale.order."""
        self.ensure_one()
        if self.company_id != order.company_id:
            return False, []
        if self.order_type_ids and order.sm_order_type_id not in self.order_type_ids:
            return False, []
        partner_group = order.partner_id.commercial_partner_id.sm_customer_group_id
        if self.customer_group_ids and partner_group not in self.customer_group_ids:
            return False, []
        if self.team_ids and order.team_id not in self.team_ids:
            return False, []

        reasons = []
        if self.always_require:
            reasons.append(self.env._('Mandatory rule'))
        if self.min_amount > 0 and order_amount_company >= self.min_amount:
            reasons.append(self.env._(
                'Amount %s >= %s',
                f'{order_amount_company:,.2f}',
                f'{self.min_amount:,.2f}',
            ))
        if self.check_discount and max_discount > self.max_discount_pct:
            reasons.append(self.env._(
                'Discount %s%% > %s%%',
                f'{max_discount:.2f}'.rstrip('0').rstrip('.'),
                f'{self.max_discount_pct:.2f}'.rstrip('0').rstrip('.'),
            ))
        if self.on_credit_exceeded and (credit_hold or credit_exceeded):
            reasons.append(
                self.env._('Customer on credit hold') if credit_hold
                else self.env._('Credit limit exceeded')
            )
        return bool(reasons), reasons

    def action_view_requests(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Approval Requests — %s', self.name),
            'res_model': 'sm.approval.request',
            'view_mode': 'list,form',
            'domain': [('rule_id', '=', self.id)],
            'context': {'create': False},
        }


class SmApprovalRequest(models.Model):
    _name = 'sm.approval.request'
    _description = 'Sales Approval Request'
    _rec_name = 'rule_id'
    _order = 'sequence, id'
    _check_company_auto = True

    order_id = fields.Many2one('sale.order', string='Sales Order', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one('res.company', related='order_id.company_id', store=True, index=True)
    partner_id = fields.Many2one('res.partner', related='order_id.partner_id', store=True, string='Customer')
    order_user_id = fields.Many2one('res.users', related='order_id.user_id', store=True, string='Salesperson')
    currency_id = fields.Many2one('res.currency', related='order_id.currency_id', readonly=True)
    amount_total = fields.Monetary(related='order_id.amount_total', currency_field='currency_id', readonly=True)
    rule_id = fields.Many2one('sm.approval.rule', string='Rule', required=True, ondelete='restrict', index=True)
    sequence = fields.Integer(default=10)
    approver_group_id = fields.Many2one('res.groups', string='Approver Group')
    approver_user_id = fields.Many2one('res.users', string='Approver User')
    reason = fields.Char(string='Triggered By', readonly=True)
    state = fields.Selection(
        [
            ('pending', 'Pending'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
            ('cancelled', 'Cancelled'),
        ],
        default='pending',
        required=True,
        index=True,
    )
    decided_by = fields.Many2one('res.users', readonly=True)
    decided_date = fields.Datetime(readonly=True)
    note = fields.Char(string='Decision Note')
    activity_ids = fields.Many2many(
        'mail.activity',
        'sm_approval_request_activity_rel',
        'request_id',
        'activity_id',
        string='Scheduled Activities',
        copy=False,
    )

    def _compute_display_name(self):
        for req in self:
            if req.order_id and req.rule_id:
                req.display_name = f'{req.order_id.name} — {req.rule_id.name}'
            else:
                req.display_name = req.rule_id.name or self.env._('Approval Request')

    def write(self, vals):
        protected = {'state', 'decided_by', 'decided_date', 'rule_id', 'order_id'}
        if protected.intersection(vals) and not self.env.su and not self.env.user.has_group('base.group_system'):
            raise AccessError(self.env._(
                'Use the Approve or Reject buttons on the sales order instead of editing approval decisions directly.'
            ))
        return super().write(vals)

    def _user_can_approve(self, user=None):
        self.ensure_one()
        user = user or self.env.user
        if user._is_superuser() or user.has_group('base.group_system'):
            return True
        req_sudo = self.sudo()
        if req_sudo.approver_user_id and req_sudo.approver_user_id == user:
            return True
        if req_sudo.approver_group_id:
            group = req_sudo.approver_group_id.sudo()
            group_users = getattr(group, 'all_user_ids', group.user_ids)
            if user in group_users:
                return True
        return False

    def _approver_users(self):
        self.ensure_one()
        req_sudo = self.sudo()
        users = self.env['res.users'].sudo()
        if req_sudo.approver_user_id:
            users |= req_sudo.approver_user_id
        if req_sudo.approver_group_id:
            group = req_sudo.approver_group_id
            users |= getattr(group, 'all_user_ids', group.user_ids)
        return users.filtered(lambda u: u.active and not u.share and req_sudo.company_id in u.company_ids)[:5]

    def _schedule_activities(self):
        for req in self.sudo():
            if not req.rule_id.notify_approvers or req.state != 'pending':
                continue
            created = self.env['mail.activity'].sudo()
            summary = self.env._('Approve %s (%s)', req.order_id.name, req.rule_id.name)
            for approver in req._approver_users():
                created |= req.order_id.sudo().activity_schedule(
                    'mail.mail_activity_data_todo',
                    user_id=approver.id,
                    summary=summary,
                    note=req.reason or '',
                )
            if created:
                req.write({'activity_ids': [Command.link(a.id) for a in created]})

    def _close_activities(self):
        activities = self.sudo().mapped('activity_ids').filtered(lambda a: a.exists() and a.active)
        if activities:
            activities.action_done()

    def action_open_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'res_id': self.order_id.id,
            'view_mode': 'form',
        }
