from datetime import timedelta

from odoo import Command, fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSaleReportModern(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.report = cls.env['sale.report.modern']
        cls.customer = cls.env['res.partner'].create({'name': 'SRM Customer'})
        cls.other = cls.env['res.partner'].create({'name': 'SRM Other'})
        cls.shirt = cls.env['product.product'].create({
            'name': 'SRM Shirt', 'is_storable': True, 'list_price': 100, 'invoice_policy': 'delivery'})
        cls.cap = cls.env['product.product'].create({
            'name': 'SRM Cap', 'is_storable': True, 'list_price': 50, 'invoice_policy': 'delivery'})
        stock = cls.env.ref('stock.warehouse0').lot_stock_id
        for product in cls.shirt | cls.cap:
            cls.env['stock.quant']._update_available_quantity(product, stock, 100)
        cls.order = cls.env['sale.order'].create({
            'partner_id': cls.customer.id,
            'order_line': [
                Command.create({'product_id': cls.shirt.id, 'product_uom_qty': 10, 'price_unit': 100, 'tax_ids': False}),
                Command.create({'product_id': cls.cap.id, 'product_uom_qty': 4, 'price_unit': 50, 'tax_ids': False}),
            ],
        })
        cls.order.action_confirm()
        cls.other_order = cls.env['sale.order'].create({
            'partner_id': cls.other.id,
            'order_line': [Command.create({'product_id': cls.shirt.id, 'product_uom_qty': 2, 'price_unit': 100, 'tax_ids': False})],
        })
        cls.other_order.action_confirm()
        cls.today = fields.Date.context_today(cls.report)
        cls.filters = {'date_from': fields.Date.to_string(cls.today - timedelta(days=1)),
                       'date_to': fields.Date.to_string(cls.today)}

    def _deliver(self, order, quantities=None):
        picking = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        for move in picking.move_ids:
            move.quantity = (quantities or {}).get(move.product_id, move.product_uom_qty)
        picking.with_context(skip_backorder=True, picking_ids_not_to_backorder=picking.ids).button_validate()
        return picking

    def _return(self, picking, product, qty):
        wizard = self.env['stock.return.picking'].with_context(active_id=picking.id, active_model='stock.picking').create({})
        for line in wizard.product_return_moves:
            line.quantity = qty if line.product_id == product else 0
        action = wizard.action_create_returns()
        returned = self.env['stock.picking'].browse(action['res_id'])
        returned.move_ids.quantity = qty
        returned.button_validate()
        return returned

    def test_order_details_and_summary(self):
        report = self.report.get_report('order', 'details', dict(self.filters, partner_ids=[self.customer.id]))
        self.assertEqual(report['count'], 2)
        self.assertEqual(report['totals']['untaxed'], 1200)
        self.assertEqual(report['totals']['qty'], 14)
        self.assertEqual({r['product'] for r in report['rows']}, {'SRM Shirt', 'SRM Cap'})
        self.assertEqual(report['rows'][0]['order_link'], ['sale.order', self.order.id])

        summary = self.report.get_report('order', 'summary', dict(self.filters, group_by='product',
                                                                  order_ids=[self.order.id, self.other_order.id]))
        by_product = {r['group']: r for r in summary['rows']}
        self.assertEqual(by_product['SRM Shirt']['qty'], 12)
        self.assertEqual(by_product['SRM Shirt']['orders'], 2)
        self.assertEqual(summary['totals']['orders'], 2, 'an order in two groups counts once')
        self.assertAlmostEqual(sum(r['share'] for r in summary['rows']), 100.0)

    def test_dates_filter(self):
        future = {'date_from': fields.Date.to_string(self.today + timedelta(days=5)),
                  'date_to': fields.Date.to_string(self.today + timedelta(days=9)),
                  'order_ids': [self.order.id]}
        self.assertEqual(self.report.get_report('order', 'details', future)['count'], 0)

    def test_delivery_return_and_invoice(self):
        picking = self._deliver(self.order)
        report = self.report.get_report('delivery', 'details', dict(self.filters, order_ids=[self.order.id]))
        self.assertEqual(report['totals']['qty'], 14)
        self.assertEqual(report['totals']['value'], 1200)
        self.assertEqual(report['rows'][0]['picking'], picking.name)

        self._return(picking, self.shirt, 3)
        returns = self.report.get_report('return', 'details', dict(self.filters, order_ids=[self.order.id]))
        self.assertEqual(returns['count'], 1)
        self.assertEqual(returns['totals']['qty'], 3)
        self.assertEqual(returns['totals']['value'], 300)
        self.assertEqual(returns['rows'][0]['returned_from'], picking.name)
        # the delivery report is unchanged by the return
        self.assertEqual(self.report.get_report('delivery', 'summary', dict(self.filters, order_ids=[self.order.id]))
                         ['totals']['qty'], 14)

        invoice = self.order._create_invoices()
        invoice.action_post()
        invoices = self.report.get_report('invoice', 'details', dict(self.filters, order_ids=[self.order.id]))
        self.assertAlmostEqual(invoices['totals']['untaxed'], invoice.amount_untaxed)
        self.assertAlmostEqual(invoices['totals']['due'], invoice.amount_residual)
        self.assertEqual(invoices['rows'][0]['status_tone'], 'danger')
        drafts = self.report.get_report('invoice', 'details', dict(self.filters, order_ids=[self.order.id], invoice_state='draft'))
        self.assertEqual(drafts['count'], 0)
        summary = self.report.get_report('invoice', 'summary', dict(self.filters, order_ids=[self.order.id], group_by='partner'))
        self.assertEqual(summary['rows'][0]['invoices'], 1)
        self.assertEqual(summary['rows'][0]['group_link'], ['res.partner', self.customer.id])

    def test_salesperson_sees_own_orders_only(self):
        salesman = self.env['res.users'].create({
            'name': 'SRM Salesman', 'login': 'srm_salesman',
            'group_ids': [Command.set([self.env.ref('sales_team.group_sale_salesman').id])],
        })
        self.order.user_id = salesman
        self.other_order.user_id = self.env.user
        filters = dict(self.filters, order_ids=[self.order.id, self.other_order.id])
        rows = self.report.with_user(salesman).get_report('order', 'details', filters)['rows']
        self.assertEqual({r['order'] for r in rows}, {self.order.name})
        self._deliver(self.order)
        # no Inventory rights, still the deliveries of their own orders
        deliveries = self.report.with_user(salesman).get_report('delivery', 'details', filters)
        self.assertEqual(deliveries['totals']['qty'], 14)

    def test_xlsx(self):
        from ..controllers.main import SaleReportModernController
        report = self.report.get_report('order', 'summary', dict(self.filters, group_by='month'))
        content = SaleReportModernController()._workbook(report)
        self.assertTrue(content.startswith(b'PK'), 'an xlsx file is a zip')
