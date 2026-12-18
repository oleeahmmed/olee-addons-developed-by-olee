from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import date_utils

METRIC_SELECTION = [
    ('invoiced', 'Invoiced Sales (Untaxed)'),
    ('confirmed', 'Confirmed Orders (Untaxed)'),
    ('collected', 'Collected Sales (Untaxed)'),
]
PERIOD_UNITS = {
    'monthly': 'month',
    'quarterly': 'quarter',
    'yearly': 'year',
}


def default_month_start(record):
    return date_utils.start_of(fields.Date.context_today(record), 'month')


def default_month_end(record):
    return date_utils.end_of(fields.Date.context_today(record), 'month')


def default_user_team(env, user):
    if not user:
        return env['crm.team']
    if 'sale_team_id' in user._fields and user.sale_team_id:
        return user.sale_team_id
    return env['crm.team']._get_default_team_id(user_id=user.id)


def format_period_label(period_type, date_from, date_to):
    if not date_from or not date_to:
        return ''
    if period_type == 'monthly':
        return date_from.strftime('%b %Y')
    if period_type == 'quarterly':
        quarter = (date_from.month - 1) // 3 + 1
        return f'Q{quarter} {date_from.year}'
    if period_type == 'yearly':
        return str(date_from.year)
    return f'{date_from} – {date_to}'


