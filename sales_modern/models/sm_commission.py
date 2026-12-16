from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .sm_sales_target import METRIC_SELECTION, default_month_end, default_month_start, default_user_team

_PAYOUT_GROUPS = (
    'sales_team.group_sale_manager',
    'account.group_account_invoice',
    'account.group_account_manager',
)
_ACCOUNTANT_WRITABLE_FIELDS = frozenset({'payment_ref', 'notes'})


class SmCommissionPlan(models.Model):
    _name = 'sm.commission.plan'
    _description = 'Commission Plan'
    _order = 'sequence, name, id'
    _check_company_auto = True

    name = fields.Char(required=True)
    code = fields.Char(copy=False, index=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', readonly=True)
    basis = fields.Selection(
        METRIC_SELECTION,
        string='Calculation Basis',
        default='invoiced',
        required=True,
    )
    rate_type = fields.Selection(
        [
            ('flat', 'Flat Percentage'),
            ('tiered_amount', 'Tiered by Sales Amount'),
            ('tiered_achievement', 'Tiered by Target Achievement %'),
        ],
        default='flat',
        required=True,
    )
    flat_rate = fields.Float(string='Commission Rate (%)', digits=(16, 2), default=2.0)
    tier_mode = fields.Selection(
        [
            ('retroactive', 'Whole Amount (matching slab rate)'),
            ('progressive', 'Progressive / Marginal (each slab)'),
        ],
        string='Tier Application',
        default='retroactive',
        required=True,
    )
    min_achievement_pct = fields.Float(
        string='Min Target Achievement (%)',
        digits=(16, 2),
        default=0.0,
        help='If set and the salesperson has a matching target, pay zero commission below this achievement percentage.',
    )
    tier_ids = fields.One2many('sm.commission.tier', 'plan_id', string='Rate Tiers', copy=True)
    user_ids = fields.Many2many(
        'res.users',
        string='Assigned Salespersons',
        domain="[('share', '=', False)]",
    )
    team_ids = fields.Many2many('crm.team', string='Assigned Teams', check_company=True)
    description = fields.Text(string='Notes')
    commission_count = fields.Integer(string='Commissions', compute='_compute_commission_count')

    _check_rates = models.Constraint(
        'CHECK(flat_rate >= 0 AND flat_rate <= 100 AND min_achievement_pct >= 0)',
        'Commission rate must be between 0% and 100%, and minimum achievement cannot be negative.',
    )

    @api.constrains('rate_type', 'tier_ids')
    def _check_tiers_present(self):
        for plan in self:
            if plan.rate_type != 'flat' and not plan.tier_ids:
                raise ValidationError(self.env._(
                    'Commission plan "%s": add at least one rate tier for tiered calculations.',
                    plan.name,
                ))

    def _compute_commission_count(self):
        counts = dict(self.env['sm.commission'].sudo()._read_group(
            [('plan_id', 'in', self.ids), ('company_id', 'in', self.env.companies.ids)],
            ['plan_id'],
            ['__count'],
        ))
        for plan in self:
            plan.commission_count = counts.get(plan, 0)

    def _compute_commission_amount(self, base_amount, achievement_pct=None):
        """Return (effective_rate_pct, rounded_commission_amount)."""
        self.ensure_one()
        base = base_amount or 0.0
        if base <= 0.0:
            return 0.0, 0.0
        if self.min_achievement_pct > 0.0 and achievement_pct is not None and achievement_pct < self.min_achievement_pct:
            return 0.0, 0.0

        rate = 0.0
        amount = 0.0
        if self.rate_type == 'flat':
            rate = self.flat_rate or 0.0
            amount = base * rate / 100.0
        else:
            tiers = self.tier_ids.sorted(key=lambda t: (t.threshold, t.id))
            if self.rate_type == 'tiered_achievement':
                pct = achievement_pct or 0.0
                matched = [t for t in tiers if pct >= t.threshold]
                rate = matched[-1].rate if matched else 0.0
                amount = base * rate / 100.0
            elif self.rate_type == 'tiered_amount':
                if self.tier_mode == 'retroactive':
                    matched = [t for t in tiers if base >= t.threshold]
                    rate = matched[-1].rate if matched else 0.0
                    amount = base * rate / 100.0
                else:
                    tier_list = list(tiers)
                    for idx, tier in enumerate(tier_list):
                        lo = tier.threshold
                        if base <= lo:
                            break
                        hi = tier_list[idx + 1].threshold if idx + 1 < len(tier_list) else None
                        slab = (min(base, hi) - lo) if hi is not None else (base - lo)
                        if slab > 0.0:
                            amount += slab * tier.rate / 100.0
                    rate = round(amount / base * 100.0, 2) if base > 0.0 else 0.0

        return rate, self.currency_id.round(amount)

    def action_view_commissions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Commissions — %s', self.name),
            'res_model': 'sm.commission',
            'view_mode': 'list,form',
            'domain': [('plan_id', '=', self.id)],
            'context': {'default_plan_id': self.id},
        }


