from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCommercial(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usd = cls.env.company.currency_id  # same currency: no rates needed
        cls.buyer = cls.env['res.partner'].create({'name': 'CM Buyer', 'is_company': True})
        cls.mill = cls.env['res.partner'].create({'name': 'CM Fabric Mill', 'is_company': True})
        cls.product = cls.env['product.product'].create({'name': 'CM Tee', 'type': 'consu', 'list_price': 4.0})
        cls.lc = cls.env['cm.export.lc'].create({
            'lc_no': 'LC-001', 'partner_id': cls.buyer.id, 'currency_id': cls.usd.id,
            'lc_value': 100000.0, 'btb_limit_pct': 75.0, 'tolerance_pct': 5.0,
        })
        cls.lc.action_open()

    def _pi(self, name, amount):
        return self.env['cm.pi'].create({
            'name': name, 'partner_id': self.mill.id, 'currency_id': self.usd.id,
            'amount': amount, 'export_lc_id': self.lc.id,
        })

    def test_lc_sequence_and_tolerance(self):
        self.assertTrue(self.lc.name.startswith('ELC/'))
        self.assertAlmostEqual(self.lc.max_value, 105000.0)
        self.assertAlmostEqual(self.lc.btb_limit, 75000.0)

    def test_btb_from_pis_and_limit(self):
        pis = self._pi('PI-1', 40000.0) | self._pi('PI-2', 20000.0)
        action = pis.action_open_btb()
        btb = self.env['cm.btb.lc'].browse(action['res_id'])
        self.assertAlmostEqual(btb.amount, 60000.0)
        btb.lc_no = 'BTB-1'
        btb.action_open()
        self.assertEqual(set(pis.mapped('state')), {'lc_opened'})
        self.assertAlmostEqual(self.lc.btb_value, 60000.0)
        self.assertAlmostEqual(self.lc.btb_available, 15000.0)
        # a second BTB of 20,000 passes the 75,000 limit
        pi3 = self._pi('PI-3', 20000.0)
        btb2 = self.env['cm.btb.lc'].browse(pi3.action_open_btb()['res_id'])
        btb2.lc_no = 'BTB-2'
        with self.assertRaises(UserError):
            btb2.action_open()
        # maturity = acceptance + tenor
        btb.tenor_days = 120
        btb.acceptance_date = fields.Date.from_string('2026-01-01')
        btb.action_accept()
        self.assertEqual(btb.maturity_date, fields.Date.from_string('2026-05-01'))

    def test_export_invoice_flow(self):
        order = self.env['sale.order'].create({
            'partner_id': self.buyer.id, 'client_order_ref': 'PO-778',
            'cm_export_lc_id': self.lc.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 1000, 'price_unit': 4.0})],
        })
        order.action_confirm()
        self.assertAlmostEqual(self.lc.order_value, order.amount_total)
        inv = self.env['cm.export.invoice'].create({
            'partner_id': self.buyer.id, 'export_lc_id': self.lc.id,
            'sale_order_ids': [Command.set(order.ids)],
        })
        inv.action_load_orders()
        self.assertEqual(len(inv.line_ids), 1)
        self.assertEqual(inv.line_ids.buyer_po, 'PO-778')
        self.assertAlmostEqual(inv.amount_total, 4000.0)
        inv.line_ids.quantity = 600
        # the rest of the order goes on a second invoice
        inv2 = self.env['cm.export.invoice'].create({
            'partner_id': self.buyer.id, 'export_lc_id': self.lc.id, 'sale_order_ids': [Command.set(order.ids)]})
        inv2.action_load_orders()
        self.assertAlmostEqual(inv2.total_qty, 400)

        with self.assertRaises(UserError):
            inv.action_ship()  # no EXP yet
        inv.exp_no = 'EXP-1'
        inv.action_ship()
        self.assertAlmostEqual(self.lc.shipped_value, 2400.0)
        self.assertAlmostEqual(self.lc.balance_value, 97600.0)
        inv.bl_no = 'BL-1'
        inv.action_submit()
        inv.action_accept()
        inv.write({'realized_amount': 2350.0, 'deduction_amount': 30.0, 'exchange_rate': 122.0})
        inv.action_realize()
        self.assertAlmostEqual(inv.short_realized, 20.0)
        self.assertAlmostEqual(inv.realized_bdt, 2350.0 * 122)
        self.assertAlmostEqual(self.lc.realized_value, 2350.0)

        claim = self.env['cm.incentive.claim'].create({'currency_id': self.usd.id, 'rate_pct': 1.0,
                                                       'deduction_value': 350.0, 'exchange_rate': 120.0})
        claim.action_add_realized()
        self.assertIn(inv, claim.invoice_ids)
        self.assertAlmostEqual(claim.eligible_value, 2000.0)
        self.assertAlmostEqual(claim.claim_amount, 20.0)
        self.assertAlmostEqual(claim.claim_bdt, 2400.0)

    def test_ud_amendment(self):
        ud = self.env['cm.ud'].create({'export_lc_id': self.lc.id})
        ud.action_apply()
        with self.assertRaises(UserError):
            ud.action_approve()
        ud.ud_no = 'UD-55'
        ud.action_approve()
        new = self.env['cm.ud'].browse(ud.action_amend()['res_id'])
        self.assertEqual(new.amendment_no, 1)
        self.assertEqual(new.parent_id, ud)
        self.assertEqual(new.state, 'draft')

    def test_lc_amendment(self):
        amd = self.env['cm.export.lc.amendment'].create({
            'lc_id': self.lc.id, 'value_change': 20000.0,
            'new_expiry_date': fields.Date.today() + timedelta(days=90)})
        amd.action_apply()
        self.assertAlmostEqual(self.lc.lc_value, 120000.0)
        self.assertAlmostEqual(self.lc.btb_limit, 90000.0)
        self.assertEqual(amd.number, 1)


@tagged('post_install', '-at_install')
class TestCommercialAccounting(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= (cls.env.ref('sales_team.group_sale_salesman')
                                   | cls.env.ref('commercial_modern.group_commercial_user'))

    def test_customer_invoice_from_shipment(self):
        buyer, product = self.partner_a, self.product_a
        order = self.env['sale.order'].create({
            'partner_id': buyer.id,
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 10, 'price_unit': 4.0})],
        })
        order.action_confirm()
        inv = self.env['cm.export.invoice'].create({
            'partner_id': buyer.id, 'sale_order_ids': [Command.set(order.ids)],
            'currency_id': self.env.company.currency_id.id})
        inv.action_load_orders()
        inv.exp_no = 'EXP-9'
        inv.action_ship()
        inv.action_create_move()
        self.assertEqual(inv.account_move_id.move_type, 'out_invoice')
        self.assertEqual(inv.account_move_id.invoice_line_ids.sale_line_ids, order.order_line)
        self.assertAlmostEqual(inv.account_move_id.amount_untaxed, 40.0)
