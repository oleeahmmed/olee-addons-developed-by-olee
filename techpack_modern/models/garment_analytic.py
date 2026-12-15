"""One analytic account per garment order (job): order lines, invoices and the material purchases
of the order carry it, so the order's profit and loss reads straight from analytic items."""
from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    tp_analytic_account_id = fields.Many2one('account.analytic.account', string='Order Analytic Account',
                                             copy=False, check_company=True, index='btree_not_null',
                                             help="Made when the garment order is confirmed: sales, invoices and "
                                                  "material purchases of the order are booked on it.")
    tp_pl_revenue = fields.Monetary('Order Revenue', compute='_compute_tp_pl', currency_field='currency_id')
    tp_pl_cost = fields.Monetary('Order Costs', compute='_compute_tp_pl', currency_field='currency_id')
    tp_pl_margin = fields.Monetary('Order Margin', compute='_compute_tp_pl', currency_field='currency_id')

    def _compute_tp_pl(self):
        accounts = self.tp_analytic_account_id
        totals = {}
        if accounts:
            # analytic items of the job: invoices (+), bills and other entries (-)
            lines = self.env['account.analytic.line'].sudo().search_read(
                [('account_id', 'in', accounts.ids)], ['account_id', 'amount'])
            for line in lines:
                revenue, cost = totals.get(line['account_id'][0], (0.0, 0.0))
                if line['amount'] >= 0:
                    revenue += line['amount']
                else:
                    cost -= line['amount']
                totals[line['account_id'][0]] = (revenue, cost)
        for order in self:
            revenue, cost = totals.get(order.tp_analytic_account_id.id, (0.0, 0.0))
            company_currency = order.company_id.currency_id
            if company_currency != order.currency_id:
                date = order.date_order or fields.Date.context_today(order)
                revenue = company_currency._convert(revenue, order.currency_id, order.company_id, date)
                cost = company_currency._convert(cost, order.currency_id, order.company_id, date)
            order.tp_pl_revenue = revenue
            order.tp_pl_cost = cost
            order.tp_pl_margin = revenue - cost

    @api.model
    def _tp_analytic_plan(self):
        plan = self.env.ref('techpack_modern.analytic_plan_orders', raise_if_not_found=False)
        return plan or self.env['account.analytic.plan'].sudo().create({'name': self.env._('Garment Orders')})

    def _tp_ensure_analytic(self):
        """Analytic account of the job, put on every order line without a distribution, and on the
        material purchases (bookings) of the order made before the confirmation."""
        for order in self.filtered(lambda o: o.tp_is_garment and o.state == 'sale'):
            if not order.tp_analytic_account_id:
                styles = ', '.join(order.techpack_ids.mapped('name')[:3])
                name = ' · '.join(filter(None, [order.tp_job_no or order.name, order.partner_id.commercial_partner_id.name,
                                                styles]))
                order.tp_analytic_account_id = self.env['account.analytic.account'].sudo().create({
                    'name': name,
                    'code': order.tp_job_no or order.name,
                    'plan_id': self._tp_analytic_plan().id,
                    'partner_id': order.partner_id.commercial_partner_id.id,
                    'company_id': order.company_id.id,
                })
            distribution = {str(order.tp_analytic_account_id.id): 100.0}
            order.order_line.filtered(lambda l: not l.display_type and not l.analytic_distribution).write(
                {'analytic_distribution': distribution})
            purchases = self.env['purchase.order'].search([('tp_sale_order_ids', 'in', order.ids),
                                                           ('state', '!=', 'cancel')])
            purchases._tp_apply_analytic()

    def action_confirm(self):
        result = super().action_confirm()
        self._tp_ensure_analytic()
        return result

    def action_tp_view_pl(self):
        """Analytic items of the order: revenue (invoices) and costs (bills, other entries)."""
        self.ensure_one()
        self._tp_ensure_analytic()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Order P&L · %s', self.tp_job_no or self.name),
            'res_model': 'account.analytic.line',
            'view_mode': 'pivot,list,graph',
            'domain': [('account_id', '=', self.tp_analytic_account_id.id)],
            'context': {'pivot_row_groupby': ['general_account_id'], 'pivot_measures': ['amount'],
                        'default_account_id': self.tp_analytic_account_id.id},
        }


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def _tp_apply_analytic(self):
        """Material purchases of garment orders: the cost goes to the orders' analytic accounts,
        split by order quantity when one booking serves several orders."""
        for po in self:
            orders = po.tp_sale_order_ids.filtered('tp_analytic_account_id')
            if not orders:
                continue
            weights = {}
            for order in orders:
                qty = sum(order.order_line.filtered(lambda l: not l.display_type).mapped('product_uom_qty'))
                key = str(order.tp_analytic_account_id.id)
                weights[key] = weights.get(key, 0.0) + (qty or 1.0)
            total = sum(weights.values())
            distribution = {key: round(100.0 * w / total, 2) for key, w in weights.items()}
            # the rounding rest goes to the largest share, so the split is exactly 100 %
            biggest = max(distribution, key=distribution.get)
            distribution[biggest] = round(distribution[biggest] + 100.0 - sum(distribution.values()), 2)
            po.order_line.filtered(lambda l: not l.display_type and not l.analytic_distribution).write(
                {'analytic_distribution': distribution})
