from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestNeedleRegister(TransactionCase):

    def setUp(self):
        super().setUp()
        self.warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.needle = self.env['product.product'].create({'name': 'TEST needle DBx1 #11', 'is_storable': True,
                                                          'standard_price': 3.0})
        self.env['stock.quant']._update_available_quantity(self.needle, self.warehouse.lot_stock_id, 50)
        self.machine = self.env['maintenance.equipment'].create({'name': 'TEST-SNL-N1', 'mx_line': 'Line 7'})

    def _change(self, **vals):
        return self.env['mx.needle'].create(dict({
            'equipment_id': self.machine.id, 'product_id': self.needle.id, 'qty': 1, 'reason': 'broken',
        }, **vals))

    def test_complete_return_clears_and_takes_stock(self):
        change = self._change(old_return='complete', pieces_found=2)
        self.assertTrue(change.name.startswith('NDL/'))
        self.assertEqual(change.line, 'Line 7')
        change.action_issue()
        self.assertEqual(change.state, 'cleared')
        self.assertEqual(change.move_id.state, 'done')
        self.assertEqual(self.needle.with_context(location=self.warehouse.lot_stock_id.id).qty_available, 49)
        self.assertEqual(self.machine.mx_needle_count, 1)
        self.assertFalse(self.machine.mx_needle_missing)

    def test_no_needle_without_the_old_one(self):
        with self.assertRaises(UserError):
            self._change().action_issue()
        with self.assertRaises(UserError):  # broken but only one piece
            self._change(old_return='complete', pieces_found=1).action_issue()

    def test_missing_piece_holds_until_detector(self):
        change = self._change(old_return='missing', pieces_found=1, bundle_ref='B0000001')
        change.action_issue()
        self.assertEqual(change.state, 'missing')
        self.assertTrue(self.machine.mx_needle_missing)
        with self.assertRaises(UserError):
            change.action_clear()
        change.detector_ok = True
        change.action_clear()
        self.assertEqual(change.state, 'cleared')
        self.assertFalse(self.machine.mx_needle_missing)
