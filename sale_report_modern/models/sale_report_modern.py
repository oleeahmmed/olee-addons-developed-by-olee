from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import UserError

KINDS = ('order', 'delivery', 'return', 'invoice')
MODES = ('details', 'summary')
GROUPS = ('partner', 'user', 'team', 'product', 'categ', 'warehouse', 'order', 'month', 'day')
# model of a group's records: a summary row of these groups opens the record
GROUP_MODELS = {'partner': 'res.partner', 'product': 'product.product', 'order': 'sale.order'}
ORDER_STATES = {
    'sale': ('sale',),
    'quotation': ('draft', 'sent'),
    'all': ('draft', 'sent', 'sale'),
    'cancel': ('cancel',),
}
INVOICE_STATES = {'posted': ('posted',), 'draft': ('draft',), 'all': ('draft', 'posted')}
STATUS_TONES = {
    # sale.order state
    'draft': 'info', 'sent': 'info', 'sale': 'success', 'cancel': 'muted',
    # account.move payment_state
    'not_paid': 'danger', 'partial': 'warning', 'in_payment': 'info', 'paid': 'success',
    'reversed': 'muted', 'blocked': 'muted', 'invoicing_legacy': 'muted',
}


class SaleReportModern(models.AbstractModel):
    """Sales reports of Sales Modern: orders, deliveries, returns and invoices of sales
    orders, line by line (details) or totalled by customer, product, month... (summary).

    One entry point, get_report(kind, mode, filters), used by the report page and by the
    Excel export. Every report starts from the sales order lines the user may read (record
    rules apply: a salesperson who sees only their own orders gets only their own figures);
    the deliveries, returns and invoice lines of those lines are then read as superuser, so
    a salesperson without Inventory or Invoicing rights still gets them. Amounts are in the
    currency of the current company, converted on the date of each document.
    """
    _name = 'sale.report.modern'
    _description = 'Sales Reports (Modern)'

    # ------------------------------------------------------------------ entry point

    @api.model
    def get_report(self, kind, mode='details', filters=None):
        if kind not in KINDS or mode not in MODES:
            raise UserError(self.env._('Unknown report.'))
        filters = dict(filters or {})
        group_by = filters.get('group_by') or 'partner'
        if group_by not in GROUPS:
            group_by = 'partner'
        columns, rows = getattr(self, f'_{kind}_details')(filters)
        counts = {}
        if mode == 'summary':
            columns, rows, counts = self._summarise(kind, rows, group_by)
        totals = self._totals(mode, columns, rows, counts)
        currency = self.env.company.currency_id
        for row in rows:
            row.pop('_dims', None)
            row.pop('_keys', None)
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
        return {
            'kinds': [
                {'key': 'order', 'label': _('Sales Orders'), 'icon': 'fa-shopping-cart'},
                {'key': 'delivery', 'label': _('Deliveries'), 'icon': 'fa-truck'},
                {'key': 'return', 'label': _('Returns'), 'icon': 'fa-undo'},
                {'key': 'invoice', 'label': _('Invoices'), 'icon': 'fa-file-text-o'},
            ],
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
        names = {
            'order': _('Sales Orders'), 'delivery': _('Deliveries'),
            'return': _('Returns'), 'invoice': _('Invoices'),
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

    def _line_domain(self, filters):
        """Sales order lines in the report, whatever the dates (each report filters its own date)."""
        states = ORDER_STATES.get(filters.get('order_state') or 'sale', ORDER_STATES['sale'])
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

    def _visible_lines(self, filters):
        """Query of the sales order lines the user may read (record rules applied)."""
        return self.env['sale.order.line']._search(self._line_domain(filters))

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
        partner = partner.commercial_partner_id
        user = order.user_id if user is None else user
        team = order.team_id if team is None else team
        warehouse = order.warehouse_id
        categ = product.categ_id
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

    # ------------------------------------------------------------------ columns

    def _col(self, key, label, kind='text', total=False, width=None):
        col = {'key': key, 'label': label, 'type': kind, 'total': total}
        if width:
            col['width'] = width
        return col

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
            # balance is in the company currency already: credit (negative) on an invoice
            untaxed = -aml.balance if aml.company_id == self.env.company else sign * self._to_company(
                aml.price_subtotal, aml.currency_id, day, aml.company_id)
            ratio = (aml.price_total / aml.price_subtotal) if aml.price_subtotal else 1.0
            total = untaxed * ratio
            due_share = (move.amount_residual / move.amount_total) if move.amount_total else 0.0
            due = total * due_share if move.state == 'posted' else total
            price_unit = self._to_company(aml.price_unit, aml.currency_id, day, aml.company_id)
            if move.state == 'posted':
                status, tone = self._selection_label(move, 'payment_state', move.payment_state), STATUS_TONES.get(move.payment_state, 'muted')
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
        if kind in ('delivery', 'return'):
            return [
                group,
                self._col('pickings', _('Deliveries') if kind == 'delivery' else _('Returns'), 'count', True),
                self._col('orders', _('Orders'), 'count', True),
                self._col('qty', _('Quantity'), 'qty', True),
                self._col('value', _('Sales Value'), 'money', True),
                share,
            ], 'value'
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

    def _summarise(self, kind, rows, group_by):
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
        grand = sum(group[share_of] for group in groups.values())
        result = []
        for key, group in groups.items():
            for name in counts:
                group[name] = len(distinct[key][name])
            group['share'] = (group[share_of] / grand * 100.0) if grand else 0.0
            result.append(group)
        if group_by in ('month', 'day'):
            result.sort(key=lambda g: g['_key'])
        else:
            result.sort(key=lambda g: (-abs(g[share_of]), g['group']))
        for group in result:
            group.pop('_key')
        # distinct counts of the whole report (an order in two groups counts once)
        totals = {name: len({row['_keys'][name] for row in rows if row['_keys'].get(name)}) for name in counts}
        return columns, result, totals

    def _totals(self, mode, columns, rows, counts):
        totals = {}
        for col in columns:
            if not col['total']:
                continue
            if col['type'] == 'count':
                totals[col['key']] = counts.get(col['key'], 0)
            else:
                totals[col['key']] = sum(row.get(col['key']) or 0.0 for row in rows)
        if mode == 'summary':
            totals['share'] = 100.0 if rows else 0.0
        return totals
