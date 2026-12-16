from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

KINDS = (
    'order',
    'delivery',
    'return',
    'invoice',
    'performance',
    'profitability',
    'outstanding',
    'forecast',
)
MODES = ('details', 'summary')
GROUPS = ('partner', 'user', 'team', 'product', 'categ', 'warehouse', 'order', 'month', 'day')
# Model of a group's records: a summary row of these groups opens the record.
GROUP_MODELS = {'partner': 'res.partner', 'product': 'product.product', 'order': 'sale.order'}
ORDER_STATES = {
    'sale': ('sale',),
    'quotation': ('draft', 'sent'),
    'all': ('draft', 'sent', 'sale'),
    'cancel': ('cancel',),
}
INVOICE_STATES = {'posted': ('posted',), 'draft': ('draft',), 'all': ('draft', 'posted')}
PROFIT_GROUPS = (
    'sales_team.group_sale_manager',
    'account.group_account_readonly',
    'account.group_account_invoice',
)
ALL_DOCS_GROUPS = (
    'sales_team.group_sale_salesman_all_leads',
    'sales_team.group_sale_manager',
    'account.group_account_readonly',
    'account.group_account_invoice',
)
QUOTE_PROBABILITY = {'draft': 25.0, 'sent': 50.0}
STATUS_TONES = {
    # sale.order state
    'draft': 'info', 'sent': 'info', 'sale': 'success', 'cancel': 'muted',
    # account.move payment_state
    'not_paid': 'danger', 'partial': 'warning', 'in_payment': 'info', 'paid': 'success',
    'reversed': 'muted', 'blocked': 'muted', 'invoicing_legacy': 'muted',
}


