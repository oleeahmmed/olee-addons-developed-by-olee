from odoo import api, fields, models
from odoo.tools import date_utils

QUOTATION_STATES = ('draft', 'sent')


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    # Figures for the Sales Modern team cards. Computed on the fly (not stored): no new
    # columns, nothing to migrate when Odoo is updated. Amounts come from sale.report,
    # already converted to the company currency.
    sales_modern_quotation_count = fields.Integer('Open quotations', compute='_compute_sales_modern_stats')
    sales_modern_quotation_amount = fields.Monetary('Quoted', compute='_compute_sales_modern_stats', currency_field='currency_id')
    sales_modern_month_amount = fields.Monetary('Sold this month', compute='_compute_sales_modern_stats', currency_field='currency_id')
    sales_modern_member_count = fields.Integer('Salespeople', compute='_compute_sales_modern_stats')
    sales_modern_overdue_count = fields.Integer('Overdue quotations', compute='_compute_sales_modern_stats')

    def _compute_sales_modern_stats(self):
        month_start = date_utils.start_of(fields.Date.context_today(self), 'month')
        Report = self.env['sale.report']

        def by_team(model, domain, aggregate):
            if not self.ids:
                return {}
            return {team.id: value for team, value in model._read_group(
                [('team_id', 'in', self.ids)] + domain, ['team_id'], [aggregate])}

        quote_count = by_team(self.env['sale.order'], [('state', 'in', QUOTATION_STATES)], '__count')
        quote_amount = by_team(Report, [('state', 'in', QUOTATION_STATES)], 'price_subtotal:sum')
        month_amount = by_team(Report, [('state', '=', 'sale'), ('date', '>=', month_start)], 'price_subtotal:sum')
        overdue = by_team(
            self.env['sale.order'],
            [('state', '=', 'sent'), ('validity_date', '<', fields.Date.context_today(self))],
            '__count',
        )
        for team in self:
            team.sales_modern_quotation_count = quote_count.get(team.id, 0)
            team.sales_modern_quotation_amount = quote_amount.get(team.id) or 0.0
            team.sales_modern_month_amount = month_amount.get(team.id) or 0.0
            team.sales_modern_member_count = len(team.member_ids)
            team.sales_modern_overdue_count = overdue.get(team.id, 0)

    def sales_modern_open_quotations(self):
        """Card button: this team's open quotations on the Sales Modern page."""
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id('sales_modern.action_quotations')
        action['context'] = {'sales_modern_team_id': self.id}
        action['display_name'] = self.env._("Quotations · %s", self.display_name)
        return action

    def sales_modern_open_orders(self):
        """Card button: this team's sales orders on the Sales Modern page."""
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id('sales_modern.action_orders')
        action['context'] = {'sales_modern_team_id': self.id}
        action['display_name'] = self.env._("Sales Orders · %s", self.display_name)
        return action

    def sales_modern_open_targets(self):
        """Card menu link: sales targets belonging to this team."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Sales Targets · %s', self.display_name),
            'res_model': 'sm.sales.target',
            'view_mode': 'list,kanban,form',
            'domain': [('team_id', '=', self.id)],
            'context': {'default_target_scope': 'team', 'default_team_id': self.id},
        }


class CrmTeamMember(models.Model):
    _inherit = 'crm.team.member'

    # Non-stored, batched performance snapshot for the enriched Salespersons page.
    sm_currency_id = fields.Many2one('res.currency', compute='_compute_sm_currency_id')
    sm_quotation_count = fields.Integer('Open Quotes', compute='_compute_sm_performance')
    sm_month_sold = fields.Monetary('Sold (Month)', currency_field='sm_currency_id', compute='_compute_sm_performance')
    sm_month_invoiced = fields.Monetary('Invoiced (Month)', currency_field='sm_currency_id', compute='_compute_sm_performance')
    sm_month_collected = fields.Monetary('Collected (Month)', currency_field='sm_currency_id', compute='_compute_sm_performance')
    sm_target_amount = fields.Monetary('Current Target', currency_field='sm_currency_id', compute='_compute_sm_performance')
    sm_target_pct = fields.Float('Target %', digits=(16, 1), compute='_compute_sm_performance')
    sm_commission_due = fields.Monetary('Pending Commission', currency_field='sm_currency_id', compute='_compute_sm_performance')
    sm_open_activities = fields.Integer('Open Activities', compute='_compute_sm_performance')

    @api.depends_context('company')
    def _compute_sm_currency_id(self):
        currency = self.env.company.currency_id
        for member in self:
            member.sm_currency_id = currency

    @api.depends('user_id', 'crm_team_id')
    @api.depends_context('company')
    def _compute_sm_performance(self):
        company = self.env.company
        today = fields.Date.context_today(self)
        month_start = date_utils.start_of(today, 'month')
        month_end = date_utils.end_of(today, 'month')
        is_manager = self.env.su or self.env.user.has_group('sales_team.group_sale_manager')
        user_ids = sorted({
            m.user_id.id for m in self
            if m.user_id and isinstance(m.user_id.id, int)
            and (is_manager or m.user_id.id == self.env.user.id)
        })

        quotes = {}
        sold = {}
        invoiced = {}
        collected = {}
        target_by_user = {}
        comm_due = {}
        activities = {}

        if user_ids:
            Target = self.env['sm.sales.target']
            quotes = {
                u.id: cnt for u, cnt in self.env['sale.order'].sudo()._read_group(
                    [('company_id', '=', company.id), ('state', 'in', QUOTATION_STATES), ('user_id', 'in', user_ids)],
                    ['user_id'],
                    ['__count'],
                ) if u
            }
            sold = Target._sm_actuals_for_bucket(company.id, 'confirmed', month_start, month_end, 'user', user_ids)
            invoiced = Target._sm_actuals_for_bucket(company.id, 'invoiced', month_start, month_end, 'user', user_ids)
            collected = Target._sm_actuals_for_bucket(company.id, 'collected', month_start, month_end, 'user', user_ids)

            active_targets = Target.sudo().search([
                ('active', '=', True),
                ('state', '=', 'active'),
                ('company_id', '=', company.id),
                ('target_scope', '=', 'user'),
                ('user_id', 'in', user_ids),
                ('date_from', '<=', today),
                ('date_to', '>=', today),
            ])
            # Prefer shortest-span active target covering today (e.g. monthly over yearly).
            for target in sorted(active_targets, key=lambda t: ((t.date_to - t.date_from).days, t.id)):
                if target.user_id.id not in target_by_user:
                    target_by_user[target.user_id.id] = (target.target_amount or 0.0, target.achievement_pct or 0.0)

            comm_due = {
                u.id: (amt or 0.0) for u, amt in self.env['sm.commission'].sudo()._read_group(
                    [('company_id', '=', company.id), ('state', 'in', ('draft', 'approved')), ('user_id', 'in', user_ids)],
                    ['user_id'],
                    ['commission_amount:sum'],
                ) if u
            }
            activities = {
                u.id: cnt for u, cnt in self.env['mail.activity'].sudo()._read_group(
                    [('res_model', 'in', ('sale.order', 'res.partner')), ('user_id', 'in', user_ids)],
                    ['user_id'],
                    ['__count'],
                ) if u
            }

        for member in self:
            uid = member.user_id.id if member.user_id and isinstance(member.user_id.id, int) else False
            t_amt, t_pct = target_by_user.get(uid, (0.0, 0.0)) if uid else (0.0, 0.0)
            member.sm_quotation_count = quotes.get(uid, 0) if uid else 0
            member.sm_month_sold = sold.get(uid, 0.0) if uid else 0.0
            member.sm_month_invoiced = invoiced.get(uid, 0.0) if uid else 0.0
            member.sm_month_collected = collected.get(uid, 0.0) if uid else 0.0
            member.sm_target_amount = t_amt
            member.sm_target_pct = t_pct
            member.sm_commission_due = comm_due.get(uid, 0.0) if uid else 0.0
            member.sm_open_activities = activities.get(uid, 0) if uid else 0

    def action_sm_view_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Sales Orders · %s', self.user_id.display_name),
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('user_id', '=', self.user_id.id), ('state', '=', 'sale')],
            'context': {'default_user_id': self.user_id.id, 'default_team_id': self.crm_team_id.id},
        }

    def action_sm_view_targets(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Sales Targets · %s', self.user_id.display_name),
            'res_model': 'sm.sales.target',
            'view_mode': 'list,kanban,form',
            'domain': [('target_scope', '=', 'user'), ('user_id', '=', self.user_id.id)],
            'context': {
                'default_target_scope': 'user',
                'default_user_id': self.user_id.id,
                'default_team_id': self.crm_team_id.id,
            },
        }

    def action_sm_view_commissions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Commissions · %s', self.user_id.display_name),
            'res_model': 'sm.commission',
            'view_mode': 'list,form',
            'domain': [('user_id', '=', self.user_id.id)],
            'context': {
                'default_user_id': self.user_id.id,
                'default_team_id': self.crm_team_id.id,
            },
        }
