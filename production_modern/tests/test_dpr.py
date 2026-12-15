from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .test_packing import TestFinishingPacking


@tagged('post_install', '-at_install')
class TestDailyProductionReport(TestFinishingPacking):
    """Daily Production Report: order flow of the day and till the day, on screen and in PDF."""

    test_order_quantities = None
    test_solid_cartons_and_ranges = None
    test_ratio_and_mixed = None
    test_scan_pack_and_ship = None
    test_finishing = None
    test_finished_goods_stock = None

    def test_dpr(self):
        today = fields.Date.context_today(self.env['gp.dpr'])
        self.env['gp.finishing.entry'].create({
            'process': 'poly', 'techpack_id': self.tp.id, 'sale_order_id': self.order.id,
            'colorway_id': self.navy.id, 'size_id': self.size_m.id, 'qty': 30})
        self.env['gp.finishing.entry'].create({
            'process': 'poly', 'techpack_id': self.tp.id, 'sale_order_id': self.order.id, 'date': today - timedelta(days=1),
            'colorway_id': self.navy.id, 'size_id': self.size_m.id, 'qty': 20})
        plist = self._list('solid')
        plist.action_generate_cartons()
        plist.action_pack_all()
        picking = self.env['stock.picking'].browse(plist.action_ship()['res_id'])
        picking.button_validate()

        dpr = self.env['gp.dpr'].create({'date': today})
        data = dpr._gp_dpr_data()
        self.assertFalse(data['line_rows'])
        row = next(r for r in data['flow_rows'] if r['style'] == 'PK-001')
        self.assertEqual(row['cells']['order'], [0, 150])
        self.assertEqual(row['cells']['finish'], [30, 50])
        self.assertEqual(row['cells']['packed'], [150, 150])
        self.assertEqual(row['cells']['shipped'], [150, 150])
        self.assertEqual(row['ship_balance'], 0)
        self.assertIn('PK-001', dpr.report_html)
        html = self.env['ir.actions.report']._render_qweb_html('production_modern.action_report_dpr', dpr.ids)[0]
        self.assertIn(b'DAILY PRODUCTION REPORT', html)

        dpr.action_previous_day()
        row = next(r for r in dpr._gp_dpr_data()['flow_rows'] if r['style'] == 'PK-001')
        self.assertEqual(row['cells']['finish'], [20, 20])
        self.assertEqual(row['cells']['packed'], [0, 0])