class SaleReportModern(models.AbstractModel):
    """Sales reports of Sales Modern: orders, deliveries, returns, invoices, performance,
    profitability (via sale_margin), outstanding receivables (with AR ageing), and
    weighted sales forecast (open quotations + optional CRM opportunities).

    One entry point, get_report(kind, mode, filters), shared by the OWL report page and
    the Excel export controller. Amounts are expressed in the active company's currency.
    Order-based reports start from visible sale.order.line records (record rules apply);
    profitability is restricted to Sales Managers and Accounting users; outstanding
    invoices respect own-document vs all-document/accounting visibility.
    """
    _name = 'sale.report.modern'
    _description = 'Sales Reports (Modern)'

    # ------------------------------------------------------------------ entry point

    def _can_see_profitability(self):
        return self.env.su or any(self.env.user.has_group(g) for g in PROFIT_GROUPS)

    def _can_see_all_docs(self):
        return self.env.su or any(self.env.user.has_group(g) for g in ALL_DOCS_GROUPS)

    @api.model
    def get_report(self, kind, mode='details', filters=None):
        if kind not in KINDS or mode not in MODES:
            raise UserError(self.env._('Unknown report.'))
        if kind == 'profitability' and not self._can_see_profitability():
            raise AccessError(self.env._('Only Sales Managers or Accounting users may view Sales Profitability.'))
        filters = dict(filters or {})
        group_by = filters.get('group_by') or 'partner'
        if group_by not in GROUPS:
            group_by = 'partner'
        columns, rows = getattr(self, f'_{kind}_details')(filters)
        counts = {}
        if mode == 'summary':
            columns, rows, counts = self._summarise(kind, rows, group_by, filters)
        totals = self._totals(kind, mode, columns, rows, counts)
        currency = self.env.company.currency_id
        for row in rows:
            row.pop('_dims', None)
            row.pop('_keys', None)
            row.pop('_buckets', None)
        return {
            'kind': kind,
            'mode': mode,
            'group_by': group_by,
            'title': self._title(kind, mode, group_by),
            'columns': columns,
            'rows': rows,
            'totals': totals,
            'count': len(rows),
            'period': self._period_label(filters),
            'company': self.env.company.name,
            'currency': {
                'name': currency.name,
                'symbol': currency.symbol,
                'position': currency.position,
                'digits': currency.decimal_places,
            },
            'generated': fields.Datetime.to_string(fields.Datetime.context_timestamp(self, fields.Datetime.now())),
        }

    @api.model
    def get_options(self):
        """Labels of the page's choices, translated."""
        _ = self.env._
        can_profit = self._can_see_profitability()
        kinds = [
            {'key': 'order', 'label': _('Orders & Sales'), 'icon': 'fa-shopping-cart'},
            {'key': 'performance', 'label': _('Performance'), 'icon': 'fa-trophy'},
            {'key': 'delivery', 'label': _('Deliveries'), 'icon': 'fa-truck'},
            {'key': 'return', 'label': _('Returns'), 'icon': 'fa-undo'},
            {'key': 'invoice', 'label': _('Invoices'), 'icon': 'fa-file-text-o'},
            {'key': 'outstanding', 'label': _('Outstanding'), 'icon': 'fa-clock-o'},
            {'key': 'forecast', 'label': _('Forecast'), 'icon': 'fa-line-chart'},
        ]
        if can_profit:
            kinds.insert(5, {'key': 'profitability', 'label': _('Profitability'), 'icon': 'fa-balance-scale'})
        return {
            'kinds': kinds,
            'can_see_profitability': can_profit,
            'groups': [{'key': key, 'label': self._group_label(key)} for key in GROUPS],
            'order_states': [
                {'key': 'sale', 'label': _('Confirmed orders')},
                {'key': 'quotation', 'label': _('Quotations')},
                {'key': 'all', 'label': _('Quotations and orders')},
                {'key': 'cancel', 'label': _('Cancelled')},
            ],
            'invoice_states': [
                {'key': 'posted', 'label': _('Posted')},
                {'key': 'draft', 'label': _('Draft')},
                {'key': 'all', 'label': _('Draft and posted')},
            ],
            'multi_warehouse': self.env['stock.warehouse'].search_count([]) > 1,
            'multi_team': self.env['crm.team'].search_count([]) > 1,
        }

    # ------------------------------------------------------------------ helpers

    def _title(self, kind, mode, group_by):
        _ = self.env._
        if kind == 'order' and mode == 'summary':
            if group_by == 'month':
                return _('Sales Analysis: by month')
            if group_by == 'partner':
                return _('Customer Analysis')
            if group_by == 'product':
                return _('Product Analysis')
        if kind == 'performance' and mode == 'summary':
            if group_by == 'user':
                return _('Salesperson Performance')
            if group_by == 'team':
                return _('Sales Team Performance')
        names = {
            'order': _('Order Analysis'),
            'delivery': _('Delivery Analysis'),
            'return': _('Returns'),
            'invoice': _('Invoices'),
            'performance': _('Sales Performance'),
            'profitability': _('Sales Profitability'),
            'outstanding': _('Outstanding Sales'),
            'forecast': _('Sales Forecast'),
        }
        if mode == 'details':
            return _('%s: details', names[kind])
        return _('%(report)s: summary by %(group)s', report=names[kind], group=self._group_label(group_by).lower())

    def _group_label(self, key):
        _ = self.env._
        return {
            'partner': _('Customer'), 'user': _('Salesperson'), 'team': _('Sales Team'),
            'product': _('Product'), 'categ': _('Product Category'), 'warehouse': _('Warehouse'),
            'order': _('Sales Order'), 'month': _('Month'), 'day': _('Day'),
        }[key]

    def _period_label(self, filters):
        _ = self.env._
        start, end = filters.get('date_from'), filters.get('date_to')
        fmt = lambda d: fields.Date.to_date(d).strftime('%d %b %Y')  # noqa: E731
        if start and end:
            return _('%(start)s to %(end)s', start=fmt(start), end=fmt(end))
        if start:
            return _('From %s', fmt(start))
        if end:
            return _('Until %s', fmt(end))
        return _('All dates')

    def _filter_ids(self, filters, key):
        return [int(i) for i in (filters.get(key) or []) if i]

    def _datetime_domain(self, field, filters):
        """Bounds of a datetime field: the days are the user's days (their time zone)."""
        tz = pytz.timezone(self.env.user.tz or self.env.context.get('tz') or 'UTC')

        def utc(day):
            return tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)

        domain = []
        if filters.get('date_from'):
            domain.append((field, '>=', utc(fields.Date.to_date(filters['date_from']))))
        if filters.get('date_to'):
            domain.append((field, '<', utc(fields.Date.to_date(filters['date_to']) + timedelta(days=1))))
        return domain

    def _date_domain(self, field, filters):
        domain = []
        if filters.get('date_from'):
            domain.append((field, '>=', filters['date_from']))
        if filters.get('date_to'):
            domain.append((field, '<=', filters['date_to']))
        return domain

    def _local_date(self, value):
        if not value:
            return False
        if isinstance(value, datetime):
            return fields.Datetime.context_timestamp(self, value).date()
        return value

    def _line_domain(self, filters, force_states=None):
        """Sales order lines in the report, whatever the dates (each report filters its own date)."""
        states = force_states or ORDER_STATES.get(filters.get('order_state') or 'sale', ORDER_STATES['sale'])
        domain = [('display_type', '=', False), ('order_id.state', 'in', states)]
        if partners := self._filter_ids(filters, 'partner_ids'):
            domain.append(('order_id.partner_id', 'child_of', partners))
        if users := self._filter_ids(filters, 'user_ids'):
            domain.append(('order_id.user_id', 'in', users))
        if teams := self._filter_ids(filters, 'team_ids'):
            domain.append(('order_id.team_id', 'in', teams))
        if products := self._filter_ids(filters, 'product_ids'):
            domain.append(('product_id', 'in', products))
        if categories := self._filter_ids(filters, 'categ_ids'):
            domain.append(('product_id.categ_id', 'child_of', categories))
        if warehouses := self._filter_ids(filters, 'warehouse_ids'):
            domain.append(('order_id.warehouse_id', 'in', warehouses))
        if orders := self._filter_ids(filters, 'order_ids'):
            domain.append(('order_id', 'in', orders))
        return domain

    def _visible_lines(self, filters, force_states=None):
        """Query of the sales order lines the user may read (record rules applied)."""
        return self.env['sale.order.line']._search(self._line_domain(filters, force_states=force_states))

    def _to_company(self, amount, currency, date, company=None):
        company_currency = self.env.company.currency_id
        if not amount or not currency or currency == company_currency:
            return amount or 0.0
        date = date or fields.Date.context_today(self)
        company = company or self.env.company
        cache = self.env.cr.cache.setdefault('sale_report_modern.rates', {})
        key = (currency.id, company_currency.id, company.id, date)
        if key not in cache:
            cache[key] = currency._convert(1.0, company_currency, company, date, round=False)
        return amount * cache[key]

    def _dims(self, order, product, partner, day, user=None, team=None):
        _ = self.env._
        partner = partner.commercial_partner_id if partner else self.env['res.partner']
        user = (order.user_id if order else self.env['res.users']) if user is None else user
        team = (order.team_id if order else self.env['crm.team']) if team is None else team
        warehouse = order.warehouse_id if order else self.env['stock.warehouse']
        categ = product.categ_id if product else self.env['product.category']
        return {
            'partner': (partner.id or 0, partner.display_name or _('No customer')),
            'user': (user.id or 0, user.name or _('No salesperson')),
            'team': (team.id or 0, team.name or _('No sales team')),
            'product': (product.id or 0, product.display_name or _('No product')),
            'categ': (categ.id or 0, categ.complete_name or _('No category')),
            'warehouse': (warehouse.id or 0, warehouse.name or _('No warehouse')),
            'order': (order.id or 0, order.name or _('No order')),
            'month': (day.strftime('%Y-%m') if day else '', day.strftime('%B %Y') if day else _('No date')),
            'day': (day.isoformat() if day else '', day.strftime('%d %b %Y') if day else _('No date')),
        }

    def _selection_label(self, record, field, value):
        return dict(record._fields[field]._description_selection(self.env)).get(value, value or '')

    def _col(self, key, label, kind='text', total=False, width=None):
        col = {'key': key, 'label': label, 'type': kind, 'total': total}
        if width:
            col['width'] = width
        return col

    def _margin_badge(self, margin):
        _ = self.env._
        if margin < -0.005:
            return _('Loss'), 'danger'
        if margin > 0.005:
            return _('Profit'), 'success'
        return _('Break-even'), 'muted'

    # ------------------------------------------------------------------ sales orders

    def _order_details(self, filters):
        _ = self.env._
        domain = self._line_domain(filters) + self._datetime_domain('order_id.date_order', filters)
        lines = self.env['sale.order.line'].search(domain, order='order_id, sequence, id')
        columns = [
            self._col('date', _('Order Date'), 'date'),
            self._col('order', _('Order'), 'link'),
            self._col('partner', _('Customer')),
            self._col('user', _('Salesperson')),
            self._col('product', _('Product')),
            self._col('qty', _('Ordered'), 'qty', True),
            self._col('delivered', _('Delivered'), 'qty', True),
            self._col('invoiced', _('Invoiced'), 'qty', True),
            self._col('uom', _('Unit')),
            self._col('price_unit', _('Unit Price'), 'money'),
            self._col('discount', _('Disc. %'), 'percent'),
            self._col('untaxed', _('Untaxed'), 'money', True),
            self._col('tax', _('Tax'), 'money', True),
            self._col('total', _('Total'), 'money', True),
            self._col('status', _('Status'), 'badge'),
        ]
        rows = []
        for line in lines:
            order = line.order_id
            day = self._local_date(order.date_order)
            convert = lambda amount: self._to_company(amount, order.currency_id, day, order.company_id)  # noqa: E731
            untaxed, total = convert(line.price_subtotal), convert(line.price_total)
            rows.append({
                'date': day and day.isoformat(),
                'order': order.name, 'order_link': ['sale.order', order.id],
                'partner': order.partner_id.display_name,
                'user': order.user_id.name or '',
                'product': line.product_id.display_name or line.name,
                'qty': line.product_uom_qty,
                'delivered': line.qty_delivered,
                'invoiced': line.qty_invoiced,
                'uom': line.product_uom_id.name or '',
                'price_unit': convert(line.price_unit),
                'discount': line.discount,
                'untaxed': untaxed,
                'tax': total - untaxed,
                'total': total,
                'status': self._selection_label(order, 'state', order.state),
                'status_tone': STATUS_TONES.get(order.state, 'muted'),
                '_dims': self._dims(order, line.product_id, order.partner_id, day),
                '_keys': {'orders': order.id, 'customers': order.partner_id.commercial_partner_id.id},
            })
        return columns, rows

    # ------------------------------------------------------------------ performance (sold vs invoiced vs collected vs target)

    def _performance_details(self, filters):
        _ = self.env._
        domain = self._line_domain(filters, force_states=('sale',)) + self._datetime_domain('order_id.date_order', filters)
        lines = self.env['sale.order.line'].search(domain, order='order_id, id')
        sold_by_order = defaultdict(float)
        orders_map = {}
        for line in lines:
            order = line.order_id
            orders_map[order.id] = order
            day = self._local_date(order.date_order)
            sold_by_order[order.id] += self._to_company(line.price_subtotal, order.currency_id, day, order.company_id)

        invoiced_by_order = defaultdict(float)
        collected_by_order = defaultdict(float)
        if lines:
            amls = self.env['account.move.line'].sudo().search([
                ('sale_line_ids', 'in', lines.ids),
                ('move_id.move_type', 'in', ('out_invoice', 'out_refund')),
                ('display_type', '=', 'product'),
                ('parent_state', '=', 'posted'),
            ])
            for aml in amls:
                move = aml.move_id
                sign = -1 if move.move_type == 'out_refund' else 1
                day = move.invoice_date or move.date
                untaxed = -aml.balance if aml.company_id == self.env.company else sign * self._to_company(
                    aml.price_subtotal, aml.currency_id, day, aml.company_id)
                paid_share = 0.0
                if move.amount_total:
                    paid_share = min(max((move.amount_total - move.amount_residual) / move.amount_total, 0.0), 1.0)
                linked_orders = aml.sale_line_ids.mapped('order_id')
                split = len(linked_orders) or 1
                for order in linked_orders:
                    if order.id in orders_map:
                        invoiced_by_order[order.id] += untaxed / split
                        collected_by_order[order.id] += (untaxed * paid_share) / split

        columns = [
            self._col('date', _('Order Date'), 'date'),
            self._col('order', _('Order'), 'link'),
            self._col('partner', _('Customer')),
            self._col('user', _('Salesperson')),
            self._col('team', _('Sales Team')),
            self._col('sold', _('Sold (Net)'), 'money', True),
            self._col('invoiced_amt', _('Invoiced (Net)'), 'money', True),
            self._col('collected', _('Collected (Net)'), 'money', True),
            self._col('uncollected', _('Uncollected'), 'money', True),
            self._col('collection_pct', _('Collected %'), 'rate'),
            self._col('status', _('Invoicing'), 'badge'),
        ]
        inv_tones = {'invoiced': 'success', 'to invoice': 'warning', 'no': 'muted', 'upselling': 'info'}
        empty_product = self.env['product.product']
        rows = []
        for oid in sorted(orders_map, key=lambda i: (orders_map[i].date_order or datetime.min, i), reverse=True):
            order = orders_map[oid]
            day = self._local_date(order.date_order)
            sold = sold_by_order[oid]
            inv = invoiced_by_order.get(oid, 0.0)
            coll = collected_by_order.get(oid, 0.0)
            coll_pct = (coll / inv * 100.0) if inv > 0.005 else 0.0
            inv_status = order.invoice_status or 'no'
            rows.append({
                'date': day and day.isoformat(),
                'order': order.name, 'order_link': ['sale.order', order.id],
                'partner': order.partner_id.display_name,
                'user': order.user_id.name or '',
                'team': order.team_id.name or '',
                'sold': sold,
                'invoiced_amt': inv,
                'collected': coll,
                'uncollected': inv - coll,
                'collection_pct': coll_pct,
                'status': self._selection_label(order, 'invoice_status', inv_status),
                'status_tone': inv_tones.get(inv_status, 'muted'),
                '_dims': self._dims(order, empty_product, order.partner_id, day),
                '_keys': {'orders': order.id, 'customers': order.partner_id.commercial_partner_id.id},
            })
        return columns, rows

    def _targets_for_groups(self, group_by, filters):
        """Return {owner_id: target_amount} from sm.sales.target overlapping the filter period."""
        if group_by not in ('user', 'team') or 'sm.sales.target' not in self.env:
            return {}
        today = fields.Date.context_today(self)
        date_from = fields.Date.to_date(filters['date_from']) if filters.get('date_from') else today.replace(day=1)
        date_to = fields.Date.to_date(filters['date_to']) if filters.get('date_to') else today
        domain = [
            ('active', '=', True),
            ('state', 'in', ('active', 'closed')),
            ('company_id', '=', self.env.company.id),
            ('target_scope', '=', group_by),
            ('date_from', '<=', date_to),
            ('date_to', '>=', date_from),
        ]
        if not self._can_see_all_docs():
            if group_by == 'user':
                domain.append(('user_id', '=', self.env.user.id))
            else:
                domain.append(('team_id.user_id', '=', self.env.user.id))
        targets = self.env['sm.sales.target'].sudo().search(domain)
        # Prefer shortest span per owner to avoid adding overlapping monthly + yearly targets.
        by_owner = {}
        for t in sorted(targets, key=lambda r: ((r.date_to - r.date_from).days, r.id)):
            oid = t.user_id.id if group_by == 'user' else t.team_id.id
            if oid and oid not in by_owner:
                by_owner[oid] = t.target_amount or 0.0
        return by_owner

    # ------------------------------------------------------------------ profitability (sale_margin)

    def _profitability_details(self, filters):
        _ = self.env._
        domain = self._line_domain(filters) + self._datetime_domain('order_id.date_order', filters)
        lines = self.env['sale.order.line'].search(domain, order='order_id, sequence, id')
        columns = [
            self._col('date', _('Order Date'), 'date'),
            self._col('order', _('Order'), 'link'),
            self._col('partner', _('Customer')),
            self._col('user', _('Salesperson')),
            self._col('product', _('Product')),
            self._col('qty', _('Qty'), 'qty', True),
            self._col('uom', _('Unit')),
            self._col('untaxed', _('Revenue (Net)'), 'money', True),
            self._col('cost', _('Cost'), 'money', True),
            self._col('margin', _('Margin'), 'money', True),
            self._col('margin_pct', _('Margin %'), 'rate'),
            self._col('status', _('Result'), 'badge'),
        ]
        rows = []
        for line in lines:
            order = line.order_id
            day = self._local_date(order.date_order)
            convert = lambda amount: self._to_company(amount, order.currency_id, day, order.company_id)  # noqa: E731
            untaxed = convert(line.price_subtotal)
            margin = convert(line.margin)
            cost = untaxed - margin
            margin_pct = (margin / untaxed * 100.0) if untaxed else 0.0
            label, tone = self._margin_badge(margin)
            rows.append({
                'date': day and day.isoformat(),
                'order': order.name, 'order_link': ['sale.order', order.id],
                'partner': order.partner_id.display_name,
                'user': order.user_id.name or '',
                'product': line.product_id.display_name or line.name,
                'qty': line.product_uom_qty,
                'uom': line.product_uom_id.name or '',
                'untaxed': untaxed,
                'cost': cost,
                'margin': margin,
                'margin_pct': margin_pct,
                'status': label,
                'status_tone': tone,
                '_dims': self._dims(order, line.product_id, order.partner_id, day),
                '_keys': {'orders': order.id},
            })
        return columns, rows

    # ------------------------------------------------------------------ deliveries & returns

    def _move_details(self, filters, kind):
        _ = self.env._
        domain = [
            ('sale_line_id', 'in', self._visible_lines(filters)),
            ('state', '=', 'done'),
        ] + self._datetime_domain('date', filters)
        if kind == 'delivery':
            domain += [('location_dest_id.usage', '=', 'customer'), ('location_id.usage', '!=', 'customer')]
        else:
            domain += [('location_id.usage', '=', 'customer'), ('location_dest_id.usage', '!=', 'customer')]
        moves = self.env['stock.move'].sudo().search(domain, order='date, id')
        doc_label = _('Delivery') if kind == 'delivery' else _('Return')
        columns = [
            self._col('date', _('Date'), 'date'),
            self._col('picking', doc_label, 'link'),
        ]
        if kind == 'return':
            columns.append(self._col('returned_from', _('Returned From')))
        columns += [
            self._col('order', _('Order'), 'link'),
            self._col('partner', _('Customer')),
            self._col('product', _('Product')),
            self._col('warehouse', _('Warehouse')),
            self._col('qty', _('Quantity'), 'qty', True),
            self._col('uom', _('Unit')),
            self._col('value', _('Sales Value'), 'money', True),
        ]
        rows = []
        for move in moves:
            line = move.sale_line_id
            order = line.order_id
            day = self._local_date(move.date)
            qty = move.product_uom._compute_quantity(move.quantity, move.product_id.uom_id)
            line_qty = move.product_uom._compute_quantity(move.quantity, line.product_uom_id or move.product_uom)
            value = self._to_company(line_qty * line.price_reduce_taxexcl, order.currency_id, day, order.company_id)
            picking = move.picking_id
            partner = picking.partner_id or order.partner_id
            row = {
                'date': day and day.isoformat(),
                'picking': picking.name or move.reference or '',
                'picking_link': ['stock.picking', picking.id] if picking else False,
                'order': order.name, 'order_link': ['sale.order', order.id],
                'partner': partner.display_name,
                'product': move.product_id.display_name,
                'warehouse': (move.warehouse_id or move.picking_type_id.warehouse_id or order.warehouse_id).name or '',
                'qty': qty,
                'uom': move.product_id.uom_id.name,
                'value': value,
                '_dims': self._dims(order, move.product_id, partner, day),
                '_keys': {'pickings': picking.id or f'm{move.id}', 'orders': order.id},
            }
            if kind == 'return':
                row['returned_from'] = move.origin_returned_move_id.picking_id.name or ''
            rows.append(row)
        return columns, rows

    def _delivery_details(self, filters):
        return self._move_details(filters, 'delivery')

    def _return_details(self, filters):
        return self._move_details(filters, 'return')

    # ------------------------------------------------------------------ invoices

    def _invoice_details(self, filters):
        _ = self.env._
        states = INVOICE_STATES.get(filters.get('invoice_state') or 'posted', INVOICE_STATES['posted'])
        domain = [
            ('sale_line_ids', 'in', self._visible_lines(filters)),
            ('move_id.move_type', 'in', ('out_invoice', 'out_refund')),
            ('display_type', '=', 'product'),
            ('parent_state', 'in', states),
        ] + self._date_domain('move_id.invoice_date', filters)
        lines = self.env['account.move.line'].sudo().search(domain, order='date, move_id, sequence, id')
        columns = [
            self._col('date', _('Invoice Date'), 'date'),
            self._col('invoice', _('Invoice'), 'link'),
            self._col('type', _('Type')),
            self._col('order', _('Order'), 'link'),
            self._col('partner', _('Customer')),
            self._col('user', _('Salesperson')),
            self._col('product', _('Product')),
            self._col('qty', _('Quantity'), 'qty', True),
            self._col('price_unit', _('Unit Price'), 'money'),
            self._col('untaxed', _('Untaxed'), 'money', True),
            self._col('tax', _('Tax'), 'money', True),
            self._col('total', _('Total'), 'money', True),
            self._col('paid', _('Paid'), 'money', True),
            self._col('due', _('Due'), 'money', True),
            self._col('status', _('Payment'), 'badge'),
        ]
        rows = []
        for aml in lines:
            move = aml.move_id
            refund = move.move_type == 'out_refund'
            sign = -1 if refund else 1
            order = aml.sale_line_ids[:1].order_id
            day = move.invoice_date or move.date
            untaxed = -aml.balance if aml.company_id == self.env.company else sign * self._to_company(
                aml.price_subtotal, aml.currency_id, day, aml.company_id)
            ratio = (aml.price_total / aml.price_subtotal) if aml.price_subtotal else 1.0
            total = untaxed * ratio
            due_share = (move.amount_residual / move.amount_total) if move.amount_total else 0.0
            due = total * due_share if move.state == 'posted' else total
            price_unit = self._to_company(aml.price_unit, aml.currency_id, day, aml.company_id)
            if move.state == 'posted':
                status = self._selection_label(move, 'payment_state', move.payment_state)
                tone = STATUS_TONES.get(move.payment_state, 'muted')
            else:
                status, tone = self._selection_label(move, 'state', move.state), 'info'
            rows.append({
                'date': day and day.isoformat(),
                'invoice': move.name if move.name and move.name != '/' else _('Draft'),
                'invoice_link': ['account.move', move.id],
                'type': _('Credit Note') if refund else _('Invoice'),
                'order': order.name or '', 'order_link': ['sale.order', order.id] if order else False,
                'partner': move.partner_id.display_name,
                'user': move.invoice_user_id.name or order.user_id.name or '',
                'product': aml.product_id.display_name or aml.name or '',
                'qty': sign * aml.quantity,
                'price_unit': price_unit,
                'untaxed': untaxed,
                'tax': total - untaxed,
                'total': total,
                'paid': total - due,
                'due': due,
                'status': status,
                'status_tone': tone,
                '_dims': self._dims(order, aml.product_id, move.partner_id, day,
                                    user=move.invoice_user_id or order.user_id, team=move.team_id or order.team_id),
                '_keys': {'refunds' if refund else 'invoices': move.id, 'orders': order.id or False},
            })
        return columns, rows

    # ------------------------------------------------------------------ outstanding sales (AR ageing)

    def _outstanding_details(self, filters):
        _ = self.env._
        today = fields.Date.context_today(self)
        domain = [
            ('company_id', '=', self.env.company.id),
            ('move_type', 'in', ('out_invoice', 'out_refund')),
            ('state', '=', 'posted'),
            ('payment_state', 'in', ('not_paid', 'partial')),
        ] + self._date_domain('invoice_date', filters)
        if not self._can_see_all_docs():
            domain.append(('invoice_user_id', '=', self.env.user.id))
        if partners := self._filter_ids(filters, 'partner_ids'):
            domain.append(('partner_id', 'child_of', partners))
        if users := self._filter_ids(filters, 'user_ids'):
            domain.append(('invoice_user_id', 'in', users))
        if teams := self._filter_ids(filters, 'team_ids'):
            domain.append(('team_id', 'in', teams))
        has_line_filters = any(self._filter_ids(filters, k) for k in ('product_ids', 'categ_ids', 'warehouse_ids', 'order_ids'))
        if has_line_filters:
            domain.append(('invoice_line_ids.sale_line_ids', 'in', self._visible_lines(filters, force_states=('sale',))))

        moves = self.env['account.move'].sudo().search(domain, order='invoice_date_due asc, invoice_date asc, id asc')
        columns = [
            self._col('date', _('Invoice Date'), 'date'),
            self._col('due_date', _('Due Date'), 'date'),
            self._col('invoice', _('Invoice'), 'link'),
            self._col('order', _('Order'), 'link'),
            self._col('partner', _('Customer'), 'link'),
            self._col('user', _('Salesperson')),
            self._col('total', _('Total'), 'money', True),
            self._col('paid', _('Paid'), 'money', True),
            self._col('due', _('Due'), 'money', True),
            self._col('overdue_days', _('Overdue Days'), 'count'),
            self._col('ageing', _('Ageing')),
            self._col('status', _('Status'), 'badge'),
        ]
        empty_product = self.env['product.product']
        rows = []
        for move in moves:
            due = move.amount_residual_signed or 0.0
            if abs(due) <= 0.005:
                continue
            total = move.amount_total_signed or 0.0
            paid = total - due
            day = move.invoice_date or move.date
            due_date = move.invoice_date_due or day
            overdue_days = max((today - due_date).days, 0) if due_date else 0
            if move.move_type == 'out_refund':
                overdue_days = 0
                bucket_key, bucket_label = 'current', _('Credit Note')
                status, tone = _('Open Credit'), 'info'
            elif overdue_days == 0:
                bucket_key, bucket_label = 'current', _('Current')
                status = _('Partial') if move.payment_state == 'partial' else _('Not Due')
                tone = 'warning' if move.payment_state == 'partial' else 'info'
            elif overdue_days <= 30:
                bucket_key, bucket_label = 'age_30', _('1–30 d')
                status, tone = _('Overdue'), 'warning'
            elif overdue_days <= 60:
                bucket_key, bucket_label = 'age_60', _('31–60 d')
                status, tone = _('Overdue'), 'danger'
            elif overdue_days <= 90:
                bucket_key, bucket_label = 'age_90', _('61–90 d')
                status, tone = _('Overdue'), 'danger'
            else:
                bucket_key, bucket_label = 'age_90p', _('90+ d')
                status, tone = _('Overdue'), 'danger'

            order = move.invoice_line_ids.sale_line_ids[:1].order_id
            partner = move.commercial_partner_id or move.partner_id
            buckets = {k: 0.0 for k in ('current', 'age_30', 'age_60', 'age_90', 'age_90p')}
            buckets[bucket_key] = due
            rows.append({
                'date': day and day.isoformat(),
                'due_date': due_date and due_date.isoformat(),
                'invoice': move.name,
                'invoice_link': ['account.move', move.id],
                'order': order.name or '', 'order_link': ['sale.order', order.id] if order else False,
                'partner': partner.display_name,
                'partner_link': ['res.partner', partner.id] if partner else False,
                'user': move.invoice_user_id.name or order.user_id.name or '',
                'total': total,
                'paid': paid,
                'due': due,
                'overdue_days': overdue_days,
                'ageing': bucket_label,
                'status': status,
                'status_tone': tone,
                **buckets,
                '_dims': self._dims(order, empty_product, partner, due_date,
                                    user=move.invoice_user_id or order.user_id, team=move.team_id or order.team_id),
                '_keys': {'invoices': move.id},
            })
        return columns, rows

    # ------------------------------------------------------------------ sales forecast (weighted pipeline)

    def _forecast_details(self, filters):
        _ = self.env._
        today = fields.Date.context_today(self)
        d_from = fields.Date.to_date(filters['date_from']) if filters.get('date_from') else None
        d_to = fields.Date.to_date(filters['date_to']) if filters.get('date_to') else None
        partners = self._filter_ids(filters, 'partner_ids')
        users = self._filter_ids(filters, 'user_ids')
        teams = self._filter_ids(filters, 'team_ids')

        columns = [
            self._col('date', _('Expected Date'), 'date'),
            self._col('source', _('Source'), 'badge'),
            self._col('ref', _('Reference'), 'link'),
            self._col('partner', _('Customer'), 'link'),
            self._col('user', _('Salesperson')),
            self._col('team', _('Sales Team')),
            self._col('stage', _('Stage / State')),
            self._col('expected', _('Expected'), 'money', True),
            self._col('probability', _('Prob. %'), 'rate'),
            self._col('weighted', _('Weighted'), 'money', True),
        ]
        empty_product = self.env['product.product']
        empty_order = self.env['sale.order']
        rows = []
        included_lead_ids = set()

        # 1. Open CRM opportunities (optional: skip when SO-specific filters are active).
        has_so_filters = any(self._filter_ids(filters, k) for k in ('order_ids', 'warehouse_ids', 'product_ids', 'categ_ids'))
        if not has_so_filters and 'crm.lead' in self.env and self.env['crm.lead'].has_access('read'):
            Lead = self.env['crm.lead']
            ldom = [
                ('type', '=', 'opportunity'),
                ('active', '=', True),
                ('won_status', '=', 'pending'),
                '|', ('company_id', '=', False), ('company_id', '=', self.env.company.id),
            ]
            if partners:
                ldom.append(('partner_id', 'child_of', partners))
            if users:
                ldom.append(('user_id', 'in', users))
            if teams:
                ldom.append(('team_id', 'in', teams))
            for lead in Lead.search(ldom, order='date_deadline asc, id asc'):
                included_lead_ids.add(lead.id)
                exp_date = lead.date_deadline or today
                if (d_from and exp_date < d_from) or (d_to and exp_date > d_to):
                    continue
                expected = lead.expected_revenue or 0.0
                prob = min(max(lead.probability or 0.0, 0.0), 100.0)
                weighted = expected * prob / 100.0
                partner = lead.partner_id
                rows.append({
                    'date': exp_date.isoformat(),
                    'source': _('Opportunity'), 'source_tone': 'info',
                    'ref': lead.name, 'ref_link': ['crm.lead', lead.id],
                    'partner': partner.display_name or lead.partner_name or '',
                    'partner_link': ['res.partner', partner.id] if partner else False,
                    'user': lead.user_id.name or '',
                    'team': lead.team_id.name or '',
                    'stage': lead.stage_id.name or '',
                    'expected': expected,
                    'probability': prob,
                    'weighted': weighted,
                    '_dims': self._dims(empty_order, empty_product, partner, exp_date,
                                        user=lead.user_id, team=lead.team_id),
                    '_keys': {'items': f'lead:{lead.id}'},
                })

        # 2. Open quotations (skip those already linked to an included open CRM opportunity).
        Order = self.env['sale.order']
        odom = [
            ('company_id', '=', self.env.company.id),
            ('state', 'in', ('draft', 'sent')),
        ]
        if partners:
            odom.append(('partner_id', 'child_of', partners))
        if users:
            odom.append(('user_id', 'in', users))
        if teams:
            odom.append(('team_id', 'in', teams))
        if warehouses := self._filter_ids(filters, 'warehouse_ids'):
            odom.append(('warehouse_id', 'in', warehouses))
        if orders := self._filter_ids(filters, 'order_ids'):
            odom.append(('id', 'in', orders))
        has_opp_field = 'opportunity_id' in Order._fields
        for order in Order.search(odom, order='validity_date asc, date_order asc, id asc'):
            if has_opp_field and order.opportunity_id and order.opportunity_id.id in included_lead_ids:
                continue
            exp_date = order.validity_date or self._local_date(order.commitment_date) or self._local_date(order.date_order) or today
            if (d_from and exp_date < d_from) or (d_to and exp_date > d_to):
                continue
            expected = self._to_company(order.amount_untaxed, order.currency_id, exp_date, order.company_id)
            prob = QUOTE_PROBABILITY.get(order.state, 25.0)
            weighted = expected * prob / 100.0
            partner = order.partner_id
            rows.append({
                'date': exp_date.isoformat(),
                'source': _('Quotation (Sent)') if order.state == 'sent' else _('Quotation (Draft)'),
                'source_tone': 'warning' if order.state == 'sent' else 'muted',
                'ref': order.name, 'ref_link': ['sale.order', order.id],
                'partner': partner.display_name,
                'partner_link': ['res.partner', partner.id] if partner else False,
                'user': order.user_id.name or '',
                'team': order.team_id.name or '',
                'stage': self._selection_label(order, 'state', order.state),
                'expected': expected,
                'probability': prob,
                'weighted': weighted,
                '_dims': self._dims(order, empty_product, partner, exp_date),
                '_keys': {'items': f'so:{order.id}'},
            })

        rows.sort(key=lambda r: (r['date'] or '', r['ref'] or ''))
        return columns, rows

    # ------------------------------------------------------------------ summary

    def _summary_columns(self, kind, group_by):
        _ = self.env._
        group = self._col('group', self._group_label(group_by), 'link')
        share = self._col('share', _('Share'), 'share')
        if kind == 'order':
            return [
                group,
                self._col('orders', _('Orders'), 'count', True),
                self._col('qty', _('Ordered'), 'qty', True),
                self._col('delivered', _('Delivered'), 'qty', True),
                self._col('invoiced', _('Invoiced'), 'qty', True),
                self._col('untaxed', _('Untaxed'), 'money', True),
                self._col('tax', _('Tax'), 'money', True),
                self._col('total', _('Total'), 'money', True),
                share,
            ], 'total'
        if kind == 'performance':
            cols = [
                group,
                self._col('orders', _('Orders'), 'count', True),
                self._col('customers', _('Customers'), 'count', True),
                self._col('sold', _('Sold (Net)'), 'money', True),
                self._col('invoiced_amt', _('Invoiced (Net)'), 'money', True),
                self._col('collected', _('Collected (Net)'), 'money', True),
                self._col('collection_pct', _('Collected %'), 'rate'),
            ]
            if group_by in ('user', 'team'):
                cols += [
                    self._col('target', _('Target'), 'money', True),
                    self._col('target_pct', _('Target %'), 'rate'),
                ]
            cols.append(share)
            return cols, 'sold'
        if kind == 'profitability':
            return [
                group,
                self._col('orders', _('Orders'), 'count', True),
                self._col('qty', _('Qty'), 'qty', True),
                self._col('untaxed', _('Revenue (Net)'), 'money', True),
                self._col('cost', _('Cost'), 'money', True),
                self._col('margin', _('Margin'), 'money', True),
                self._col('margin_pct', _('Margin %'), 'rate'),
                self._col('status', _('Result'), 'badge'),
                share,
            ], 'untaxed'
        if kind in ('delivery', 'return'):
            return [
                group,
                self._col('pickings', _('Deliveries') if kind == 'delivery' else _('Returns'), 'count', True),
                self._col('orders', _('Orders'), 'count', True),
                self._col('qty', _('Quantity'), 'qty', True),
                self._col('value', _('Sales Value'), 'money', True),
                share,
            ], 'value'
        if kind == 'outstanding':
            return [
                group,
                self._col('invoices', _('Invoices'), 'count', True),
                self._col('total', _('Total'), 'money', True),
                self._col('paid', _('Paid'), 'money', True),
                self._col('due', _('Due'), 'money', True),
                self._col('current', _('Current'), 'money', True),
                self._col('age_30', _('1–30 d'), 'money', True),
                self._col('age_60', _('31–60 d'), 'money', True),
                self._col('age_90', _('61–90 d'), 'money', True),
                self._col('age_90p', _('90+ d'), 'money', True),
                share,
            ], 'due'
        if kind == 'forecast':
            return [
                group,
                self._col('items', _('Items'), 'count', True),
                self._col('expected', _('Expected'), 'money', True),
                self._col('weighted', _('Weighted'), 'money', True),
                self._col('probability', _('Avg Prob. %'), 'rate'),
                share,
            ], 'weighted'
        return [
            group,
            self._col('invoices', _('Invoices'), 'count', True),
            self._col('refunds', _('Credit Notes'), 'count', True),
            self._col('qty', _('Quantity'), 'qty', True),
            self._col('untaxed', _('Untaxed'), 'money', True),
            self._col('tax', _('Tax'), 'money', True),
            self._col('total', _('Total'), 'money', True),
            self._col('paid', _('Paid'), 'money', True),
            self._col('due', _('Due'), 'money', True),
            share,
        ], 'total'

    def _summarise(self, kind, rows, group_by, filters=None):
        columns, share_of = self._summary_columns(kind, group_by)
        sums = [c['key'] for c in columns if c['type'] in ('qty', 'money')]
        counts = [c['key'] for c in columns if c['type'] == 'count']
        groups = {}
        distinct = defaultdict(lambda: defaultdict(set))
        for row in rows:
            key, label = row['_dims'][group_by]
            group = groups.get(key)
            if group is None:
                group = groups[key] = {'group': label, '_key': key, **{k: 0.0 for k in sums}}
                if group_by in GROUP_MODELS and key:
                    group['group_link'] = [GROUP_MODELS[group_by], key]
            for name in sums:
                group[name] += row.get(name) or 0.0
            for name, value in row['_keys'].items():
                if value:
                    distinct[key][name].add(value)

        targets_map = self._targets_for_groups(group_by, filters or {}) if kind == 'performance' else {}
        grand = sum(group[share_of] for group in groups.values())
        result = []
        for key, group in groups.items():
            for name in counts:
                group[name] = len(distinct[key][name])
            if kind == 'performance':
                group['collection_pct'] = (group['collected'] / group['invoiced_amt'] * 100.0) if group['invoiced_amt'] > 0.005 else 0.0
                if group_by in ('user', 'team'):
                    tgt = targets_map.get(key, 0.0)
                    group['target'] = tgt
                    group['target_pct'] = (max(group['sold'], 0.0) / tgt * 100.0) if tgt > 0.0 else 0.0
            elif kind == 'profitability':
                group['margin_pct'] = (group['margin'] / group['untaxed'] * 100.0) if group['untaxed'] else 0.0
                group['status'], group['status_tone'] = self._margin_badge(group['margin'])
            elif kind == 'forecast':
                group['probability'] = (group['weighted'] / group['expected'] * 100.0) if group['expected'] else 0.0
            group['share'] = (group[share_of] / grand * 100.0) if grand else 0.0
            result.append(group)

        if group_by in ('month', 'day'):
            result.sort(key=lambda g: g['_key'])
        else:
            result.sort(key=lambda g: (-abs(g[share_of]), g['group']))
        for group in result:
            group.pop('_key')
        # Distinct counts of the whole report (an order in two groups counts once).
        totals = {name: len({row['_keys'][name] for row in rows if row['_keys'].get(name)}) for name in counts}
        return columns, result, totals

    def _totals(self, kind, mode, columns, rows, counts):
        totals = {}
        for col in columns:
            if not col['total']:
                continue
            if col['type'] == 'count':
                totals[col['key']] = counts.get(col['key'], 0)
            else:
                totals[col['key']] = sum(row.get(col['key']) or 0.0 for row in rows)
        # Recompute ratio totals from summed numerators/denominators (never sum percentages).
        if kind == 'profitability':
            rev = totals.get('untaxed', 0.0)
            totals['margin_pct'] = (totals.get('margin', 0.0) / rev * 100.0) if rev else 0.0
        elif kind == 'performance':
            inv = totals.get('invoiced_amt', 0.0)
            totals['collection_pct'] = (totals.get('collected', 0.0) / inv * 100.0) if inv > 0.005 else 0.0
            if 'target' in totals:
                tgt = totals['target']
                totals['target_pct'] = (max(totals.get('sold', 0.0), 0.0) / tgt * 100.0) if tgt > 0.0 else 0.0
        elif kind == 'forecast':
            exp = totals.get('expected', 0.0)
            totals['probability'] = (totals.get('weighted', 0.0) / exp * 100.0) if exp else 0.0
        if mode == 'summary':
            totals['share'] = 100.0 if rows else 0.0
        return totals