class SmCommissionTier(models.Model):
    _name = 'sm.commission.tier'
    _description = 'Commission Tier'
    _order = 'threshold, id'

    plan_id = fields.Many2one('sm.commission.plan', required=True, ondelete='cascade', index=True)
    threshold = fields.Float(string='From (Amount / %)', required=True, digits=(16, 2), default=0.0)
    rate = fields.Float(string='Rate (%)', required=True, digits=(16, 2))

    _check_tier_values = models.Constraint(
        'CHECK(threshold >= 0 AND rate >= 0 AND rate <= 100)',
        'Tier threshold must be non-negative and rate must be between 0% and 100%.',
    )
    _uniq_plan_threshold = models.Constraint(
        'unique(plan_id, threshold)',
        'Each tier threshold must be unique within a commission plan.',
    )


class SmCommission(models.Model):
    _name = 'sm.commission'
    _description = 'Sales Commission'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_from desc, id desc'
    _check_company_auto = True

    name = fields.Char(
        string='Reference',
        required=True,
        copy=False,
        readonly=True,
        default='New',
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', readonly=True)
    plan_id = fields.Many2one(
        'sm.commission.plan',
        string='Commission Plan',
        required=True,
        check_company=True,
        tracking=True,
        ondelete='restrict',
    )
    basis = fields.Selection(related='plan_id.basis', store=True, readonly=True)
    user_id = fields.Many2one(
        'res.users',
        string='Salesperson',
        required=True,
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
    date_from = fields.Date(
        string='Start Date',
        required=True,
        default=default_month_start,
        index=True,
        tracking=True,
    )
    date_to = fields.Date(
        string='End Date',
        required=True,
        default=default_month_end,
        index=True,
        tracking=True,
    )
    target_id = fields.Many2one(
        'sm.sales.target',
        string='Matched Target',
        check_company=True,
    )

    # Stored calculation snapshot so approved/paid statements do not drift when later records change.
    base_amount = fields.Monetary(string='Sales Base', currency_field='currency_id', readonly=True, tracking=True)
    target_amount = fields.Monetary(string='Target', currency_field='currency_id', readonly=True)
    achievement_pct = fields.Float(string='Achievement %', digits=(16, 1), readonly=True)
    effective_rate = fields.Float(string='Rate (%)', digits=(16, 2), readonly=True)
    calculated_amount = fields.Monetary(string='Calculated', currency_field='currency_id', readonly=True)
    adjustment_amount = fields.Monetary(
        string='Adjustment',
        currency_field='currency_id',
        default=0.0,
        tracking=True,
        help='Optional manual bonus (positive) or deduction (negative).',
    )
    adjustment_reason = fields.Char(string='Adjustment Reason')
    commission_amount = fields.Monetary(
        string='Total Payable',
        currency_field='currency_id',
        compute='_compute_commission_amount',
        store=True,
        tracking=True,
    )
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('approved', 'Approved'),
            ('paid', 'Paid'),
            ('cancel', 'Cancelled'),
        ],
        default='draft',
        required=True,
        copy=False,
        index=True,
        tracking=True,
    )
    approved_by = fields.Many2one('res.users', readonly=True, copy=False)
    approved_date = fields.Datetime(readonly=True, copy=False)
    paid_date = fields.Date(readonly=True, copy=False, tracking=True)
    payment_ref = fields.Char(string='Payment Reference', copy=False)
    last_computed_date = fields.Datetime(readonly=True, copy=False)
    notes = fields.Text()
    sm_is_manager = fields.Boolean(compute='_compute_sm_is_manager')

    _check_dates = models.Constraint(
        'CHECK(date_to >= date_from)',
        'End date must be on or after start date.',
    )

    def _compute_sm_is_manager(self):
        is_mgr = self.env.su or self.env.user.has_group('sales_team.group_sale_manager')
        for comm in self:
            comm.sm_is_manager = is_mgr

    @api.depends('user_id')
    def _compute_team_id(self):
        for comm in self:
            if comm.user_id and not comm.team_id:
                comm.team_id = default_user_team(self.env, comm.user_id)

    @api.depends('calculated_amount', 'adjustment_amount')
    def _compute_commission_amount(self):
        for comm in self:
            comm.commission_amount = max((comm.calculated_amount or 0.0) + (comm.adjustment_amount or 0.0), 0.0)

    def _require_manager(self):
        if not (self.env.su or self.env.user.has_group('sales_team.group_sale_manager')):
            raise AccessError(self.env._('Only a Sales Manager can perform this action on commissions.'))

    def _require_payout_right(self):
        if not (self.env.su or any(self.env.user.has_group(g) for g in _PAYOUT_GROUPS)):
            raise AccessError(self.env._('Only a Sales Manager or Accounting user can mark commissions as paid.'))

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence'].sudo()
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == 'New':
                company_id = vals.get('company_id') or self.env.company.id
                vals['name'] = seq.with_company(company_id).next_by_code('sm.commission') or 'New'
        records = super().create(vals_list)
        records._recalculate_drafts()
        return records

    def write(self, vals):
        if not self.env.su:
            if self.env.user.has_group('sales_team.group_sale_manager'):
                locked_fields = {'plan_id', 'user_id', 'date_from', 'date_to', 'company_id', 'adjustment_amount'}
                if locked_fields.intersection(vals) and any(r.state in ('approved', 'paid') for r in self):
                    raise UserError(self.env._(
                        'Reset the commission to Draft before changing its plan, period, salesperson, or adjustment.'
                    ))
            else:
                disallowed = set(vals) - _ACCOUNTANT_WRITABLE_FIELDS
                if disallowed:
                    raise AccessError(self.env._(
                        'Only a Sales Manager can edit commission terms or states. '
                        'Accounting users may update Payment Reference and Notes.'
                    ))
                if 'payment_ref' in vals and any(r.state in ('paid', 'cancel') for r in self):
                    raise UserError(self.env._('Payment reference cannot be changed on paid or cancelled commissions.'))
        return super().write(vals)

    def unlink(self):
        if any(r.state in ('approved', 'paid') for r in self):
            raise UserError(self.env._('Approved or paid commissions cannot be deleted. Cancel or reset to draft first.'))
        return super().unlink()

    def _find_matching_target(self, comm_sudo):
        existing = comm_sudo.target_id
        if (
            existing and existing.active
            and existing.company_id == comm_sudo.company_id
            and existing.target_scope == 'user'
            and existing.user_id == comm_sudo.user_id
            and existing.date_from <= comm_sudo.date_to
            and existing.date_to >= comm_sudo.date_from
        ):
            return existing
        Target = self.env['sm.sales.target'].sudo()
        candidates = Target.search([
            ('active', '=', True),
            ('state', 'in', ('active', 'closed')),
            ('company_id', '=', comm_sudo.company_id.id),
            ('target_scope', '=', 'user'),
            ('user_id', '=', comm_sudo.user_id.id),
            ('date_from', '<=', comm_sudo.date_to),
            ('date_to', '>=', comm_sudo.date_from),
        ])
        if not candidates:
            return Target
        # Prefer exact period match + matching basis, then shortest overlapping target.
        def rank(t):
            exact = 0 if (t.date_from == comm_sudo.date_from and t.date_to == comm_sudo.date_to) else 1
            same_metric = 0 if t.metric == comm_sudo.plan_id.basis else 1
            span = (t.date_to - t.date_from).days
            return (exact, same_metric, span, t.id)
        return sorted(candidates, key=rank)[0]

    def _recalculate_drafts(self):
        drafts = self.sudo().filtered(lambda r: r.state == 'draft')
        if not drafts:
            return
        Target = self.env['sm.sales.target']
        buckets = {}
        for comm in drafts:
            key = (comm.company_id.id, comm.plan_id.basis, comm.date_from, comm.date_to, 'user')
            buckets.setdefault(key, set()).add(comm.user_id.id)
        actuals = {
            key: Target._sm_actuals_for_bucket(*key, ids)
            for key, ids in buckets.items()
        }
        now = fields.Datetime.now()
        for comm in drafts:
            key = (comm.company_id.id, comm.plan_id.basis, comm.date_from, comm.date_to, 'user')
            base = comm.currency_id.round(actuals.get(key, {}).get(comm.user_id.id, 0.0))
            target = self._find_matching_target(comm)
            target_amt = target.target_amount if target else 0.0
            if target and target_amt > 0.0:
                if target.metric == comm.plan_id.basis and target.date_from == comm.date_from and target.date_to == comm.date_to:
                    ach_pct = round(max(base, 0.0) / target_amt * 100.0, 1)
                else:
                    ach_pct = target.achievement_pct
            else:
                ach_pct = None
            rate, calc_amt = comm.plan_id._compute_commission_amount(base, ach_pct)
            comm.write({
                'target_id': target.id if target else False,
                'base_amount': base,
                'target_amount': target_amt,
                'achievement_pct': ach_pct or 0.0,
                'effective_rate': rate,
                'calculated_amount': calc_amt,
                'last_computed_date': now,
            })

    def action_recalculate(self):
        self._require_manager()
        non_draft = self.filtered(lambda r: r.state != 'draft')
        if non_draft:
            raise UserError(self.env._(
                'Only draft commissions can be recalculated (%s).',
                ', '.join(non_draft.mapped('name')),
            ))
        self._recalculate_drafts()
        return True

    def action_approve(self):
        self._require_manager()
        now = fields.Datetime.now()
        for comm in self.filtered(lambda r: r.state == 'draft'):
            comm.sudo().write({
                'state': 'approved',
                'approved_by': self.env.user.id,
                'approved_date': now,
            })
            comm.sudo().message_post(
                body=self.env._('Commission approved.'),
                author_id=self.env.user.partner_id.id,
            )
        return True

    def action_mark_paid(self):
        self._require_payout_right()
        today = fields.Date.context_today(self)
        for comm in self.filtered(lambda r: r.state == 'approved'):
            comm.sudo().write({
                'state': 'paid',
                'paid_date': today,
            })
            comm.sudo().message_post(
                body=self.env._('Commission marked as paid.'),
                author_id=self.env.user.partner_id.id,
            )
        return True

    def action_cancel(self):
        self._require_manager()
        if any(r.state == 'paid' for r in self):
            raise UserError(self.env._('Paid commissions cannot be cancelled.'))
        self.filtered(lambda r: r.state in ('draft', 'approved')).sudo().write({'state': 'cancel'})
        return True

    def action_reset_draft(self):
        self._require_manager()
        if any(r.state == 'paid' for r in self):
            raise UserError(self.env._('Paid commissions cannot be reset to draft.'))
        self.filtered(lambda r: r.state in ('approved', 'cancel')).sudo().write({
            'state': 'draft',
            'approved_by': False,
            'approved_date': False,
        })
        return True

    def action_view_orders(self):
        self.ensure_one()
        dt_from = fields.Datetime.to_string(datetime.combine(self.date_from, time.min))
        dt_next = fields.Datetime.to_string(datetime.combine(self.date_to + timedelta(days=1), time.min))
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Orders — %s', self.name),
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [
                ('company_id', '=', self.company_id.id),
                ('state', '=', 'sale'),
                ('date_order', '>=', dt_from),
                ('date_order', '<', dt_next),
                ('user_id', '=', self.user_id.id),
            ],
            'context': {'create': False},
        }

    def action_view_invoices(self):
        self.ensure_one()
        domain = [
            ('company_id', '=', self.company_id.id),
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
            ('invoice_user_id', '=', self.user_id.id),
        ]
        if self.basis == 'collected':
            domain.append(('payment_state', 'in', ('paid', 'in_payment', 'partial')))
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Invoices — %s', self.name),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': domain,
            'context': {'create': False},
        }


