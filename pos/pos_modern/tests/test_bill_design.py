from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged('post_install', '-at_install')
class TestBillDesign(TestPoSCommon):
    """Counter settings ▸ Receipt ▸ Bill design: the standard receipt or the invoice bill."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config
        cls.product = cls.create_product('Bill design item', cls.categ_basic, 100.0,
                                         tax_ids=cls.taxes['tax7'].ids)

    def _sell(self, partner=False, pay=True):
        if not self.config.current_session_id:
            self.open_new_session()
        quote = self.config.pos_modern_quote({'lines': [{'product_id': self.product.id, 'qty': 2}],
                                              'partner_id': partner.id if partner else False})
        payments = [{'method_id': self.cash_pm1.id, 'amount': quote['payable']}] if pay else []
        payload = {'lines': [{'product_id': self.product.id, 'qty': 2}], 'payments': payments,
                   'partner_id': partner.id if partner else False}
        result = self.config.pos_modern_create_order(payload)
        return self.env['pos.order'].browse(result['id']), result['receipt']

    def test_default_is_standard_receipt(self):
        self.assertEqual(self.config.pm_receipt_design, 'standard')
        self.assertFalse(self.config.pm_normal_bill)
        __, receipt = self._sell()
        self.assertEqual(receipt['design'], 'standard')
        self.assertFalse(receipt['normal_bill'])
        self.assertEqual(receipt['width'], self.config.pm_receipt_width)
        self.assertFalse(receipt['show_barcode'])
        features = self.config._pos_modern_features()
        self.assertEqual(features['receipt']['design'], 'standard')

    def test_invoice_design_receipt_data(self):
        self.config.write({
            'pm_receipt_design': 'invoice', 'pm_invoice_paper': 'a5',
            'pm_invoice_title': 'Cash Memo', 'pm_invoice_terms': 'No return after 7 days',
            'pm_invoice_signature': False, 'pm_receipt_barcode': True,
        })
        self.assertTrue(self.config.pm_normal_bill)
        order, receipt = self._sell(partner=self.customer)
        self.assertEqual(receipt['design'], 'invoice')
        self.assertTrue(receipt['normal_bill'])
        self.assertEqual(receipt['invoice_paper'], 'a5')
        self.assertEqual(receipt['invoice_title'], 'Cash Memo')
        self.assertEqual(receipt['invoice_terms'], 'No return after 7 days')
        self.assertFalse(receipt['invoice_signature'])
        self.assertEqual(receipt['status'], 'paid')
        self.assertEqual(receipt['item_count'], 1)
        self.assertEqual(receipt['qty_total'], 2)
        self.assertTrue(receipt['show_barcode'])
        self.assertEqual(receipt['customer']['name'], self.customer.name)
        self.assertTrue(receipt['lines'][0]['tax_label'])
        self.assertTrue(receipt['taxes'] and receipt['taxes'][0]['base'])
        # the thermal width is kept for KOT / tokens / X-Z reports, not forced to A4
        self.assertEqual(self.config._pos_modern_features()['receipt_width'], self.config.pm_receipt_width)
        # reprint from the order gives the same design
        self.assertEqual(order.pos_modern_receipt()['design'], 'invoice')
        action = order.action_pos_modern_print_bill()
        self.assertEqual(action['tag'], 'pos_modern.bill_preview')
        self.assertEqual(action['params']['order_id'], order.id)

    def test_normal_bill_inverse(self):
        self.config.pm_normal_bill = True
        self.assertEqual(self.config.pm_receipt_design, 'invoice')
        self.config.pm_normal_bill = False
        self.assertEqual(self.config.pm_receipt_design, 'standard')

    def test_settings_related_fields(self):
        settings = self.env['res.config.settings'].create({'pos_config_id': self.config.id})
        settings.pos_pm_receipt_design = 'invoice'
        settings.pos_pm_invoice_paper = '80'
        settings.execute()
        self.assertEqual(self.config.pm_receipt_design, 'invoice')
        self.assertEqual(self.config.pm_invoice_paper, '80')

    def test_auto_invoice_with_customer(self):
        self.config.pm_auto_invoice = True
        order, receipt = self._sell(partner=self.customer)
        self.assertTrue(order.account_move, "a bill with a customer creates the customer invoice")
        self.assertEqual(receipt['invoice_number'], order.account_move.name)
        walk_in, receipt = self._sell()
        self.assertFalse(walk_in.account_move, "a walk-in bill does not")
        self.assertFalse(receipt['invoice_number'])
