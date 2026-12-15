from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestGarmentErp(TransactionCase):
    """Tech pack → style variants, Odoo BOM, material bookings → purchase orders, sales order."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env['res.partner'].create({
            'name': 'ERP Buyer', 'is_company': True, 'tp_partner_role': 'buyer', 'tp_commission_pct': 2.0})
        cls.mill = cls.env['res.partner'].create({'name': 'ERP Mill', 'is_company': True})
        cls.tee = cls.env.ref('techpack_modern.garment_tee')
        cls.size_m = cls.env.ref('techpack_modern.size_adult_m')
        cls.size_l = cls.env.ref('techpack_modern.size_adult_l')

    def _techpack(self):
        tp = self.env['tp.techpack'].create({
            'partner_id': self.buyer.id, 'style_no': 'ERP-001', 'style_name': 'Crew tee',
            'garment_type_id': self.tee.id,
            'size_ids': [(6, 0, (self.size_m | self.size_l).ids)],
            'colorway_ids': [(0, 0, {'name': 'Navy', 'hex_color': '#1f3a93'}), (0, 0, {'name': 'White'})],
        })
        navy, white = tp.colorway_ids
        m, l = str(self.size_m.id), str(self.size_l.id)
        tp.breakdown = {'ratio': {}, 'rows': {str(navy.id): {m: 600, l: 400}, str(white.id): {m: 300}}}
        return tp

    def test_style_product_with_variants(self):
        tp = self._techpack()
        tp.action_create_product()
        template = tp.product_tmpl_id
        self.assertEqual(template.tp_item_type, 'finished')
        self.assertEqual(template.tp_techpack_id, tp)
        self.assertEqual(template.tp_buyer_id, self.buyer)
        self.assertEqual(template.product_variant_count, 4, '2 colours × 2 sizes')
        navy_l = tp._tp_variant(tp.colorway_ids[0], self.size_l)
        self.assertEqual(navy_l.default_code, 'ERP-001-NAVY-L')
        # a new colourway adds its variants
        tp.colorway_ids = [(0, 0, {'name': 'Red'})]
        tp.action_create_product()
        self.assertEqual(template.product_variant_count, 6)

    def test_bom_from_techpack(self):
        tp = self._techpack()
        body = tp.bom_ids.filtered(lambda l: l.name == 'Body fabric')
        self.assertTrue(body._tp_per_colourway())
        tp.action_create_bom()
        bom = tp.mrp_bom_id
        self.assertEqual(bom.product_tmpl_id, tp.product_tmpl_id)
        body_lines = bom.bom_line_ids.filtered(lambda l: l.product_id.product_tmpl_id == body.product_id.product_tmpl_id)
        self.assertEqual(len(body_lines), 2, 'one body fabric line per colour')
        self.assertEqual(bom.product_qty, 100)
        self.assertAlmostEqual(body_lines[0].product_qty, round(body.qty_per_pc * 100, 2), places=2)
        self.assertEqual(body.product_id.tp_item_type, 'fabric')
        self.assertEqual(body.product_id.tp_gsm, 160)
        self.assertEqual(len(bom.operation_ids), len(tp.operation_ids.filtered(lambda o: o.smv > 0)))
        # the navy variant explodes to the navy fabric only
        navy_variant = tp._tp_variant(tp.colorway_ids[0], self.size_m)
        navy_body = body_lines.filtered(lambda l: not l._skip_bom_line(navy_variant))
        self.assertEqual(len(navy_body), 1)
        self.assertIn('Navy', navy_body.product_id.display_name)
        # again: lines are rebuilt, not doubled
        count = len(bom.bom_line_ids)
        tp.action_create_bom()
        self.assertEqual(len(tp.mrp_bom_id.bom_line_ids), count)

    def test_bookings_to_purchase(self):
        tp = self._techpack()
        tp.bom_ids.write({'supplier_id': self.mill.id})
        tp.action_generate_bookings()
        bookings = tp.booking_ids
        fabric = bookings.filtered(lambda b: b.booking_type == 'fabric')
        self.assertEqual(len(fabric), 1)
        body = tp.bom_ids.filtered(lambda l: l.name == 'Body fabric')
        navy_line = fabric.line_ids.filtered(lambda l: l.bom_line_id == body and l.color == 'Navy')
        self.assertEqual(navy_line.garment_qty, 1000)
        self.assertAlmostEqual(navy_line.required_qty, round(1000 * body.qty_per_pc, 2))
        self.assertEqual(navy_line.qty, navy_line.required_qty)
        self.assertTrue(bookings.filtered(lambda b: b.booking_type == 'trims'))
        # nothing left to book
        with self.assertRaises(UserError):
            tp.action_generate_bookings()
        # purchase order
        fabric.action_create_po()
        po = fabric.purchase_order_id
        self.assertEqual(fabric.state, 'ordered')
        self.assertEqual(po.partner_id, self.mill)
        self.assertEqual(po.tp_booking_id, fabric)
        self.assertEqual(po.tp_booking_type, 'fabric')
        self.assertEqual(len(po.order_line), len(fabric.line_ids))
        po.button_confirm()
        self.assertAlmostEqual(navy_line.ordered_qty, navy_line.qty, places=2)
        self.assertEqual(navy_line.received_qty, 0)

    def test_knit_inhouse_books_yarn_and_services(self):
        tp = self._techpack()
        body = tp.bom_ids.filtered(lambda l: l.name == 'Body fabric')
        body.write({'yarn_price': 3.2, 'knit_charge': 0.3, 'dye_charge': 1.1})
        tp.action_generate_bookings()
        yarn = tp.booking_ids.filtered(lambda b: b.booking_type == 'yarn')
        services = tp.booking_ids.filtered(lambda b: b.booking_type == 'service')
        self.assertEqual(set(services.mapped('service_kind')), {'knitting', 'dyeing'})
        self.assertFalse(tp.booking_ids.filtered(lambda b: b.booking_type == 'fabric').line_ids.filtered(
            lambda l: l.bom_line_id == body), 'body fabric is not bought finished')
        fabric_kg = 1300 * body.qty_per_pc
        self.assertAlmostEqual(yarn.line_ids.required_qty, round(fabric_kg / 0.9, 2), places=1)
        self.assertEqual(yarn.line_ids.product_id.tp_item_type, 'yarn')
        self.assertEqual(set(services.line_ids.product_id.mapped('type')), {'service'})
        self.assertEqual(len(services.filtered(lambda b: b.service_kind == 'dyeing').line_ids), 2, 'dyeing per colour')

    def test_sales_order_from_breakdown(self):
        tp = self._techpack()
        tp.ex_factory_date = fields.Date.today() + timedelta(days=90)
        order = self.env['sale.order'].create({'partner_id': self.buyer.id, 'client_order_ref': 'B-PO-1',
                                               'techpack_ids': [(6, 0, tp.ids)]})
        self.assertEqual(order.tp_commission_pct, 2.0)
        order.action_tp_load_breakdown()
        self.assertEqual(len(order.order_line), 3)
        self.assertEqual(sum(order.order_line.mapped('product_uom_qty')), 1300)
        self.assertTrue(all(line.tp_techpack_id == tp for line in order.order_line))
        # style, colour and size on each line, and the colour × size matrix of the order
        navy, white = tp.colorway_ids
        navy_l = order.order_line.filtered(lambda l: l.tp_colorway_id == navy and l.tp_size_id == self.size_l)
        self.assertEqual(navy_l.product_uom_qty, 400)
        self.assertEqual(navy_l.tp_style_no, 'ERP-001')
        self.assertEqual(set(order.order_line.mapped('tp_colorway_id.name')), {'Navy', 'White'})
        self.assertIn('ERP-001', order.tp_matrix_html)
        self.assertIn('1300', order.tp_matrix_html)
        order.action_confirm()
        self.assertTrue(order.tp_job_no.startswith('JOB/'))
        self.assertTrue(tp.tna_line_ids, 'TNA plan made at confirmation')
        confirm = tp.tna_line_ids.filtered(lambda l: l.code == 'order_confirm')
        self.assertTrue(confirm.actual_date)
        self.assertEqual(order.tp_garment_qty, 1300)
        self.assertTrue(order.tp_is_garment)