class SmCommissionGenerate(models.TransientModel):
    _name = 'sm.commission.generate'
    _description = 'Generate Sales Commissions'

    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
    )
    plan_id = fields.Many2one(
        'sm.commission.plan',
        string='Commission Plan',
        required=True,
        domain="[('company_id', '=', company_id)]",
    )
    date_from = fields.Date(string='Start Date', required=True, default=default_month_start)
    date_to = fields.Date(string='End Date', required=True, default=default_month_end)
    user_ids = fields.Many2many(
        'res.users',
        string='Salespersons',
        domain="[('share', '=', False)]",
        help='Leave empty to generate for every salesperson assigned to the plan (or all active team members if unassigned).',
    )
    skip_existing = fields.Boolean(
        string='Skip Existing Statements',
        default=True,
        help='Do not create a duplicate if a non-cancelled commission already exists for the same plan, salesperson, and period.',
    )

    def action_generate(self):
        self.ensure_one()
        if not (self.env.su or self.env.user.has_group('sales_team.group_sale_manager')):
            raise AccessError(self.env._('Only a Sales Manager can generate commissions.'))
        if self.date_to < self.date_from:
            raise ValidationError(self.env._('End date must be on or after start date.'))

        users = self.user_ids
        if not users:
            plan = self.plan_id
            users = plan.user_ids | plan.team_ids.mapped('member_ids')
        if not users:
            members = self.env['crm.team.member'].search([
                ('active', '=', True),
                '|', ('crm_team_id.company_id', '=', False), ('crm_team_id.company_id', '=', self.company_id.id),
            ])
            users = members.mapped('user_id')
        users = users.filtered(lambda u: u.active and not u.share)
        if not users:
            raise UserError(self.env._('No active salespersons found for this commission plan.'))

        Commission = self.env['sm.commission']
        existing_user_ids = set()
        if self.skip_existing:
            existing = Commission.search([
                ('company_id', '=', self.company_id.id),
                ('plan_id', '=', self.plan_id.id),
                ('user_id', 'in', users.ids),
                ('date_from', '=', self.date_from),
                ('date_to', '=', self.date_to),
                ('state', '!=', 'cancel'),
            ])
            existing_user_ids = set(existing.mapped('user_id').ids)

        vals_list = [
            {
                'company_id': self.company_id.id,
                'plan_id': self.plan_id.id,
                'user_id': user.id,
                'date_from': self.date_from,
                'date_to': self.date_to,
            }
            for user in users
            if user.id not in existing_user_ids
        ]
        created = Commission.create(vals_list) if vals_list else Commission
        if not created:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': self.env._('Nothing to Generate'),
                    'message': self.env._('Commission statements already exist for all selected salespersons in this period.'),
                    'type': 'info',
                    'sticky': False,
                },
            }
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Generated Commissions (%s)', len(created)),
            'res_model': 'sm.commission',
            'view_mode': 'list,form',
            'domain': [('id', 'in', created.ids)],
            'context': {'default_plan_id': self.plan_id.id},
        }
