from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models


class SmOverview(models.AbstractModel):
    """Numbers for Sales Modern's overview, gathered in one client-action call.

    The page uses Odoo's existing sale.order / sale.report models. sale.report
    expresses amounts in the active company's currency, so values from different
    order currencies are never added together as if they were the same currency.
    """

    _name = 'sm.overview'
    _description = 'Sales Overview'

    @api.model
    def get_data(self, days=30):
        Order = self.env['sale.order']
        Report = self.env['sale.report']
        company = self.env.company
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()
        days = max(7, min(int(days or 30), 365))
        since = now - timedelta(days=days)
        month_start = today.replace(day=1)
        next_month = month_start + relativedelta(months=1)
        company_domain = [('company_id', '=', company.id)]
        quote_states = ('draft', 'sent')
        confirmed_states = ('sale', 'done')
        report_confirmed = company_domain + [('state', 'in', confirmed_states)]

        def report_sum(domain, aggregate='price_subtotal:sum'):
            rows = Report._read_group(domain, [], [aggregate])
            return (rows[0][0] or 0.0) if rows else 0.0

        def order_count(domain):
            return Order.search_count(company_domain + domain)

        # The active company's currency is the reporting currency. sale.report has
        # already converted each order line to that currency.
        currency = company.currency_id
        currency_info = {
            'code': currency.name,
            'symbol': currency.symbol,
            'position': currency.position,
            'decimals': currency.decimal_places,
        }

        # ---------------------------------------------------------------- KPIs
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
        old_invoice_domain = to_invoice_domain + [
            ('date_order', '<', now - timedelta(days=30)),
        ]
        idle_quote_domain = [('state', '=', 'draft'), ('create_date', '<', now - timedelta(days=3))]

        won = order_count([
            ('create_date', '>=', since), ('state', 'in', confirmed_states),
        ])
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
        kpis = {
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
        }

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
        overdue_orders = Order.search(
            company_domain + overdue_domain, order='validity_date asc, id desc', limit=5,
        )
        expiring_orders = Order.search(
            company_domain + expiring_domain, order='validity_date asc, id desc', limit=5,
        )
        old_invoice_orders = Order.search(
            company_domain + old_invoice_domain, order='date_order asc, id asc', limit=5,
        )
        idle_quotes = Order.search(
            company_domain + idle_quote_domain, order='create_date asc, id asc', limit=5,
        )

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

        # The report amounts below are net bookings in company currency, consistent
        # for mixed-currency customers, products, recent orders and attention rows.
        amount_order_ids = list({
            order.id for order in recent_orders
        } | {row['id'] for row in attention})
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
                # Reference value is "sale.order,<id>" (or a browsable reference).
                if isinstance(ref, str) and ref.startswith('sale.order,'):
                    order_amounts[int(ref.split(',')[1])] = amount or 0.0
                elif hasattr(ref, 'id') and getattr(ref, '_name', '') == 'sale.order':
                    order_amounts[ref.id] = amount or 0.0

        def recent_row(order):
            state = order.state
            return {
                'id': order.id,
                'name': order.name,
                'partner': order.partner_id.display_name or '',
                'state': state,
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
        for offset in range(5, -1, -1):
            start = month_start - relativedelta(months=offset)
            end = start + relativedelta(months=1)
            amount = report_sum(report_confirmed + [
                ('date', '>=', fields.Datetime.to_datetime(start)),
                ('date', '<', fields.Datetime.to_datetime(end)),
            ])
            months.append({
                'date': fields.Date.to_string(start),
                'amount': amount,
            })

        can_see_teams = self.env.user.has_group('sales_team.group_sale_manager')
        teams = []
        if can_see_teams:
            month_report = report_confirmed + [
                ('date', '>=', fields.Datetime.to_datetime(month_start)),
                ('date', '<', fields.Datetime.to_datetime(next_month)),
            ]
            team_amount_rows = Report._read_group(
                month_report + [('team_id', '!=', False)], ['team_id'], ['price_subtotal:sum'],
                order='price_subtotal:sum desc', limit=8,
            )
            team_order_rows = Order._read_group(
                company_domain + [
                    ('state', 'in', confirmed_states),
                    ('date_order', '>=', fields.Datetime.to_datetime(month_start)),
                    ('date_order', '<', fields.Datetime.to_datetime(next_month)),
                    ('team_id', '!=', False),
                ], ['team_id'], ['__count'],
            )
            team_order_counts = {team.id: count for team, count in team_order_rows if team}
            teams = [
                {
                    'id': team.id,
                    'name': team.display_name,
                    'amount': amount or 0.0,
                    'orders': team_order_counts.get(team.id, 0),
                }
                for team, amount in team_amount_rows if team
            ]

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
            'teams': teams,
            'can_see_teams': can_see_teams,
        }
