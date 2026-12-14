from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models import aql


@tagged('post_install', '-at_install')
class TestQualityModern(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # the database's own control points must not add checks to the test receipts
        cls.env['qm.point'].search([]).active = False
        cls.product = cls.env['product.product'].create({'name': 'QM T-Shirt', 'is_storable': True})
        cls.vendor = cls.env['res.partner'].create({'name': 'QM Mill'})
        cls.receipt_type = cls.env.ref('stock.picking_type_in')
        cls.defect_major = cls.env['qm.defect'].create({'name': 'QM broken stitch', 'severity': 'major'})
        cls.defect_critical = cls.env['qm.defect'].create({'name': 'QM needle', 'severity': 'critical'})

    def test_aql_table(self):
        # the classic garment chart: lot 1000, level II -> J, 80 pcs; 2.5 -> 5/6; 4.0 -> 7/8
        letter, sample, limits = aql.sampling(1000, 'II', {'critical': '0', 'major': '2.5', 'minor': '4.0'})
        self.assertEqual((letter, sample), ('J', 80))
        self.assertEqual(limits, {'critical': (0, 1), 'major': (5, 6), 'minor': (7, 8)})
        self.assertEqual(aql.plan('K', '2.5'), (125, 7, 8))
        self.assertEqual(aql.plan('L', '1.5'), (200, 7, 8))
        # arrows: E at 2.5 points down to F (20 pcs, 1/2); M at 6.5 points up to L (21/22)
        self.assertEqual(aql.plan('E', '2.5'), (20, 1, 2))
        self.assertEqual(aql.plan('M', '6.5'), (200, 21, 22))
        # a sample larger than the lot means 100 % inspection
        self.assertEqual(aql.sampling(5, 'II', {'major': '2.5'})[1], 2)
        self.assertEqual(aql.sampling(1, 'III', {'major': '2.5'})[1], 1)

    def test_final_inspection_aql(self):
        inspection = self.env['qm.inspection'].create({
            'inspection_type': 'final', 'lot_size': 1000, 'partner_id': self.vendor.id,
            'product_id': self.product.id,
        })
        self.assertEqual((inspection.code_letter, inspection.sample_size), ('J', 80))
        self.assertEqual((inspection.major_ac, inspection.major_re), (5, 6))
        self.assertEqual(inspection.result, 'pending')
        inspection.action_start()
        self.assertEqual(inspection.checked_qty, 80)
        inspection.write({'defect_ids': [(0, 0, {'defect_id': self.defect_major.id, 'qty': 5})]})
        self.assertEqual(inspection.major_found, 5)
        self.assertEqual(inspection.result, 'pass')
        inspection.write({'defect_ids': [(0, 0, {'defect_id': self.defect_major.id, 'qty': 1})]})
        self.assertEqual(inspection.result, 'fail')
        inspection.defect_ids[-1].unlink()
        inspection.write({'defect_ids': [(0, 0, {'defect_id': self.defect_critical.id, 'qty': 1})]})
        self.assertEqual(inspection.critical_found, 1)
        self.assertEqual(inspection.result, 'fail')
        inspection.action_done()
        self.assertEqual(inspection.state, 'done')
        action = inspection.action_create_alert()
        alert = self.env['qm.alert'].with_context(**action['context']).create({})
        self.assertEqual(alert.inspection_id, inspection)
        self.assertEqual(alert.severity, 'critical')
        self.assertEqual(inspection.alert_count, 1)

    def test_inline_dhu(self):
        line = self.env['qm.line'].create({'name': 'QM Line 1', 'target_dhu': 5.0})
        inspection = self.env['qm.inspection'].create({
            'inspection_type': 'inline', 'line_id': line.id, 'checked_qty': 100, 'defective_pieces': 3,
            'defect_ids': [(0, 0, {'defect_id': self.defect_major.id, 'qty': 4})],
        })
        inspection.action_start()
        self.assertAlmostEqual(inspection.dhu, 4.0)
        self.assertAlmostEqual(inspection.defect_rate, 3.0)
        self.assertEqual(inspection.result, 'pass')
        inspection.write({'defect_ids': [(0, 0, {'defect_id': self.defect_major.id, 'qty': 2})]})
        self.assertEqual(inspection.result, 'fail')

    def test_measurements(self):
        inspection = self.env['qm.inspection'].create({
            'inspection_type': 'final', 'lot_size': 200,
            'measure_ids': [
                (0, 0, {'pom': 'Chest 1/2', 'size': 'M', 'spec': 52, 'tol_minus': 1, 'tol_plus': 1, 'actual': 52.5}),
                (0, 0, {'pom': 'Body length', 'size': 'M', 'spec': 70, 'tol_minus': 1, 'tol_plus': 1, 'actual': 68.5}),
                (0, 0, {'pom': 'Sleeve', 'size': 'M', 'spec': 20, 'tol_minus': 0.5, 'tol_plus': 0.5}),
            ],
        })
        self.assertEqual(inspection.measure_ids.mapped('within_tolerance'), [True, False, True])
        self.assertEqual(inspection.measure_out, 1)

    def test_fabric_four_point(self):
        fabric = self.env['qm.fabric.inspection'].create({
            'partner_id': self.vendor.id, 'width_spec': 60, 'acceptance_points': 40,
            'roll_ids': [
                # 100 yd x 60 in, 10 points -> 10 * 3600 / 6000 = 6.0
                (0, 0, {'roll_no': 'R1', 'actual_length': 100, 'ticket_length': 101, 'width': 60, 'points_1': 2, 'points_4': 2}),
                # 50 yd x 60 in, 40 points -> 48.0 -> rejected
                (0, 0, {'roll_no': 'R2', 'actual_length': 50, 'width': 60, 'points_4': 10}),
            ],
        })
        r1, r2 = fabric.roll_ids
        self.assertEqual(r1.total_points, 10)
        self.assertAlmostEqual(r1.points_per_100, 6.0)
        self.assertAlmostEqual(r1.length_diff, -1.0)
        self.assertEqual(r1.result, 'pass')
        self.assertAlmostEqual(r2.points_per_100, 48.0)
        self.assertEqual(r2.result, 'fail')
        self.assertEqual(fabric.result, 'pending')
        fabric.action_start()
        self.assertEqual(fabric.rejected_rolls, 1)
        self.assertAlmostEqual(fabric.points_per_100, 50 * 3600 / 9000)
        self.assertEqual(fabric.result, 'fail')

    def _receipt(self):
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.receipt_type.id,
            'partner_id': self.vendor.id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.receipt_type.default_location_dest_id.id,
            'move_ids': [(0, 0, {
                'product_id': self.product.id, 'product_uom_qty': 10,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': self.receipt_type.default_location_dest_id.id,
            })],
        })
        picking.action_confirm()
        return picking

    def test_checks_on_receipt_do_not_block_by_default(self):
        point = self.env['qm.point'].create({
            'title': 'QM GSM check', 'picking_type_ids': [(6, 0, self.receipt_type.ids)],
            'test_type': 'measure', 'norm': 160, 'tolerance_min': 155, 'tolerance_max': 165, 'norm_unit': 'gsm',
        })
        picking = self._receipt()
        check = picking.qm_check_ids
        self.assertEqual(len(check), 1)
        self.assertEqual((check.point_id, check.product_id, check.partner_id), (point, self.product, self.vendor))
        self.assertEqual(check.title, 'QM GSM check')
        check.measure = 170
        check.do_measure()
        self.assertEqual(check.quality_state, 'fail')
        # not blocking: Odoo validates as usual
        picking.move_ids.quantity = 10
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    def test_blocking_point(self):
        self.env['qm.point'].create({
            'title': 'QM metal detection', 'picking_type_ids': [(6, 0, self.receipt_type.ids)],
            'test_type': 'pass_fail', 'block_validation': True,
        })
        picking = self._receipt()
        picking.move_ids.quantity = 10
        with self.assertRaises(UserError):
            picking.button_validate()
        picking.qm_check_ids.do_pass()
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    def test_product_filter_and_manual(self):
        other = self.env['product.product'].create({'name': 'QM Other'})
        self.env['qm.point'].create({
            'title': 'QM only other', 'picking_type_ids': [(6, 0, self.receipt_type.ids)],
            'product_ids': [(6, 0, other.ids)],
        })
        self.env['qm.point'].create({
            'title': 'QM manual', 'picking_type_ids': [(6, 0, self.receipt_type.ids)], 'frequency': 'manual',
        })
        picking = self._receipt()
        self.assertFalse(picking.qm_check_ids)

    def test_alert_closing(self):
        alert = self.env['qm.alert'].create({'title': 'QM open seam'})
        self.assertTrue(alert.name.startswith('QA/'))
        self.assertFalse(alert.done)
        alert.stage_id = self.env.ref('quality_modern.stage_done')
        self.assertTrue(alert.done)
        self.assertTrue(alert.date_close)

    def test_picture_periodic_and_disposition(self):
        point = self.env['qm.point'].create({
            'title': 'QM shade photo', 'picking_type_ids': [(6, 0, self.receipt_type.ids)],
            'test_type': 'picture', 'frequency': 'periodic', 'periodic_interval': 1, 'periodic_unit': 'day',
        })
        first = self._receipt()
        check = first.qm_check_ids
        self.assertEqual(check.test_type, 'picture')
        with self.assertRaises(UserError):
            check.do_pass()
        check.picture = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='
        check.do_fail()
        # once a day: the second receipt of the day gets no check
        self.assertFalse(self._receipt().qm_check_ids.filtered(lambda c: c.point_id == point))

        first.move_ids.quantity = 10
        first.button_validate()
        alert = self.env['qm.alert'].create({'title': 'QM wrong shade', 'product_id': self.product.id,
                                             'picking_id': first.id, 'affected_qty': 3, 'check_id': check.id})
        action = alert.action_qm_return()
        self.assertEqual(action['res_model'], 'stock.return.picking')
        self.assertEqual(alert.disposition, 'return')
        scrap_ctx = alert.action_qm_scrap()['context']
        scrap = self.env['stock.scrap'].with_context(**scrap_ctx).create({})
        scrap.action_validate()
        self.assertEqual(alert.scrap_ids, scrap)
        self.assertEqual(scrap.scrap_qty, 3)
        alert.action_qm_rework()
        self.assertEqual(alert.disposition, 'rework')
        self.assertTrue(alert.activity_ids)
