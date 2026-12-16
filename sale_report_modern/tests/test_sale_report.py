from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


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

    def test_phase4_menus_and_options(self):
        """All 10 target Analysis & Reports menus + Returns/Invoices exist in order under menu_reports."""
        parent = self.env.ref('sale_report_modern.menu_reports')
        self.assertEqual(parent.parent_id, self.env.ref('sale.sale_menu_root'))
        expected = [
            'menu_report_sales', 'menu_report_customers', 'menu_report_products',
            'menu_report_salespersons', 'menu_report_teams', 'menu_report_orders',
            'menu_report_deliveries', 'menu_report_profitability', 'menu_report_outstanding',
            'menu_report_forecast', 'menu_report_returns', 'menu_report_invoices',
        ]
        menus = [self.env.ref(f'sale_report_modern.{xmlid}') for xmlid in expected]
        for menu in menus:
            self.assertEqual(menu.parent_id, parent)
            self.assertEqual(menu.action.tag, 'sale_report_modern.report')
        self.assertEqual([m.id for m in menus], [m.id for m in sorted(menus, key=lambda m: m.sequence)])

        salesman = new_test_user(self.env, login='srm_p4_rep', groups='sales_team.group_sale_salesman')
        opts_rep = self.report.with_user(salesman).get_options()
        self.assertFalse(opts_rep['can_see_profitability'])
        self.assertNotIn('profitability', {k['key'] for k in opts_rep['kinds']})
        opts_mgr = self.report.get_options()
        self.assertTrue(opts_mgr['can_see_profitability'])
        self.assertIn('profitability', {k['key'] for k in opts_mgr['kinds']})

    def test_phase4_profitability_and_access(self):
        """Sales Profitability uses sale_margin, flags loss rows, and blocks non-managers."""
        salesman = new_test_user(self.env, login='srm_p4_prof_rep', groups='sales_team.group_sale_salesman')
        accountant = new_test_user(
            self.env, login='srm_p4_prof_acc',
            groups='sales_team.group_sale_salesman_all_leads,account.group_account_readonly',
        )
        self.shirt.standard_price = 60.0
        self.cap.standard_price = 80.0
        loss_order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [
                Command.create({'product_id': self.shirt.id, 'product_uom_qty': 2, 'price_unit': 100, 'purchase_price': 60, 'tax_ids': False}),
                Command.create({'product_id': self.cap.id, 'product_uom_qty': 1, 'price_unit': 50, 'purchase_price': 80, 'tax_ids': False}),
            ],
        })
        loss_order.action_confirm()
        with self.assertRaises(AccessError):
            self.report.with_user(salesman).get_report('profitability', 'details', self.filters)
        # Accountant with read-only access can inspect profitability (no AccessError).
        self.report.with_user(accountant).get_report('profitability', 'details', dict(self.filters, order_ids=[loss_order.id]))

        rep = self.report.get_report('profitability', 'details', dict(self.filters, order_ids=[loss_order.id]))
        by_prod = {r['product']: r for r in rep['rows']}
        self.assertAlmostEqual(by_prod['SRM Shirt']['margin'], 80.0)
        self.assertEqual(by_prod['SRM Shirt']['status_tone'], 'success')
        self.assertAlmostEqual(by_prod['SRM Cap']['margin'], -30.0)
        self.assertEqual(by_prod['SRM Cap']['status_tone'], 'danger')
        self.assertAlmostEqual(rep['totals']['untaxed'], 250.0)
        self.assertAlmostEqual(rep['totals']['cost'], 200.0)
        self.assertAlmostEqual(rep['totals']['margin'], 50.0)
        self.assertAlmostEqual(rep['totals']['margin_pct'], 20.0)

        from ..controllers.main import SaleReportModernController
        content = SaleReportModernController()._workbook(rep)
        self.assertTrue(content.startswith(b'PK'))

    def test_phase4_performance_outstanding_and_forecast(self):
        """Performance links sold/invoiced/collected/target; outstanding ages; forecast weights quotes."""
        self._deliver(self.order)
        invoice = self.order._create_invoices()
        invoice.action_post()

        perf = self.report.get_report('performance', 'summary', dict(self.filters, group_by='user', order_ids=[self.order.id]))
        self.assertEqual(perf['count'], 1)
        self.assertAlmostEqual(perf['totals']['sold'], 1200.0)
        self.assertAlmostEqual(perf['totals']['invoiced_amt'], 1200.0)
        self.assertAlmostEqual(perf['totals']['collected'], 0.0)

        out = self.report.get_report('outstanding', 'summary', {'partner_ids': [self.customer.id], 'order_ids': [self.order.id]})
        self.assertEqual(out['count'], 1)
        self.assertAlmostEqual(out['totals']['due'], 1200.0)

        # Open sent quotation (50% weight) + draft quotation (25% weight)
        target_day = self.today + timedelta(days=30)
        q_sent = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'state': 'sent', 'validity_date': target_day,
            'order_line': [Command.create({'product_id': self.shirt.id, 'product_uom_qty': 10, 'price_unit': 100, 'tax_ids': False})],
        })
        q_draft = self.env['sale.order'].create({
            'partner_id': self.customer.id, 'state': 'draft', 'validity_date': target_day,
            'order_line': [Command.create({'product_id': self.shirt.id, 'product_uom_qty': 4, 'price_unit': 100, 'tax_ids': False})],
        })
        fc = self.report.get_report('forecast', 'details', {
            'date_from': fields.Date.to_string(target_day),
            'date_to': fields.Date.to_string(target_day),
            'order_ids': [q_sent.id, q_draft.id],
        })
        self.assertEqual(fc['count'], 2)
        self.assertAlmostEqual(fc['totals']['expected'], 1400.0)
        self.assertAlmostEqual(fc['totals']['weighted'], 600.0)
