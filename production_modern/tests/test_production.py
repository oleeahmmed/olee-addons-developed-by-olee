from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestProduction(TransactionCase):
    """Fabric rolls from booking to receipt, 4-point, requisition and issue, cutting and bundles."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env['res.partner'].create({'name': 'GP Buyer', 'is_company': True})
        cls.mill = cls.env['res.partner'].create({'name': 'GP Mill', 'is_company': True})
        cls.size_m = cls.env.ref('techpack_modern.size_adult_m')
        cls.size_l = cls.env.ref('techpack_modern.size_adult_l')
        cls.tp = cls.env['tp.techpack'].create({
            'partner_id': cls.buyer.id, 'style_no': 'GP-001', 'garment_type_id': cls.env.ref('techpack_modern.garment_tee').id,
            'size_ids': [Command.set((cls.size_m | cls.size_l).ids)],
            'colorway_ids': [Command.create({'name': 'Navy'})],
        })
        navy = cls.tp.colorway_ids
        m, l = str(cls.size_m.id), str(cls.size_l.id)
        cls.tp.breakdown = {'ratio': {m: 2, l: 1}, 'rows': {str(navy.id): {m: 400, l: 200}}}
        cls.tp.bom_ids.write({'supplier_id': cls.mill.id})
        cls.tp.action_generate_bookings()
        cls.fabric_booking = cls.tp.booking_ids.filtered(lambda b: b.booking_type == 'fabric')
        cls.body = cls.tp.bom_ids.filtered(lambda l: l.name == 'Body fabric')
        cls.body_line = cls.fabric_booking.line_ids.filtered(lambda l: l.bom_line_id == cls.body)
        cls.fabric = cls.body_line.product_id
        cls.floors = cls.env['stock.location']._gp_ensure_floors()[cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.env.company.id)], limit=1).id]

    def _receive_rolls(self):
        self.fabric_booking.action_create_po()
        po = self.fabric_booking.purchase_order_id
        po.button_confirm()
        picking = po.picking_ids
        move = picking.move_ids.filtered(lambda m: m.product_id == self.fabric)
        move.move_line_ids.unlink()
        rolls = [('R-101', 'A', 80.0, 20.0), ('R-102', 'B', 70.0, 18.0)]
        for name, shade, length, kg in rolls:
            self.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': self.fabric.id,
                'location_id': move.location_id.id, 'location_dest_id': self.floors['fabric_store'].id,
                'lot_name': name, 'quantity': kg, 'gp_shade': shade, 'gp_width': 72, 'gp_gsm': 162,
                'gp_length': length, 'gp_weight': kg,
            })
        picking.move_ids.filtered(lambda m: m != move).write({'quantity': 0})
        picking.with_context(skip_backorder=True, picking_ids_not_to_backorder=picking.ids).button_validate()
        lots = self.env['stock.lot'].search([('name', 'in', ['R-101', 'R-102']), ('product_id', '=', self.fabric.id)])
        return picking, lots.sorted('name')

    def test_floors(self):
        self.assertEqual(set(self.floors), {'fabric_store', 'trims_store', 'cutting', 'sewing', 'finishing', 'finished'})
        wh = self.floors['cutting'].warehouse_id
        self.assertEqual(self.floors['cutting'].location_id, wh.view_location_id, 'WIP beside the stock')
        self.assertEqual(self.floors['fabric_store'].location_id, wh.lot_stock_id)

    def test_rolls_received_and_inspected(self):
        self.assertEqual(self.fabric.tracking, 'lot')
        picking, lots = self._receive_rolls()
        r101 = lots[0]
        self.assertTrue(r101.gp_is_roll)
        self.assertEqual((r101.gp_shade, r101.gp_length, r101.gp_weight, r101.gp_gsm), ('A', 80.0, 20.0, 162.0))
        self.assertEqual(r101.gp_techpack_id, self.tp)
        self.assertEqual(r101.gp_result, 'pending')
        self.assertAlmostEqual(self.body_line.received_qty, 38.0)
        # 4-point inspection on the receipt fills the roll
        plan = self.env['qm.plan'].create({'partner_id': self.buyer.id, 'style_ref': 'GP-001', 'order_qty': 600})
        inspection = self.env['qm.inspection'].create({'plan_id': plan.id, 'stage': 'fabric', 'picking_id': picking.id})
        inspection.write({'roll_ids': [Command.create({'roll_no': 'R-101', 'actual_length': 79, 'width': 72,
                                                       'points_1': 10, 'points_4': 5})]})
        self.assertEqual(inspection.roll_ids.gp_lot_id, r101)
        self.assertEqual(r101.gp_result, 'pass')
        self.assertAlmostEqual(r101.gp_points_per_100, inspection.roll_ids.points_per_100)

    def test_requisition_issue_counts_on_booking(self):
        self._receive_rolls()
        req = self.env['gp.requisition'].create({'techpack_id': self.tp.id, 'section': 'cutting'})
        self.assertEqual(req.location_dest_id, self.floors['cutting'])
        req.action_load_bookings()
        line = req.line_ids.filtered(lambda l: l.product_id == self.fabric)
        self.assertAlmostEqual(line.qty, 38.0)
        with self.assertRaises(UserError):
            req.action_issue()  # not approved
        req.action_request()
        req.action_approve()
        req.action_issue()
        picking = req.picking_id
        self.assertEqual(picking.location_dest_id, self.floors['cutting'])
        picking.move_ids.filtered(lambda m: m.product_id != self.fabric).write({'quantity': 0})
        picking.with_context(skip_backorder=True, picking_ids_not_to_backorder=picking.ids).button_validate()
        self.assertEqual(req.state, 'issued')
        self.body_line.invalidate_recordset()
        self.assertAlmostEqual(self.body_line.issued_qty, 38.0)
        self.assertAlmostEqual(self.body_line.leftover_qty, 0.0)

    def test_cutting_and_bundles(self):
        _picking, lots = self._receive_rolls()
        order = self.env['sale.order'].create({'partner_id': self.buyer.id, 'techpack_ids': [Command.set(self.tp.ids)]})
        cut = self.env['gp.cutting'].create({
            'techpack_id': self.tp.id, 'colorway_id': self.tp.colorway_ids.id, 'sale_order_id': order.id,
            'marker_length': 1.9, 'bundle_size': 20,
        })
        cut.action_load_ratio()
        self.assertEqual(sorted(cut.ratio_ids.mapped('ratio')), [1, 2])
        self.assertEqual(cut.pcs_per_ply, 3)
        with self.assertRaises(UserError):
            cut.action_cut()  # not laying
        cut.action_start()
        cut.lay_ids = [Command.create({'lot_id': lots[0].id, 'plies': 30, 'end_bit': 0.5}),
                       Command.create({'lot_id': lots[1].id, 'plies': 25})]
        a, b = cut.lay_ids.sorted('id')
        self.assertEqual((a.shade, a.roll_length), ('A', 80.0))
        self.assertAlmostEqual(a.used_length, 30 * 2.0)
        self.assertAlmostEqual(a.used_kg, 60 * 20.0 / 80)
        self.assertAlmostEqual(a.balance, 80 - 60 - 0.5)
        self.assertEqual(cut.total_plies, 55)
        self.assertEqual(cut.cut_qty, 165)
        self.assertAlmostEqual(cut.cons_dz_actual, (15.0 + 50 * 18.0 / 70) * 12 / 165, places=3)
        self.assertTrue(cut.cons_dz_costed)
        cut.action_cut()
        self.assertTrue(self.tp.tna_line_ids.filtered(lambda l: l.code == 'cutting').actual_date
                        or not self.tp.tna_line_ids)
        cut.action_make_bundles()
        bundles = cut.bundle_ids
        self.assertEqual(sum(bundles.mapped('qty')), 165)
        m_bundles = bundles.filtered(lambda x: x.size_id == self.size_m)
        self.assertEqual(sum(m_bundles.mapped('qty')), 110)
        # shade A roll: 30 plies × 2 = 60 pcs of M in bundles of 20, numbered 1-20, 21-40, 41-60
        m_a = m_bundles.filtered(lambda x: x.shade == 'A').sorted('bundle_no')
        self.assertEqual([(x.serial_from, x.serial_to) for x in m_a], [(1, 20), (21, 40), (41, 60)])
        self.assertEqual(m_bundles.filtered(lambda x: x.shade == 'B').sorted('bundle_no')[0].serial_from, 61)
        self.assertEqual(len(set(bundles.mapped('name'))), len(bundles))
        self.assertAlmostEqual(lots[0].gp_used_length, 60.5)
        cut.action_send_sewing()
        self.assertEqual(set(bundles.mapped('state')), {'sewing'})
        self.assertEqual(order.gp_cut_qty, 165)
        self.assertEqual(self.tp.gp_cut_qty, 165)
        # reports
        for xmlid, records in (('production_modern.action_report_bundle_cards', bundles),
                               ('production_modern.action_report_lay_sheet', cut)):
            html = self.env['ir.actions.report']._render_qweb_html(xmlid, records.ids)[0]
            self.assertIn(b'GP-001', html)
