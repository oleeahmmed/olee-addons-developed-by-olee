from collections import defaultdict
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

QUOTE_PROBABILITY = {'draft': 25.0, 'sent': 50.0}
OPEN_PICKING_STATES = ('draft', 'waiting', 'confirmed', 'assigned')


class SmOverview(models.AbstractModel):
    """Numbers for Sales Modern's executive dashboard, gathered in one RPC call.

    Covers all 10 core commercial questions in the active company's currency:
    1. Sales booked, 2. Sold vs. collected, 3. Top customers, 4. Top salespersons,
    5. Pending/late deliveries, 6. Customer receivables, 7. Top products,
    8. Gross margin & loss-making orders (when sale_margin is installed),
    9. Next-month forecast + 3-month run-rate, 10. Operational bottlenecks.
    """

    _name = 'sm.overview'
    _description = 'Sales Overview'

    @api.model
    def get_data(self, days=30):
        Order = self.env['sale.order']
        Report = self.env['sale.report']
        user = self.env.user
        company = self.env.company
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()
        days = max(7, min(int(days or 30), 365))
        since = now - timedelta(days=days)
        month_start = today.replace(day=1)
        next_month = month_start + relativedelta(months=1)
        next_month_end = next_month + relativedelta(months=1) - timedelta(days=1)
        six_months_start = month_start - relativedelta(months=5)
        company_domain = [('company_id', '=', company.id)]
        quote_states = ('draft', 'sent')
        confirmed_states = ('sale', 'done')
        report_confirmed = company_domain + [('state', 'in', confirmed_states)]

        can_see_teams = user.has_group('sales_team.group_sale_manager')
        can_see_all_leads = user.has_group('sales_team.group_sale_salesman_all_leads')
        can_see_stock = user.has_group('stock.group_stock_user')
        can_see_accounting = (
            user.has_group('account.group_account_readonly')
            or user.has_group('account.group_account_invoice')
        )
        can_see_all_docs = can_see_teams or can_see_all_leads or can_see_accounting
        can_see_profitability = can_see_teams or can_see_accounting
        has_margin = 'margin' in Order._fields and 'margin' in Report._fields
        has_crm = 'crm.lead' in self.env
        has_reports = 'sale.report.modern' in self.env

        def report_sum(domain, aggregate='price_subtotal:sum'):
            rows = Report._read_group(domain, [], [aggregate])
            return (rows[0][0] or 0.0) if rows else 0.0

        def order_count(domain):
            return Order.search_count(company_domain + domain)

        def to_company(amount, src_currency):
            if not amount or not src_currency or src_currency == company.currency_id:
                return amount or 0.0
            return src_currency._convert(amount, company.currency_id, company, today, round=False)

        currency = company.currency_id
        currency_info = {
            'code': currency.name,
            'symbol': currency.symbol,
            'position': currency.position,
            'decimals': currency.decimal_places,
        }

        # ---------------------------------------------------------------- core KPIs
        open_quotes = order_count([('state', 'in', quote_states)])
        month_orders_domain = [
            ('state', 'in', confirmed_states),
            ('date_order', '>=', fields.Datetime.to_datetime(month_start)),
            ('date_order', '<', fields.Datetime.to_datetime(next_month)),
        ]
        month_orders = order_count(month_orders_domain)
        to_invoice_domain = [
            ('state', 'in', confirmed_states),
            ('invoice_status', '=', 'to invoice'),
        ]
        to_invoice = order_count(to_invoice_domain)
        overdue_domain = [('state', '=', 'sent'), ('validity_date', '<', today)]
        expiring_domain = [
            ('state', '=', 'sent'), ('validity_date', '>=', today),
            ('validity_date', '<=', today + timedelta(days=7)),
        ]
        old_invoice_domain = to_invoice_domain + [('date_order', '<', now - timedelta(days=30))]
        idle_quote_domain = [('state', '=', 'draft'), ('create_date', '<', now - timedelta(days=3))]

        won = order_count([('create_date', '>=', since), ('state', 'in', confirmed_states)])
        lost = order_count([('create_date', '>=', since), ('state', '=', 'cancel')])
        resolved = won + lost
        conversion = round(won * 100.0 / resolved) if resolved else None

        quote_amount = report_sum(company_domain + [('state', 'in', quote_states)])
        invoice_amount = report_sum(
            report_confirmed + [('untaxed_amount_to_invoice', '>', 0)],
            'untaxed_amount_to_invoice:sum',
        )
        revenue_month_domain = report_confirmed + [
            ('date', '>=', fields.Datetime.to_datetime(month_start)),
            ('date', '<', fields.Datetime.to_datetime(next_month)),
        ]
        revenue_month = report_sum(revenue_month_domain)
        revenue_period = report_sum(report_confirmed + [('date', '>=', since)])

        # ---------------------------------------------------------------- Q2: sold vs invoiced vs collected (6 months)
        inv_base = [
            ('company_id', '=', company.id),
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
        ]
        if not can_see_all_docs:
            inv_base.append(('invoice_user_id', '=', user.id))

        invoiced_by_ym = defaultdict(float)
        collected_by_ym = defaultdict(float)
        recent_moves = self.env['account.move'].sudo().search_read(
            inv_base + [('date', '>=', six_months_start), ('date', '<', next_month)],
            ['date', 'payment_state', 'amount_untaxed_signed', 'amount_total_signed', 'amount_residual_signed'],
        )
        for mv in recent_moves:
            d = mv.get('date')
            if not d:
                continue
            ym = d.strftime('%Y-%m') if hasattr(d, 'strftime') else str(d)[:7]
            untaxed = mv.get('amount_untaxed_signed') or 0.0
            invoiced_by_ym[ym] += untaxed
            total = mv.get('amount_total_signed') or 0.0
            if mv.get('payment_state') in ('paid', 'in_payment', 'partial') and total:
                residual = mv.get('amount_residual_signed') or 0.0
                ratio = min(max((total - residual) / total, 0.0), 1.0)
                collected_by_ym[ym] += untaxed * ratio

        cur_ym = month_start.strftime('%Y-%m')
        invoiced_month = invoiced_by_ym.get(cur_ym, 0.0)
        collected_month = collected_by_ym.get(cur_ym, 0.0)
        collection_rate = round(collected_month * 100.0 / invoiced_month) if invoiced_month > 0.005 else None

        # ---------------------------------------------------------------- Q5: pending & late deliveries
        partial_deliveries = order_count([('state', 'in', confirmed_states), ('delivery_status', '=', 'partial')])
        picking_domain = [
            ('company_id', '=', company.id),
            ('location_dest_id.usage', '=', 'customer'),
            ('location_id.usage', '!=', 'customer'),
            ('state', 'in', OPEN_PICKING_STATES),
        ]
        if not (can_see_stock or can_see_all_docs):
            picking_domain.append(('sale_id.user_id', '=', user.id))
        Picking = self.env['stock.picking'].sudo()
        pending_deliveries = Picking.search_count(picking_domain)
        late_deliveries = Picking.search_count(picking_domain + [('scheduled_date', '!=', False), ('scheduled_date', '<', now)])

        # ---------------------------------------------------------------- Q6: customer receivables
        open_moves = self.env['account.move'].sudo().search_read(
            inv_base + [('payment_state', 'in', ('not_paid', 'partial'))],
            ['commercial_partner_id', 'move_type', 'invoice_date_due', 'amount_residual_signed'],
        )
        receivable_total = 0.0
        overdue_receivable = 0.0
        overdue_invoice_count = 0
        recv_by_partner = {}
        for mv in open_moves:
            due = mv.get('amount_residual_signed') or 0.0
            if abs(due) <= 0.005:
                continue
            receivable_total += due
            due_date = mv.get('invoice_date_due')
            is_overdue = mv.get('move_type') == 'out_invoice' and bool(due_date) and due_date < today
            if is_overdue:
                overdue_receivable += due
                overdue_invoice_count += 1
            partner = mv.get('commercial_partner_id')
            if partner:
                pid, pname = (partner[0], partner[1]) if isinstance(partner, (list, tuple)) else (partner, '')
                entry = recv_by_partner.setdefault(pid, {'id': pid, 'name': pname, 'amount': 0.0, 'overdue': 0.0})
                entry['amount'] += due
                if is_overdue:
                    entry['overdue'] += due
        receivables = sorted(
            [r for r in recv_by_partner.values() if r['amount'] > 0.005],
            key=lambda r: (-r['amount'], r['name']),
        )[:6]

        # ---------------------------------------------------------------- Q8: profitability (optional sale_margin)
        margin_month = 0.0
        margin_pct = None
        loss_orders_count = 0
        loss_orders = []
        if has_margin and can_see_profitability:
            margin_month = report_sum(revenue_month_domain, 'margin:sum')
            margin_pct = round(margin_month * 100.0 / revenue_month, 1) if revenue_month else None
            loss_dom = company_domain + [
                ('state', 'in', confirmed_states),
                ('date_order', '>=', since),
                ('margin', '<', -0.005),
            ]
            loss_orders_count = Order.search_count(loss_dom)
            for order in Order.search(loss_dom, order='margin asc, id asc', limit=5):
                rev = to_company(order.amount_untaxed, order.currency_id)
                mgn = to_company(order.margin, order.currency_id)
                loss_orders.append({
                    'id': order.id,
                    'name': order.name,
                    'partner': order.partner_id.display_name or '',
                    'revenue': rev,
                    'margin': mgn,
                    'margin_pct': round(mgn * 100.0 / rev, 1) if rev else 0.0,
                })

        # ---------------------------------------------------------------- Q9: next-month weighted forecast
        forecast_raw = 0.0
        forecast_next_month = 0.0
        included_lead_ids = set()
        if has_crm and self.env['crm.lead'].has_access('read'):
            open_leads = self.env['crm.lead'].search([
                ('type', '=', 'opportunity'),
                ('active', '=', True),
                ('won_status', '=', 'pending'),
                '|', ('company_id', '=', False), ('company_id', '=', company.id),
            ])
            for lead in open_leads:
                included_lead_ids.add(lead.id)
                if lead.date_deadline and next_month <= lead.date_deadline <= next_month_end:
                    exp = lead.expected_revenue or 0.0
                    prob = min(max(lead.probability or 0.0, 0.0), 100.0)
                    forecast_raw += exp
                    forecast_next_month += exp * prob / 100.0

        has_opp_field = 'opportunity_id' in Order._fields
        for quote in Order.search(company_domain + [('state', 'in', quote_states)]):
            if has_opp_field and quote.opportunity_id and quote.opportunity_id.id in included_lead_ids:
                continue
            exp_date = quote.validity_date or (fields.Date.to_date(quote.commitment_date) if quote.commitment_date else None)
            if exp_date and next_month <= exp_date <= next_month_end:
                exp = to_company(quote.amount_untaxed, quote.currency_id)
                prob = QUOTE_PROBABILITY.get(quote.state, 25.0)
                forecast_raw += exp
                forecast_next_month += exp * prob / 100.0

        # ---------------------------------------------------------------- Q10: bottlenecks
        pending_approvals = order_count([('sm_approval_state', '=', 'pending'), ('state', 'in', quote_states)]) if 'sm_approval_state' in Order._fields else 0
        credit_hold_count = (
            self.env['res.partner'].sudo().search_count([
                ('parent_id', '=', False),
                ('sm_credit_hold', '=', True),
                ('company_id', 'in', [False, company.id]),
            ])
            if (can_see_teams or can_see_accounting) and 'sm_credit_hold' in self.env['res.partner']._fields
            else 0
        )
        open_complaints = (
            self.env['sm.customer.complaint'].search_count(company_domain + [('state', 'in', ('new', 'investigating'))])
            if 'sm.customer.complaint' in self.env and self.env['sm.customer.complaint'].has_access('read')
            else 0
        )
        targets_behind = 0
        if 'sm.sales.target' in self.env and self.env['sm.sales.target'].has_access('read'):
            cur_targets = self.env['sm.sales.target'].search(company_domain + [
                ('active', '=', True),
                ('state', '=', 'active'),
                ('date_from', '<=', today),
                ('date_to', '>=', today),
            ])
            targets_behind = sum(1 for t in cur_targets if t.progress_status == 'behind')

        # ------------------------------------------------------------ sales flow
        state_counts = dict(Order._read_group(
            company_domain + [('state', 'in', quote_states + confirmed_states)],
            ['state'], ['__count'],
        ))
        state_amounts = dict(Report._read_group(
            company_domain + [('state', 'in', quote_states + confirmed_states)],
            ['state'], ['price_subtotal:sum'],
        ))
        draft_count = state_counts.get('draft', 0)
        sent_count = state_counts.get('sent', 0)
        confirmed_count = state_counts.get('sale', 0) + state_counts.get('done', 0)
        stages = [
            {
                'key': 'draft', 'label': 'Quotation', 'short': 'Draft',
                'icon': 'fa-file-text-o', 'open': draft_count,
                'amount': state_amounts.get('draft') or 0.0,
            },
            {
                'key': 'sent', 'label': 'Sent to customer', 'short': 'Awaiting reply',
                'icon': 'fa-paper-plane-o', 'open': sent_count,
                'amount': state_amounts.get('sent') or 0.0,
            },
            {
                'key': 'sale', 'label': 'Sales orders', 'short': 'Confirmed',
                'icon': 'fa-shopping-cart', 'open': confirmed_count,
                'amount': (state_amounts.get('sale') or 0.0) + (state_amounts.get('done') or 0.0),
            },
            {
                'key': 'to_invoice', 'label': 'To invoice', 'short': 'Ready to bill',
                'icon': 'fa-file-text', 'open': to_invoice,
                'amount': invoice_amount,
            },
        ]
        max_stage = max([1] + [stage['open'] for stage in stages])
        for stage in stages:
            stage['width'] = round(stage['open'] * 100.0 / max_stage)
            stage['tone'] = 'progress' if stage['open'] else 'todo'

        # --------------------------------------------------------- recent orders
        recent_orders = Order.search(
            company_domain + [('state', 'in', quote_states + confirmed_states)],
            order='date_order desc, id desc', limit=8,
        )
        # --------------------------------------------------------------- attention
        overdue_orders = Order.search(company_domain + overdue_domain, order='validity_date asc, id desc', limit=5)
        expiring_orders = Order.search(company_domain + expiring_domain, order='validity_date asc, id desc', limit=5)
        old_invoice_orders = Order.search(company_domain + old_invoice_domain, order='date_order asc, id asc', limit=5)
        idle_quotes = Order.search(company_domain + idle_quote_domain, order='create_date asc, id asc', limit=5)

        def attention_row(order, kind):
            if kind == 'overdue':
                due = order.validity_date
                age = (today - due).days if due else 0
            elif kind == 'expiring':
                due = order.validity_date
                age = (due - today).days if due else 0
            elif kind == 'to_invoice':
                due = False
                order_date = fields.Date.to_date(order.date_order) if order.date_order else today
                age = (today - order_date).days
            else:
                due = False
                created = fields.Date.to_date(order.create_date) if order.create_date else today
                age = (today - created).days
            return {
                'id': order.id,
                'name': order.name,
                'partner': order.partner_id.display_name or '',
                'kind': kind,
                'days': max(age, 0),
                'date': fields.Date.to_string(due) if due else False,
                'amount': 0.0,
            }

        attention = (
            [attention_row(order, 'overdue') for order in overdue_orders]
            + [attention_row(order, 'to_invoice') for order in old_invoice_orders]
            + [attention_row(order, 'expiring') for order in expiring_orders]
            + [attention_row(order, 'idle') for order in idle_quotes]
        )
        attention_priority = {'overdue': 0, 'to_invoice': 1, 'expiring': 2, 'idle': 3}
        attention.sort(key=lambda row: (
            attention_priority[row['kind']],
            row['days'] if row['kind'] == 'expiring' else -row['days'],
        ))
        attention = attention[:8]

        amount_order_ids = list({order.id for order in recent_orders} | {row['id'] for row in attention})
        order_amounts = {}
        if amount_order_ids:
            order_refs = [f'sale.order,{oid}' for oid in amount_order_ids]
            amount_rows = Report._read_group(
                company_domain + [('order_reference', 'in', order_refs)],
                ['order_reference'], ['price_subtotal:sum'],
            )
            for ref, amount in amount_rows:
                if not ref:
                    continue
                if isinstance(ref, str) and ref.startswith('sale.order,'):
                    order_amounts[int(ref.split(',')[1])] = amount or 0.0
                elif hasattr(ref, 'id') and getattr(ref, '_name', '') == 'sale.order':
                    order_amounts[ref.id] = amount or 0.0

        def recent_row(order):
            return {
                'id': order.id,
                'name': order.name,
                'partner': order.partner_id.display_name or '',
                'state': order.state,
                'amount': order_amounts.get(order.id, 0.0),
                'date': fields.Date.to_string(order.date_order) if order.date_order else False,
            }

        for row in attention:
            row['amount'] = order_amounts.get(row['id'], 0.0)

        # ---------------------------------------------------------- sales analysis
        period_report = report_confirmed + [('date', '>=', since)]
        product_rows = Report._read_group(
            period_report, ['product_id'], ['price_subtotal:sum'],
            order='price_subtotal:sum desc', limit=8,
        )
        products = [
            {'id': product.id, 'name': product.display_name, 'amount': amount or 0.0}
            for product, amount in product_rows if product
        ]
        customer_rows = Report._read_group(
            period_report, ['partner_id'], ['price_subtotal:sum'],
            order='price_subtotal:sum desc', limit=8,
        )
        customers = [
            {'id': partner.id, 'name': partner.display_name, 'amount': amount or 0.0}
            for partner, amount in customer_rows if partner
        ]

        months = []
        cashflow = []
        for offset in range(5, -1, -1):
            start = month_start - relativedelta(months=offset)
            end = start + relativedelta(months=1)
            ym = start.strftime('%Y-%m')
            amount = report_sum(report_confirmed + [
                ('date', '>=', fields.Datetime.to_datetime(start)),
                ('date', '<', fields.Datetime.to_datetime(end)),
            ])
            date_str = fields.Date.to_string(start)
            months.append({'date': date_str, 'amount': amount})
            cashflow.append({
                'date': date_str,
                'sold': amount,
                'invoiced': invoiced_by_ym.get(ym, 0.0),
                'collected': collected_by_ym.get(ym, 0.0),
            })

        # 3-month completed average run-rate baseline for next-month forecast.
        avg_monthly_3m = sum(m['amount'] for m in months[-4:-1]) / 3.0 if len(months) >= 4 else 0.0

        # ---------------------------------------------------------- Q4: teams & salespersons (manager-only)
        teams = []
        salespersons = []
        if can_see_teams:
            month_report = revenue_month_domain
            team_amount_rows = Report._read_group(
                month_report + [('team_id', '!=', False)], ['team_id'], ['price_subtotal:sum'],
                order='price_subtotal:sum desc', limit=8,
            )
            team_order_counts = {
                team.id: count for team, count in Order._read_group(
                    company_domain + month_orders_domain + [('team_id', '!=', False)],
                    ['team_id'], ['__count'],
                ) if team
            }
            teams = [
                {
                    'id': team.id,
                    'name': team.display_name,
                    'amount': amount or 0.0,
                    'orders': team_order_counts.get(team.id, 0),
                }
                for team, amount in team_amount_rows if team
            ]

            user_amount_rows = Report._read_group(
                month_report + [('user_id', '!=', False)], ['user_id'], ['price_subtotal:sum'],
                order='price_subtotal:sum desc', limit=8,
            )
            user_order_counts = {
                u.id: count for u, count in Order._read_group(
                    company_domain + month_orders_domain + [('user_id', '!=', False)],
                    ['user_id'], ['__count'],
                ) if u
            }
            target_pct_by_user = {}
            if 'sm.sales.target' in self.env and user_amount_rows:
                uids = [u.id for u, _ in user_amount_rows if u]
                u_targets = self.env['sm.sales.target'].search([
                    ('active', '=', True),
                    ('state', '=', 'active'),
                    ('company_id', '=', company.id),
                    ('target_scope', '=', 'user'),
                    ('user_id', 'in', uids),
                    ('date_from', '<=', today),
                    ('date_to', '>=', today),
                ])
                for t in sorted(u_targets, key=lambda r: ((r.date_to - r.date_from).days, r.id)):
                    if t.user_id.id not in target_pct_by_user:
                        target_pct_by_user[t.user_id.id] = round(t.achievement_pct or 0.0)
            salespersons = [
                {
                    'id': u.id,
                    'name': u.display_name,
                    'amount': amount or 0.0,
                    'orders': user_order_counts.get(u.id, 0),
                    'target_pct': target_pct_by_user.get(u.id),
                }
                for u, amount in user_amount_rows if u
            ]

        kpis = {
            # Existing keys (preserved for compatibility)
            'quotations_open': open_quotes,
            'quotations_amount': quote_amount,
            'orders_month': month_orders,
            'revenue_month': revenue_month,
            'to_invoice': to_invoice,
            'to_invoice_amount': invoice_amount,
            'conversion': conversion,
            'resolved': resolved,
            'won': won,
            'lost': lost,
            'overdue': order_count(overdue_domain),
            'expiring': order_count(expiring_domain),
            'to_invoice_old': order_count(old_invoice_domain),
            'draft_idle': order_count(idle_quote_domain),
            # Phase 4 executive KPIs
            'revenue_period': revenue_period,
            'invoiced_month': invoiced_month,
            'collected_month': collected_month,
            'collection_rate': collection_rate,
            'pending_deliveries': pending_deliveries,
            'late_deliveries': late_deliveries,
            'partial_deliveries': partial_deliveries,
            'receivable_total': receivable_total,
            'overdue_receivable': overdue_receivable,
            'overdue_invoice_count': overdue_invoice_count,
            'margin_month': margin_month,
            'margin_pct': margin_pct,
            'loss_orders_count': loss_orders_count,
            'forecast_next_month': forecast_next_month,
            'forecast_raw': forecast_raw,
            'avg_monthly_3m': avg_monthly_3m,
            'pending_approvals': pending_approvals,
            'credit_hold_count': credit_hold_count,
            'open_complaints': open_complaints,
            'targets_behind': targets_behind,
        }

        return {
            'company': company.display_name,
            'currency': currency_info,
            'kpis': kpis,
            'stages': stages,
            'orders': [recent_row(order) for order in recent_orders],
            'attention': attention,
            'products': products,
            'customers': customers,
            'months': months,
            'cashflow': cashflow,
            'teams': teams,
            'salespersons': salespersons,
            'receivables': receivables,
            'loss_orders': loss_orders,
            'can_see_teams': can_see_teams,
            'flags': {
                'can_see_stock': can_see_stock,
                'can_see_accounting': can_see_accounting,
                'can_see_profitability': can_see_profitability,
                'has_margin': has_margin,
                'has_crm': has_crm,
                'has_reports': has_reports,
            },
        }
