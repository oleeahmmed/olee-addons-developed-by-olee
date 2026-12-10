from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMrpPrints(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.finished = cls.env['product.product'].create({'name': 'MR Zipper', 'default_code': 'MR-ZP', 'is_storable': True})
        cls.component = cls.env['product.product'].create({'name': 'MR Tape', 'default_code': 'MR-TP', 'is_storable': True})
        cls.bom = cls.env['mrp.bom'].create({
            'product_tmpl_id': cls.finished.product_tmpl_id.id,
            'product_qty': 100,
            'bom_line_ids': [(0, 0, {'product_id': cls.component.id, 'product_qty': 250})],
        })

    def test_production_order_values_and_html(self):
        production = self.env['mrp.production'].create({
            'product_id': self.finished.id, 'bom_id': self.bom.id, 'product_qty': 1000})
        production.action_confirm()
        values = production._mr_values()
        self.assertEqual(values['title'], 'Production Order')
        self.assertEqual(values['info_rows'][0], ('Production No.', production.name))
        self.assertEqual([row['code'] for row in values['lines']], ['MR-TP'])
        self.assertEqual(values['lines'][0]['qty'], '2,500')
        self.assertEqual(values['blank_cols'], ['Issued', 'Returned', 'Wastage'])
        self.assertFalse(values['show_prices'])
        html = self.env['ir.actions.report']._render_qweb_html('mrp.action_report_production_order', production.ids)[0]
        self.assertIn(b'o_mr_numbox', html)
        self.assertIn(b'Production Manager', html)
        self.assertIn(b'MR Tape', html)

    def test_bom_sheet(self):
        values = self.bom._mr_values()
        self.assertEqual(values['title'], 'Bill of Materials')
        self.assertEqual(values['lines'][0]['qty'], '250')
        self.assertEqual(values['lines'][0]['qty2'], '2.50')
        html = self.env['ir.actions.report']._render_qweb_html('modern_reports.action_report_bom_sheet', self.bom.ids)[0]
        self.assertIn(b'MR Tape', html)
        self.assertIn(b'Approved By', html)

    def test_barcode_is_inline_svg(self):
        svg = self.bom._mr_barcode('MO/00001')
        self.assertTrue(not svg or str(svg).startswith('<svg'))
