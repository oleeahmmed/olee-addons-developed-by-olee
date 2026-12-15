from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestFinishingPacking(TransactionCase):
    """Finishing receive and output, cartons by assortment, packing list, carton scan, shipment."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env['res.partner'].create({'name': 'PK Buyer', 'is_company': True})
        cls.size_m = cls.env.ref('techpack_modern.size_adult_m')
        cls.size_l = cls.env.ref('techpack_modern.size_adult_l')
        cls.tp = cls.env['tp.techpack'].create({
            'partner_id': cls.buyer.id, 'style_no': 'PK-001', 'garment_type_id': cls.env.ref('techpack_modern.garment_tee').id,
            'size_ids': [Command.set((cls.size_m | cls.size_l).ids)],
            'colorway_ids': [Command.create({'name': 'Navy'})], 'pcs_per_carton': 24,
        })
        cls.navy = cls.tp.colorway_ids
        m, l = str(cls.size_m.id), str(cls.size_l.id)
        cls.tp.breakdown = {'ratio': {m: 2, l: 1}, 'rows': {str(cls.navy.id): {m: 100, l: 50}}}
        cls.order = cls.env['sale.order'].create({'partner_id': cls.buyer.id, 'client_order_ref': 'PO-PK',
                                                  'techpack_ids': [Command.set(cls.tp.ids)]})
        cls.order.action_tp_load_breakdown()
        cls.order.action_confirm()

    def _list(self, assortment):
        plist = self.env['gp.packing.list'].create({'sale_order_id': self.order.id, 'techpack_id': self.tp.id})
        plist.assortment = assortment
        return plist

    def test_order_quantities(self):
        plist = self._list('solid')
        qty = plist._gp_order_quantities()
        self.assertEqual(qty[(self.navy, self.size_m)], 100)
        self.assertEqual(qty[(self.navy, self.size_l)], 50)
        self.assertEqual(plist.pcs_per_carton, 24)

    def test_solid_cartons_and_ranges(self):
        plist = self._list('solid')
        plist.action_generate_cartons()
        self.assertEqual(plist.state, 'packing')
        # M: 4 × 24 + 4 ; L: 2 × 24 + 2
        self.assertEqual(plist.carton_count, 8)
        self.assertEqual(plist.total_qty, 150)
        ranges = plist._gp_carton_ranges()
        self.assertEqual([(r['from'], r['to'], r['per_carton']) for r in ranges],
                         [(1, 4, 24), (5, 5, 4), (6, 7, 24), (8, 8, 2)])
        carton = plist.carton_ids[0]
        self.assertAlmostEqual(carton.gross_weight, 24 * 0.2 + 1.0)
        self.assertAlmostEqual(carton.cbm, 0.072)
        self.assertIn('Navy', plist.check_html)
        # a second list has nothing left
        with self.assertRaises(UserError):
            self._list('solid').action_generate_cartons()
        html = self.env['ir.actions.report']._render_qweb_html('production_modern.action_report_packing_list', plist.ids)[0]
        self.assertIn(b'PK-001', html)
        html = self.env['ir.actions.report']._render_qweb_html('production_modern.action_report_carton_labels',
                                                               plist.carton_ids.ids)[0]
        self.assertIn(plist.carton_ids[0].name.encode(), html)

    def test_ratio_and_mixed(self):
        ratio = self._list('ratio')
        ratio.action_generate_cartons()
        # ratio 2:1 × 8 = M16 L8 per carton, 6 full cartons, then M4 L2 in one carton
        self.assertEqual(ratio.carton_count, 7)
        first = ratio.carton_ids.sorted('carton_no')[0]
        self.assertEqual(sorted(first.line_ids.mapped('qty')), [8, 16])
        self.assertEqual(ratio.carton_ids.sorted('carton_no')[-1].qty, 6)
        ratio.action_cancel()
        mixed = self._list('mixed')
        mixed.action_generate_cartons()
        self.assertEqual(mixed.carton_count, 7)  # 150 / 24 → 6 full + 6
        self.assertEqual(mixed.total_qty, 150)

    def test_scan_pack_and_ship(self):
        plist = self._list('solid')
        plist.action_generate_cartons()
        Carton = self.env['gp.carton']
        first = plist.carton_ids[0]
        result = Carton.gp_carton_scan(first.name)
        self.assertTrue(result['ok'], result['message'])
        self.assertEqual(first.state, 'packed')
        self.assertFalse(Carton.gp_carton_scan(first.name)['ok'])
        plist.action_pack_all()
        self.assertEqual(plist.state, 'packed')
        self.assertEqual(self.order.gp_packed_qty, 150)
        action = plist.action_ship()
        picking = self.env['stock.picking'].browse(action['res_id'])
        self.assertEqual(plist.picking_id, picking)
        self.assertEqual(sum(picking.move_ids.mapped('quantity')), 150)
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(plist.state, 'shipped')

    def test_finished_goods_stock(self):
        """Packed cartons go to the Finished Goods floor through one MO per variant on the order."""
        thread = self.env['product.product'].create({'name': 'PK Thread', 'is_storable': True})
        self.tp.mrp_bom_id = self.env['mrp.bom'].create({
            'product_tmpl_id': self.tp.product_tmpl_id.id, 'product_qty': 100,
            'bom_line_ids': [Command.create({'product_id': thread.id, 'product_qty': 10})]})
        sewing = self.env['stock.location']._gp_floor_location('sewing')
        self.env['stock.quant']._update_available_quantity(thread, sewing, 12)
        plist = self._list('solid')
        plist.action_generate_cartons()
        first = plist.carton_ids.sorted('carton_no')[0]
        first.action_pack()
        self.assertFalse(plist.production_ids, 'nothing posted while the list is open')
        plist.action_pack_all()
        self.assertEqual(plist.state, 'packed')
        self.assertEqual(plist.stocked_qty, 150)
        self.assertEqual(len(plist.production_ids), 2)  # Navy M, Navy L
        self.assertEqual(set(plist.production_ids.mapped('state')), {'done'})
        finished = self.env['stock.location']._gp_floor_location('finished')
        self.assertEqual(set(plist.production_ids.mapped('location_dest_id')), {finished})
        on_floor = sum(self.env['stock.quant'].search([
            ('location_id', '=', finished.id),
            ('product_id', 'in', self.tp.product_tmpl_id.product_variant_ids.ids)]).mapped('quantity'))
        self.assertEqual(on_floor, 150)
        # 15 thread needed, 12 on the sewing floor: what is there is consumed, no negative stock
        self.assertEqual(sum(plist.production_ids.move_raw_ids.filtered(lambda m: m.state == 'done').mapped('quantity')), 12)
        self.assertEqual(self.env['stock.quant']._get_available_quantity(thread, sewing), 0)
        self.env.invalidate_all()
        self.assertEqual(self.order.mrp_production_ids, plist.production_ids)
        self.assertEqual(self.order.tp_produced_qty, 150)
        with self.assertRaises(UserError):
            first.action_unpack()
        with self.assertRaises(UserError):
            plist.action_cancel()
        picking = self.env['stock.picking'].browse(plist.action_ship()['res_id'])
        self.assertEqual(len(plist.production_ids), 2, 'not posted twice')
        picking.button_validate()
        self.assertEqual(plist.state, 'shipped')

    def test_finishing(self):
        cut = self.env['gp.cutting'].create({'techpack_id': self.tp.id, 'colorway_id': self.navy.id,
                                            'sale_order_id': self.order.id})
        sewn, sewing = self.env['gp.bundle'].create([
            {'cutting_id': cut.id, 'bundle_no': 1, 'size_id': self.size_m.id, 'qty': 20, 'state': 'sewn'},
            {'cutting_id': cut.id, 'bundle_no': 2, 'size_id': self.size_m.id, 'qty': 20, 'state': 'sewing'},
        ])
        Entry = self.env['gp.finishing.entry']
        self.assertTrue(Entry.gp_finishing_scan(sewn.name)['ok'])
        self.assertEqual(sewn.state, 'finishing')
        self.assertFalse(Entry.gp_finishing_scan(sewing.name)['ok'], 'not sewn yet')
        received = Entry.search([('bundle_id', '=', sewn.id)])
        self.assertEqual((received.process, received.qty), ('receive', 20))
        Entry.create({'process': 'poly', 'techpack_id': self.tp.id, 'sale_order_id': self.order.id,
                      'colorway_id': self.navy.id, 'size_id': self.size_m.id, 'qty': 18, 'reject_qty': 2})
        self.assertEqual(self.order.gp_finished_qty, 18)
        self.assertEqual(self.tp.gp_finished_qty, 18)
