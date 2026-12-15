from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_packing import TestFinishingPacking


@tagged('post_install', '-at_install')
class TestPackingToExportInvoice(TestFinishingPacking):
    """Packing list → Modern Commercial export invoice: pieces, cartons, weights, volume."""

    test_order_quantities = None
    test_solid_cartons_and_ranges = None
    test_ratio_and_mixed = None
    test_scan_pack_and_ship = None
    test_finishing = None
    test_finished_goods_stock = None

    def test_export_invoice_from_packing_list(self):
        plist = self._list('mixed')
        plist.action_generate_cartons()
        with self.assertRaises(UserError):
            plist.action_cm_export_invoice()  # not packed yet
        plist.action_pack_all()
        action = plist.action_cm_export_invoice()
        invoice = self.env['cm.export.invoice'].browse(action['res_id'])
        self.assertEqual(plist.cm_export_invoice_id, invoice)
        self.assertEqual(invoice.partner_id, self.buyer)
        self.assertEqual(invoice.sale_order_ids, self.order)
        self.assertEqual(len(invoice.line_ids), 2, 'one line per colour × size')
        self.assertEqual(invoice.total_qty, 150)
        self.assertEqual(invoice.total_cartons, plist.carton_count)
        self.assertAlmostEqual(invoice.net_weight, plist.net_weight, places=2)
        self.assertAlmostEqual(invoice.gross_weight, plist.gross_weight, places=2)
        self.assertAlmostEqual(invoice.cbm, plist.cbm, places=3)
        m_line = invoice.line_ids.filtered(lambda l: 'M' in l.product_id.display_name.split(', ')[-1]
                                           or l.quantity == 100)
        self.assertEqual(m_line.quantity, 100)
        self.assertEqual(m_line.buyer_po, 'PO-PK')
        self.assertEqual(m_line.style_no, 'PK-001')
        self.assertTrue(m_line.sale_line_id)
        self.assertEqual(m_line.price_unit, m_line.sale_line_id.price_unit)
        self.assertEqual(m_line.carton_from, 1)
        # one packing list, one export invoice
        with self.assertRaises(UserError):
            plist.action_cm_export_invoice()
        other = self.env['cm.export.invoice'].create({'partner_id': self.buyer.id,
                                                      'sale_order_ids': [(6, 0, self.order.ids)],
                                                      'gp_packing_list_ids': [(6, 0, plist.ids)]})
        with self.assertRaises(UserError):
            other.action_gp_load_packing()
        # the commercial packing list prints the cartons
        html = self.env['ir.actions.report']._render_qweb_html(
            'commercial_modern.action_report_packing_list', invoice.ids)[0]
        self.assertIn(b'PO-PK', html)
