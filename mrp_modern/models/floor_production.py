from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command, Domain
from odoo.tools import format_date, format_datetime

OPEN_STATES = ('confirmed', 'progress', 'to_close')


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    floor_sale_order_id = fields.Many2one(
        'sale.order', 'Order', compute='_compute_floor_sale_order_id', store=True, readonly=False,
        index='btree_not_null', tracking=True, copy=True,
        help="The sales order this production order is made for. Its delivery takes the finished goods.")
    floor_partner_id = fields.Many2one('res.partner', 'Buyer', related='floor_sale_order_id.partner_id')
    floor_where = fields.Char('On the floor', compute='_compute_floor_where',
                              help="Where the goods of this production order are now")
    floor_pick_pending = fields.Boolean('Raw materials not issued', compute='_compute_floor_where')

    # ------------------------------------------------------------------ order link
    @api.depends('sale_line_id.order_id', 'reference_ids.sale_ids')
    def _compute_floor_sale_order_id(self):
        for production in self:
            order = production.sale_line_id.order_id or production.reference_ids.sale_ids[:1]
            production.floor_sale_order_id = order or production.floor_sale_order_id

    @api.model_create_multi
    def create(self, vals_list):
        productions = super().create(vals_list)
        for production, vals in zip(productions, vals_list):
            if vals.get('floor_sale_order_id'):
                production._floor_link_order(production.floor_sale_order_id)
        return productions

    def write(self, vals):
        res = super().write(vals)
        if vals.get('floor_sale_order_id'):
            for production in self:
                production._floor_link_order(production.floor_sale_order_id)
        return res

    def _floor_link_order(self, order):
        """Show this production order on the sales order (its Manufacturing button), like an MTO one."""
        order = order.sudo()
        if not order or order in self.sudo().reference_ids.sale_ids:
            return
        reference = order.stock_reference_ids[:1]
        if not reference:
            reference = self.env['stock.reference'].sudo().create({
                'name': order.name, 'sale_ids': [Command.link(order.id)],
            })
        self.sudo().reference_ids = [Command.link(reference.id)]

    # ------------------------------------------------------------------ where it is
    def _floor_pending_picks(self):
        self.ensure_one()
        return self.picking_ids.filtered(
            lambda p: p.picking_type_id == self.warehouse_id.pbm_type_id and p.state not in ('done', 'cancel'))

    @api.depends('state', 'location_src_id', 'move_raw_ids.move_orig_ids.state')
    def _compute_floor_where(self):
        for production in self:
            pending = bool(production.id) and production.state in OPEN_STATES and bool(production._floor_pending_picks())
            production.floor_pick_pending = pending
            if production.state == 'done':
                production.floor_where = _('Finished')
            elif production.state == 'cancel':
                production.floor_where = _('Cancelled')
            elif production.state == 'draft':
                production.floor_where = _('Not confirmed')
            elif pending:
                production.floor_where = _('Raw materials to issue (to %s)', production.location_src_id.name)
            else:
                production.floor_where = production.location_src_id.name

    def _floor_cannot_leave(self, location):
        """Why this production order can't leave `location` now (False when it can)."""
        self.ensure_one()
        if self.state not in OPEN_STATES:
            return _("%(name)s is %(state)s.", name=self.name,
                     state=dict(self._fields['state']._description_selection(self.env)).get(self.state))
        if location and self.location_src_id != location:
            return _("%(name)s is in %(where)s, not in %(here)s.", name=self.name,
                     where=self.location_src_id.display_name, here=location.display_name)
        pending = self._floor_pending_picks()
        if pending:
            return _("The raw materials of %(name)s are not issued yet: validate %(picks)s first.",
                     name=self.name, picks=', '.join(pending.mapped('name')))
        return False

    @api.model
    def _floor_fmt(self, qty):
        qty = qty or 0.0
        return '{:,.{d}f}'.format(qty, d=0 if float(qty).is_integer() else 2)

    # ------------------------------------------------------------------ actions
    def action_floor_transfer(self):
        """A new Internal Transfer from this production order's section, with it on it."""
        self.ensure_one()
        problem = self._floor_cannot_leave(False)
        if problem:
            raise UserError(problem)
        picking_type = self.warehouse_id.int_type_id or self.env['stock.picking.type'].search(
            [('code', '=', 'internal'), ('company_id', '=', self.company_id.id)], limit=1)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Internal Transfer'),
            'res_model': 'stock.picking',
            'views': [(self.env.ref('stock.view_picking_form').id, 'form')],
            'target': 'current',
            'context': {
                'default_picking_type_id': picking_type.id,
                'default_location_id': self.location_src_id.id,
                'default_floor_line_ids': [Command.create({'production_id': self.id, 'qty': self.product_qty})],
                'restricted_picking_type_code': 'internal',
                'floor_transfer': True,
            },
        }

    def action_floor_tracking(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'mrp_modern.tracking',
            'name': _('Order Tracking'),
            'params': {'kind': 'production', 'id': self.id},
        }

    def button_mark_done(self):
        res = super().button_mark_done()
        # the finished goods are in stock: the order's waiting delivery takes them now
        self.filtered(lambda p: p.state == 'done')._floor_reserve_delivery()
        return res

    def _floor_reserve_delivery(self):
        for production in self.sudo().filtered('floor_sale_order_id'):
            moves = production.floor_sale_order_id.picking_ids.move_ids.filtered(
                lambda m: m.product_id == production.product_id and m.picking_code == 'outgoing'
                and m.state in ('confirmed', 'partially_available', 'waiting'))
            if moves:
                moves._action_assign()

    # ------------------------------------------------------------------ Order Tracking (screen + PDF)
    @api.model
    def _floor_order_model(self):
        Order = self.env['sale.order']
        if self.env.user.has_group('mrp.group_mrp_user') or self.env.user.has_group('stock.group_stock_user'):
            return Order.sudo(), Domain('company_id', 'in', self.env.companies.ids)
        return Order, Domain.TRUE

    @api.model
    def floor_tracking_search(self, term, limit=8):
        term = (term or '').strip()
        Order, company_domain = self._floor_order_model()
        order_domain = Domain('state', '=', 'sale') & company_domain
        prod_domain = Domain('state', '!=', 'cancel')
        if term:
            order_domain &= Domain('name', 'ilike', term) | Domain('client_order_ref', 'ilike', term) \
                | Domain('partner_id', 'ilike', term)
            prod_domain &= Domain('name', 'ilike', term) | Domain('product_id', 'ilike', term)
        else:
            order_domain &= Domain('id', 'in', self.sudo().search(
                [('floor_sale_order_id', '!=', False), ('state', 'in', OPEN_STATES)], limit=200).floor_sale_order_id.ids)
            prod_domain &= Domain('state', 'in', OPEN_STATES)
        results = [{'kind': 'order', 'id': o.id, 'name': o.name,
                    'detail': ' — '.join(filter(None, [o.partner_id.name, o.client_order_ref]))}
                   for o in Order.search(order_domain, limit=limit, order='id desc')]
        results += [{'kind': 'production', 'id': p.id, 'name': p.name,
                     'detail': ' — '.join(filter(None, [p.product_id.display_name, p.sudo().floor_sale_order_id.name]))}
                    for p in self.search(prod_domain, limit=limit, order='id desc')]
        return results

    @api.model
    def floor_tracking_find(self, query):
        query = (query or '').strip()
        if not query:
            return False
        production = self.search([('name', '=ilike', query)], limit=1)
        if production:
            return {'kind': 'production', 'id': production.id}
        Order, company_domain = self._floor_order_model()
        order = Order.search((Domain('name', '=ilike', query) | Domain('client_order_ref', '=ilike', query))
                             & company_domain, limit=1)
        if order:
            return {'kind': 'order', 'id': order.id}
        found = self.floor_tracking_search(query, limit=1)
        return found and {'kind': found[0]['kind'], 'id': found[0]['id']}

    @api.model
    def floor_tracking_data(self, kind, res_id):
        if kind == 'order':
            Order, company_domain = self._floor_order_model()
            order = Order.search(Domain('id', '=', res_id) & company_domain)
            if not order:
                order = self.env['sale.order'].browse(res_id).exists()
                if not order:
                    return False
                order.check_access('read')
            return self.sudo()._floor_order_tracking(order.sudo())
        production = self.browse(res_id).exists()
        if not production:
            return False
        production.check_access('read')
        return production.sudo()._floor_production_tracking()

    def _floor_entry(self, uom):
        """One production order of the report, in the unit `uom`."""
        self.ensure_one()
        convert = lambda q: self.product_uom_id._compute_quantity(q, uom)  # noqa: E731
        states = dict(self._fields['state']._description_selection(self.env))
        scrapped = sum(s.product_uom_id._compute_quantity(s.scrap_qty, uom)
                       for s in self.scrap_ids.filtered(lambda s: s.state == 'done' and s.product_id == self.product_id))
        if self.state == 'done':
            tone = 'finished'
        elif self.state == 'draft' or self.floor_pick_pending:
            tone = 'new'
        else:
            tone = 'work'
        return {
            'id': self.id,
            'name': self.name,
            'state': self.state,
            'state_label': states.get(self.state, ''),
            'qty': convert(self.qty_produced if self.state == 'done' else self.product_qty),
            'where': self.floor_where,
            'tone': tone,
            'section': self.location_src_id.name if tone == 'work' else '',
            'scrapped': scrapped,
            'components_scrapped': len(self.scrap_ids.filtered(lambda s: s.state == 'done' and s.product_id != self.product_id)),
            'open': self.state in OPEN_STATES,
        }

    @api.model
    def _floor_item(self, product, productions, ordered, delivered, key):
        uom = product.uom_id
        entries = [p._floor_entry(uom) for p in productions.sorted('id')]
        finished = sum(e['qty'] for e in entries if e['state'] == 'done')
        in_work = sum(e['qty'] for e in entries if e['tone'] == 'work')
        waiting = sum(e['qty'] for e in entries if e['tone'] == 'new')
        planned = finished + in_work + waiting
        if ordered is False:
            ordered = planned
        sections = {}
        for entry in entries:
            if entry['tone'] == 'work':
                sections[entry['section']] = sections.get(entry['section'], 0.0) + entry['qty']
        return {
            'key': key,
            'product': product.display_name,
            'product_id': product.id,
            'uom': uom.name,
            'ordered': ordered,
            'not_planned': max(ordered - planned, 0.0) if productions else 0.0,
            'waiting': waiting,
            'wip': in_work,
            'sections': [{'name': name, 'qty': qty} for name, qty in sections.items()],
            'finished': finished,
            'rejected': sum(e['scrapped'] for e in entries),
            'delivered': delivered,
            'to_deliver': max(ordered - delivered, 0.0),
            'progress_finished': min(100.0, finished / ordered * 100.0) if ordered > 0 else 0.0,
            'progress_delivered': min(100.0, delivered / ordered * 100.0) if ordered > 0 else 0.0,
            'productions': entries,
            **self._floor_progress(ordered, in_work, finished, delivered),
        }

    @api.model
    def _floor_history(self, productions):
        """Raw material issues, section transfers and productions of these orders, newest first."""
        rows = []
        if not productions:
            return rows
        Move = self.env['stock.move']
        pbm_types = productions.warehouse_id.pbm_type_id
        moves = Move.search(Domain('production_group_id', 'in', productions.production_group_id.ids)
                            & Domain('picking_id', '!=', False) & Domain('state', '=', 'done'), order='date desc, id desc')
        seen = set()
        for move in moves:
            picking = move.picking_id
            key = (picking.id, move.floor_production_id.id or move.production_group_id.id)
            if key in seen:
                continue
            seen.add(key)
            production = move.floor_production_id or productions.filtered(
                lambda p: p.production_group_id == move.production_group_id)[:1]
            if move.floor_production_id:
                line = picking.floor_line_ids.filtered(lambda l: l.production_id == move.floor_production_id)[:1]
                kind, label = 'move', _('Section transfer')
                qty, uom = (line.qty, line.product_uom_id.name) if line else (move.quantity, move.product_uom.name)
            elif picking.picking_type_id in pbm_types:
                kind, label = 'start', _('Raw materials issued')
                qty = len(picking.move_ids.filtered(lambda m: m.production_group_id == move.production_group_id))
                uom = _('item') if qty == 1 else _('items')
            else:
                kind, label = 'move', _('Transfer')
                qty, uom = move.quantity, move.product_uom.name
            rows.append({
                'sort': picking.date_done or move.date,
                'id': picking.id, 'model': 'stock.picking', 'name': picking.name,
                'date': format_datetime(self.env, picking.date_done or move.date, dt_format='short'),
                'production': production.name, 'qty': qty, 'uom': uom,
                'from': picking.location_id.name, 'to': picking.location_dest_id.name,
                'kind': kind, 'kind_label': label, 'user': (picking.user_id or picking.write_uid).name or '',
            })
        for production in productions.filtered(lambda p: p.state == 'done'):
            rows.append({
                'id': production.id, 'model': 'mrp.production', 'name': production.name,
                'date': format_datetime(self.env, production.date_finished, dt_format='short'),
                'production': production.name, 'qty': production.qty_produced, 'uom': production.product_uom_id.name,
                'from': production.location_src_id.name, 'to': production.location_dest_id.name,
                'kind': 'finish', 'kind_label': _('Produced'), 'user': production.user_id.name or '',
                'sort': production.date_finished,
            })
        for scrap in productions.scrap_ids.filtered(lambda s: s.state == 'done'):
            rows.append({
                'sort': scrap.date_done,
                'id': scrap.id, 'model': 'stock.scrap', 'name': scrap.name,
                'date': format_datetime(self.env, scrap.date_done, dt_format='short'),
                'production': scrap.production_id.name, 'qty': scrap.scrap_qty, 'uom': scrap.product_uom_id.name,
                'from': scrap.location_id.name, 'to': scrap.scrap_location_id.name,
                'kind': 'reject', 'kind_label': _('Scrapped: %s', scrap.product_id.display_name),
                'user': scrap.write_uid.name or '',
            })
        rows.sort(key=lambda r: (r['sort'] or fields.Datetime.now(), r['id']), reverse=True)
        for row in rows:
            row.pop('sort')
        return rows

    @api.model
    def _floor_deliveries(self, order, product=False):
        rows = []
        if not order:
            return rows
        states = dict(self.env['stock.picking']._fields['state']._description_selection(self.env))
        for picking in order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing').sorted('id'):
            moves = picking.move_ids.filtered(lambda m: m.state != 'cancel' and (not product or m.product_id == product))
            if not moves:
                continue
            done = picking.state == 'done'
            rows.append({
                'id': picking.id, 'name': picking.name, 'state': picking.state,
                'state_label': states.get(picking.state, picking.state),
                'date': format_datetime(self.env, picking.date_done if done else picking.scheduled_date, dt_format='short'),
                'lines': [{'product': m.product_id.display_name,
                           'qty': m.quantity if done else m.product_uom_qty,
                           'ready': False if done or m.product_uom.compare(m.quantity, m.product_uom_qty) >= 0
                           else m.quantity,
                           'uom': m.product_uom.name} for m in moves],
            })
        return rows

    @api.model
    def _floor_status_label(self, status):
        labels = {
            'todo': _('Not started'), 'work': _('In production'), 'ready': _('Ready to deliver'),
            'partial': _('Partly delivered'), 'delivered': _('Delivered'),
        }
        return labels[status]

    @api.model
    def _floor_progress(self, ordered, wip, finished, delivered):
        """The four stages of an item, as shares of what was ordered, and its status."""
        delivered = max(delivered or 0.0, 0.0)
        ready = max((finished or 0.0) - delivered, 0.0)
        wip = max(wip or 0.0, 0.0)
        total = max(ordered or 0.0, delivered + ready + wip) or 1.0
        todo = max(total - delivered - ready - wip, 0.0)
        remaining = max((ordered or 0.0) - delivered, 0.0)
        if ordered and delivered >= ordered - 1e-6:
            status = 'delivered'
        elif delivered > 0:
            status = 'partial'
        elif ready > 0 and ready >= remaining - 1e-6:
            status = 'ready'
        elif wip > 0 or ready > 0:
            status = 'work'
        else:
            status = 'todo'
        return {
            'ready': ready,
            'todo': todo,
            'stages': [{'key': key, 'qty': qty, 'pct': qty / total * 100.0}
                       for key, qty in (('delivered', delivered), ('ready', ready), ('work', wip), ('todo', todo))],
            'status': status,
            'status_label': self._floor_status_label(status),
        }

    @api.model
    def _floor_status_of(self, items):
        statuses = {i['status'] for i in items} or {'todo'}
        if statuses == {'delivered'}:
            status = 'delivered'
        elif statuses & {'delivered', 'partial'}:
            status = 'partial'
        elif statuses <= {'ready', 'delivered'}:
            status = 'ready'
        elif statuses & {'work', 'ready'}:
            status = 'work'
        else:
            status = 'todo'
        return status

    @api.model
    def _floor_order_header(self, order, status=False):
        date = order.commitment_date or order.expected_date
        states = dict(order._fields['delivery_status']._description_selection(self.env))
        days = (fields.Datetime.context_timestamp(self, date).date() - fields.Date.context_today(self)).days if date else False
        return {
            'id': order.id, 'name': order.name, 'partner': order.partner_id.display_name,
            'reference': order.client_order_ref or '',
            'delivery_date': format_date(self.env, fields.Datetime.context_timestamp(self, date).date()) if date else '',
            'delivery_status': states.get(order.delivery_status, ''),
            'days': days,
            'late': days is not False and days < 0 and status != 'delivered',
        }

    @api.model
    def _floor_summary_of(self, items):
        count = len(items) or 1
        status = self._floor_status_of(items)
        return {
            'items': len(items),
            'productions': sum(len(i['productions']) for i in items),
            'progress_finished': sum(i['progress_finished'] for i in items) / count,
            'progress_delivered': sum(i['progress_delivered'] for i in items) / count,
            'stages': [{'key': key, 'pct': sum(i['stages'][n]['pct'] for i in items) / count}
                       for n, key in enumerate(('delivered', 'ready', 'work', 'todo'))],
            'status': status,
            'status_label': self._floor_status_label(status),
        }

    @api.model
    def floor_tracking_overview(self, limit=80):
        """Open orders with production orders: their status at a glance, soonest delivery first."""
        Order, company_domain = self._floor_order_model()
        linked = self.sudo().search([('floor_sale_order_id', '!=', False), ('state', '!=', 'cancel')]).floor_sale_order_id
        orders = Order.search(Domain('id', 'in', linked.ids) & company_domain & Domain('state', '=', 'sale')
                              & Domain('delivery_status', '!=', 'full'), limit=limit)
        rows = []
        for order in orders.sudo():
            productions = self.sudo().search([('floor_sale_order_id', '=', order.id), ('state', '!=', 'cancel')])
            items = self.sudo()._floor_order_items(order, productions)
            summary = self._floor_summary_of(items)
            header = self._floor_order_header(order, summary['status'])
            date = order.commitment_date or order.expected_date
            wip = {}
            for item in items:
                for section in item['sections']:
                    wip[section['name']] = wip.get(section['name'], 0) + 1
            rows.append({**header, **{k: summary[k] for k in ('items', 'productions', 'stages', 'status', 'status_label')},
                         'sections': list(wip), 'sort': date or fields.Datetime.now()})
        rows.sort(key=lambda r: (r['sort'], r['id']))
        for row in rows:
            row.pop('sort')
        return rows

    @api.model
    def _floor_order_items(self, order, productions):
        items = []
        used = self.env['mrp.production']
        for line in order.order_line.filtered(lambda l: not l.display_type and l.product_id.type == 'consu'):
            product = line.product_id
            mine = productions.filtered(lambda p: p.sale_line_id == line or (not p.sale_line_id and p.product_id == product)) - used
            used |= mine
            ordered = line.product_uom_id._compute_quantity(line.product_uom_qty, product.uom_id)
            delivered = line.product_uom_id._compute_quantity(line.qty_delivered, product.uom_id)
            items.append(self._floor_item(product, mine, ordered, delivered, 'l%s' % line.id))
        for product in (productions - used).product_id:
            mine = (productions - used).filtered(lambda p: p.product_id == product)
            items.append(self._floor_item(product, mine, False, 0.0, 'p%s' % product.id))
        return items

    @api.model
    def _floor_order_tracking(self, order):
        productions = self.search([('floor_sale_order_id', '=', order.id), ('state', '!=', 'cancel')])
        items = self._floor_order_items(order, productions)
        summary = self._floor_summary_of(items)
        return {
            'kind': 'order', 'title': order.name, 'order': self._floor_order_header(order, summary['status']),
            'production': False, 'items': items, 'summary': summary,
            'history': self._floor_history(productions), 'deliveries': self._floor_deliveries(order),
        }

    def _floor_production_tracking(self):
        self.ensure_one()
        group = self.production_group_id.production_ids.filtered(lambda p: p.state != 'cancel') or self
        order = self.floor_sale_order_id
        item = self._floor_item(self.product_id, group, False, 0.0, 'g%s' % self.id)
        summary = self._floor_summary_of([item])
        states = dict(self._fields['state']._description_selection(self.env))
        return {
            'kind': 'production', 'title': self.name,
            'order': self._floor_order_header(order, summary['status']) if order else False,
            'production': {'id': self.id, 'name': self.name, 'state_label': states.get(self.state, ''),
                           'product': self.product_id.display_name, 'where': self.floor_where},
            'items': [item], 'summary': summary,
            'history': self._floor_history(group),
            'deliveries': self._floor_deliveries(order, self.product_id),
        }