class SmSalesTarget(models.Model):
    _name = 'sm.sales.target'
    _description = 'Sales Target'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_from desc, target_scope, id desc'
    _check_company_auto = True

    name = fields.Char(compute='_compute_name', store=True, readonly=False, default='Sales Target')
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', readonly=True)
    active = fields.Boolean(default=True)
    target_scope = fields.Selection(
        [('user', 'Salesperson'), ('team', 'Sales Team')],
        string='Target For',
        required=True,
        default='user',
        index=True,
        tracking=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Salesperson',
        index=True,
        tracking=True,
        domain="[('share', '=', False)]",
    )
    team_id = fields.Many2one(
        'crm.team',
        string='Sales Team',
        index=True,
        tracking=True,
        check_company=True,
        compute='_compute_team_id',
        store=True,
        readonly=False,
    )
    period_type = fields.Selection(
        [
            ('monthly', 'Monthly'),
            ('quarterly', 'Quarterly'),
            ('yearly', 'Yearly'),
            ('custom', 'Custom'),
        ],
        default='monthly',
        required=True,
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
    metric = fields.Selection(
        METRIC_SELECTION,
        string='Measure By',
        default='invoiced',
        required=True,
        tracking=True,
        help=(
            'Invoiced: posted customer invoices minus credit notes (untaxed, company currency). '
            'Confirmed: confirmed sales orders via sale.report (untaxed, company currency). '
            'Collected: paid/in-payment portion of posted customer invoices dated in this period '
            '(untaxed pro-rata, company currency).'
        ),
    )
    target_amount = fields.Monetary(
        string='Target Amount',
        currency_field='currency_id',
        required=True,
        tracking=True,
    )
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'), ('closed', 'Closed')],
        default='active',
        required=True,
        copy=False,
        index=True,
        tracking=True,
    )
    notes = fields.Text()

    achieved_amount = fields.Monetary(
        string='Achieved',
        currency_field='currency_id',
        compute='_compute_achievement',
    )
    remaining_amount = fields.Monetary(
        string='Remaining',
        currency_field='currency_id',
        compute='_compute_achievement',
    )
    variance_amount = fields.Monetary(
        string='Variance',
        currency_field='currency_id',
        compute='_compute_achievement',
    )
    achievement_pct = fields.Float(
        string='Achievement %',
        digits=(16, 1),
        compute='_compute_achievement',
    )
    progress_status = fields.Selection(
        [
            ('achieved', 'Achieved'),
            ('on_track', 'On Track'),
            ('at_risk', 'At Risk'),
            ('behind', 'Behind'),
            ('upcoming', 'Upcoming'),
        ],
        string='Progress',
        compute='_compute_achievement',
        search='_search_progress_status',
    )

    _check_positive_target = models.Constraint(
        'CHECK(target_amount > 0)',
        'Target amount must be greater than zero.',
    )
    _check_dates = models.Constraint(
        'CHECK(date_to >= date_from)',
        'End date must be on or after start date.',
    )

    @api.depends('target_scope', 'user_id', 'team_id', 'period_type', 'date_from', 'date_to')
    def _compute_name(self):
        for target in self:
            owner = target.user_id.name if target.target_scope == 'user' else target.team_id.name
            period = format_period_label(target.period_type, target.date_from, target.date_to)
            parts = [p for p in (owner, period) if p]
            target.name = ' — '.join(parts) if parts else self.env._('Sales Target')

    @api.depends('target_scope', 'user_id')
    def _compute_team_id(self):
        for target in self:
            if target.target_scope == 'user' and target.user_id:
                target.team_id = default_user_team(self.env, target.user_id)

    @api.onchange('target_scope')
    def _onchange_target_scope(self):
        if self.target_scope == 'team':
            self.user_id = False
        elif self.user_id:
            self.team_id = default_user_team(self.env, self.user_id)

    @api.onchange('period_type', 'date_from')
    def _onchange_period(self):
        unit = PERIOD_UNITS.get(self.period_type)
        if unit and self.date_from:
            self.date_from = date_utils.start_of(self.date_from, unit)
            self.date_to = date_utils.end_of(self.date_from, unit)

    @api.constrains('target_scope', 'user_id', 'team_id')
    def _check_owner(self):
        for target in self:
            if target.target_scope == 'user' and not target.user_id:
                raise ValidationError(self.env._('Select a Salesperson for a salesperson target.'))
            if target.target_scope == 'team' and not target.team_id:
                raise ValidationError(self.env._('Select a Sales Team for a team target.'))

    @api.constrains(
        'company_id', 'target_scope', 'user_id', 'team_id', 'metric',
        'period_type', 'date_from', 'date_to', 'active',
    )
    def _check_no_overlap(self):
        for target in self.filtered('active'):
            owner_domain = (
                [('user_id', '=', target.user_id.id)]
                if target.target_scope == 'user'
                else [('team_id', '=', target.team_id.id)]
            )
            conflict = self.sudo().search([
                ('id', '!=', target.id),
                ('active', '=', True),
                ('company_id', '=', target.company_id.id),
                ('target_scope', '=', target.target_scope),
                ('metric', '=', target.metric),
                ('period_type', '=', target.period_type),
                ('date_from', '<=', target.date_to),
                ('date_to', '>=', target.date_from),
                *owner_domain,
            ], limit=1)
            if conflict:
                raise ValidationError(self.env._(
                    'Overlapping %(period)s target "%(other)s" already exists for this %(scope)s and metric.',
                    period=target.period_type,
                    other=conflict.name,
                    scope=self.env._('salesperson') if target.target_scope == 'user' else self.env._('team'),
                ))

    # ------------------------------------------------------------------
    # Shared batched sales actuals (reused by commissions & team members)
    # ------------------------------------------------------------------

    @api.model
    def _sm_actuals_for_bucket(self, company_id, metric, date_from, date_to, scope, owner_ids):
        """Return {owner_id: amount} in company currency for a single (company, metric, period, scope)."""
        if not owner_ids or not company_id or not date_from or not date_to:
            return {}
        owner_list = sorted(set(owner_ids))
        if metric == 'confirmed':
            field_name = 'user_id' if scope == 'user' else 'team_id'
            dt_from = datetime.combine(date_from, time.min)
            dt_next = datetime.combine(date_to + timedelta(days=1), time.min)
            rows = self.env['sale.order'].sudo()._read_group(
                [
                    ('company_id', '=', company_id),
                    ('state', 'in', ('sale', 'done')),
                    ('date_order', '>=', fields.Datetime.to_datetime(dt_from)),
                    ('date_order', '<', fields.Datetime.to_datetime(dt_next)),
                    (field_name, 'in', owner_list),
                ],
                [field_name],
                ['amount_untaxed:sum'],
            )
            return {rec.id: (val or 0.0) for rec, val in rows if rec}

        field_name = 'invoice_user_id' if scope == 'user' else 'team_id'
        base_domain = [
            ('company_id', '=', company_id),
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
            ('date', '>=', date_from),
            ('date', '<=', date_to),
            (field_name, 'in', owner_list),
        ]
        if metric == 'invoiced':
            rows = self.env['account.move'].sudo()._read_group(
                base_domain,
                [field_name],
                ['amount_untaxed_signed:sum'],
            )
            return {rec.id: (val or 0.0) for rec, val in rows if rec}

        if metric == 'collected':
            moves = self.env['account.move'].sudo().search_read(
                base_domain + [('payment_state', 'in', ('paid', 'in_payment', 'partial'))],
                [field_name, 'amount_untaxed_signed', 'amount_total_signed', 'amount_residual_signed'],
            )
            totals = {}
            for move in moves:
                owner = move.get(field_name)
                if not owner:
                    continue
                oid = owner[0] if isinstance(owner, (list, tuple)) else owner
                total = move.get('amount_total_signed') or 0.0
                if not total:
                    continue
                residual = move.get('amount_residual_signed') or 0.0
                untaxed = move.get('amount_untaxed_signed') or 0.0
                ratio = min(max((total - residual) / total, 0.0), 1.0)
                totals[oid] = totals.get(oid, 0.0) + untaxed * ratio
            return totals

        return {}

    @api.depends(
        'company_id', 'target_scope', 'user_id', 'team_id',
        'metric', 'date_from', 'date_to', 'target_amount',
    )
    def _compute_achievement(self):
        today = fields.Date.context_today(self)
        buckets = {}
        for target in self:
            owner = target.user_id if target.target_scope == 'user' else target.team_id
            if target.company_id and owner and target.date_from and target.date_to:
                key = (target.company_id.id, target.metric, target.date_from, target.date_to, target.target_scope)
                buckets.setdefault(key, set()).add(owner.id)

        actuals = {
            key: self._sm_actuals_for_bucket(*key, ids)
            for key, ids in buckets.items()
        }
        for target in self:
            owner = target.user_id if target.target_scope == 'user' else target.team_id
            achieved = 0.0
            if target.company_id and owner and target.date_from and target.date_to:
                key = (target.company_id.id, target.metric, target.date_from, target.date_to, target.target_scope)
                achieved = actuals.get(key, {}).get(owner.id, 0.0)
            goal = target.target_amount or 0.0
            pct = round(max(achieved, 0.0) / goal * 100.0, 1) if goal > 0 else 0.0

            if goal > 0 and achieved >= goal:
                status = 'achieved'
            elif target.date_from and today < target.date_from:
                status = 'upcoming'
            elif target.date_to and today > target.date_to:
                status = 'at_risk' if pct >= 80.0 else 'behind'
            else:
                span = ((target.date_to - target.date_from).days + 1) if (target.date_from and target.date_to) else 1
                elapsed = ((today - target.date_from).days + 1) if target.date_from else 1
                expected_pct = min(max(elapsed / max(span, 1) * 100.0, 0.0), 100.0)
                if pct >= expected_pct * 0.9:
                    status = 'on_track'
                elif pct >= expected_pct * 0.6:
                    status = 'at_risk'
                else:
                    status = 'behind'

            target.achieved_amount = achieved
            target.remaining_amount = max(goal - achieved, 0.0)
            target.variance_amount = achieved - goal
            target.achievement_pct = pct
            target.progress_status = status

    @api.model
    def _search_progress_status(self, operator, value):
        if operator not in ('=', '!=', 'in', 'not in'):
            raise NotImplementedError(f'Unsupported operator {operator} on progress_status')
        if isinstance(value, (list, tuple, set)):
            targets_set = set(value)
        else:
            try:
                targets_set = set(value)
            except TypeError:
                targets_set = {value}
        negate = operator in ('!=', 'not in')
        records = self.search([])
        matched = records.filtered(lambda r: (r.progress_status not in targets_set) if negate else (r.progress_status in targets_set)).ids
        return [('id', 'in', matched)]

    def action_activate(self):
        self.filtered(lambda r: r.state in ('draft', 'closed')).write({'state': 'active'})
        return True

    def action_close(self):
        self.filtered(lambda r: r.state == 'active').write({'state': 'closed'})
        return True

    def action_draft(self):
        self.filtered(lambda r: r.state in ('active', 'closed')).write({'state': 'draft'})
        return True

    def action_view_orders(self):
        self.ensure_one()
        dt_from = fields.Datetime.to_string(datetime.combine(self.date_from, time.min))
        dt_next = fields.Datetime.to_string(datetime.combine(self.date_to + timedelta(days=1), time.min))
        owner_domain = (
            [('user_id', '=', self.user_id.id)]
            if self.target_scope == 'user'
            else [('team_id', '=', self.team_id.id)]
        )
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
                *owner_domain,
            ],
            'context': {'create': False},
        }

    def action_view_invoices(self):
        self.ensure_one()
        owner_domain = (
            [('invoice_user_id', '=', self.user_id.id)]
            if self.target_scope == 'user'
            else [('team_id', '=', self.team_id.id)]
        )
        domain = [
            ('company_id', '=', self.company_id.id),
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
            *owner_domain,
        ]
        if self.metric == 'collected':
            domain.append(('payment_state', 'in', ('paid', 'in_payment', 'partial')))
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Invoices — %s', self.name),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': domain,
            'context': {'create': False},
        }
