from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models import aql


@tagged('post_install', '-at_install')
class TestQualityFlow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env['res.partner'].create({'name': 'QM Buyer'})
        cls.mill = cls.env['res.partner'].create({'name': 'QM Mill'})
        cls.style = cls.env['product.product'].create({'name': 'QM Polo', 'is_storable': True, 'default_code': 'POLO-1'})
        cls.button = cls.env['product.product'].create({'name': 'QM Button', 'is_storable': True})
        cls.major = cls.env['qm.defect'].create({'name': 'QM broken stitch', 'code': 'QMT1', 'severity': 'major'})
        cls.critical = cls.env['qm.defect'].create({'name': 'QM needle', 'code': 'QMT2', 'severity': 'critical'})
        cls.stain = cls.env['qm.defect'].create({'name': 'QM stain', 'code': 'QMT3', 'severity': 'minor'})
        cls.gsm = cls.env['qm.test.method'].create({
            'name': 'QM GSM', 'stage': 'fabric', 'result_type': 'value', 'unit': 'g/m²',
            'default_min': 170, 'default_max': 190})
        cls.fastness = cls.env['qm.test.method'].create({
            'name': 'QM fastness', 'stage': 'fabric', 'result_type': 'grade', 'default_min': 4})
        cls.line = cls.env['qm.line'].create({'name': 'QM Line 1', 'target_dhu': 9.0})
        cls.standard = cls.env['qm.standard'].create({
            'name': 'QM Buyer manual',
            'partner_id': cls.buyer.id,
            'aql_major': '2.5', 'aql_minor': '4.0',
            'target_dhu_endline': 4.0, 'target_dhu_inline': 5.0,
            'test_ids': [Command.create({'method_id': cls.gsm.id}), Command.create({'method_id': cls.fastness.id})],
            'defect_ids': [Command.create({'defect_id': cls.stain.id, 'severity': 'major'})],
            'measure_ids': [Command.create({'pom': 'Chest 1/2', 'size': 'M', 'spec': 52, 'tol_minus': 1, 'tol_plus': 1})],
        })

    def _plan(self, **vals):
        return self.env['qm.plan'].create(dict({
            'partner_id': self.buyer.id, 'product_id': self.style.id, 'style_ref': 'POLO-1', 'order_qty': 1000,
        }, **vals))

    def _inspection(self, plan, stage, **vals):
        return self.env['qm.inspection'].create(dict({'plan_id': plan.id, 'stage': stage}, **vals))

    # ------------------------------------------------------------------ AQL tables

    def test_aql_table(self):
        # the classic garment chart: lot 1000, level II -> J, 80 pcs; 2.5 -> 5/6; 4.0 -> 7/8
        letter, sample, limits = aql.sampling(1000, 'II', {'critical': '0', 'major': '2.5', 'minor': '4.0'})
        self.assertEqual((letter, sample), ('J', 80))
        self.assertEqual(limits, {'critical': (0, 1), 'major': (5, 6), 'minor': (7, 8)})
        self.assertEqual(aql.plan('K', '2.5'), (125, 7, 8))
        self.assertEqual(aql.plan('E', '2.5'), (20, 1, 2))
        self.assertEqual(aql.plan('M', '6.5'), (200, 21, 22))
        self.assertEqual(aql.sampling(5, 'II', {'major': '2.5'})[1], 2)

    # ------------------------------------------------------------------ 1. plan

    def test_plan_copies_the_buyer_standard(self):
        plan = self._plan()
        self.assertEqual(plan.standard_id, self.standard, 'the buyer standard is found by the buyer')
        self.assertEqual(plan.target_dhu_endline, 4.0)
        self.assertEqual(plan.test_ids.method_id, self.gsm | self.fastness)
        self.assertEqual(plan.measure_ids.pom, 'Chest 1/2')
        self.assertTrue(plan.check_ids, 'checklists come from the library')
        self.assertFalse(self.standard.test_ids & plan.test_ids, 'the plan has its own copy')
        steps = plan.flow_data
        self.assertEqual(len(steps), 9)
        self.assertEqual([s['status'] for s in steps[1:]], ['todo'] * 8)
        plan.action_approve()
        self.assertEqual(plan.state, 'approved')
        self._inspection(plan, 'cutting')
        self.assertEqual(plan.state, 'running', 'the first inspection starts the production')

    # ------------------------------------------------------------------ 2. incoming

    def test_incoming_materials_on_their_own_sample(self):
        plan = self._plan()
        inspection = self._inspection(plan, 'incoming', vendor_id=self.mill.id, item_ids=[
            Command.create({'product_id': self.button.id, 'received_qty': 5000}),
        ])
        self.assertEqual(inspection.level, plan.incoming_level)
        item = inspection.item_ids
        self.assertEqual((item.sample_size, item.accept, item.reject), (200, 10, 11))
        inspection.action_start()
        inspection.action_all_ok()
        item.defects_found = 10
        self.assertEqual(inspection.result, 'pass')
        item.shade_ok = False
        self.assertEqual(inspection.result, 'fail', 'a wrong colour rejects the material')

    # ------------------------------------------------------------------ 3. fabric

    def test_fabric_points_and_tests(self):
        plan = self._plan()
        inspection = self._inspection(plan, 'fabric')
        self.assertEqual(inspection.test_ids.method_id, self.gsm | self.fastness, 'tests come from the plan')
        inspection.write({'roll_ids': [
            Command.create({'roll_no': 'R1', 'actual_length': 100, 'width': 60, 'points_1': 10, 'points_4': 5}),
        ]})
        roll = inspection.roll_ids
        self.assertEqual(roll.total_points, 30)
        self.assertAlmostEqual(roll.points_per_100, 18.0)
        inspection.action_start()
        gsm = inspection.test_ids.filtered(lambda t: t.method_id == self.gsm)
        fastness = inspection.test_ids - gsm
        gsm.write({'value': 180, 'tested': True})
        fastness.write({'value': 4.5, 'tested': True})
        self.assertEqual(inspection.result, 'pass')
        gsm.value = 160
        self.assertEqual(gsm.result, 'fail')
        self.assertEqual(inspection.result, 'fail', 'a failed test fails the fabric')

    # ------------------------------------------------------------------ 4. cutting

    def test_cutting_defective_panels(self):
        plan = self._plan(cutting_max_pct=2.0)
        inspection = self._inspection(plan, 'cutting', checked_qty=200, defective_qty=3)
        inspection.action_start()
        inspection.action_all_ok()
        self.assertEqual(inspection.max_defect_pct, 2.0)
        self.assertEqual(inspection.result, 'pass')
        inspection.defective_qty = 5
        self.assertEqual(inspection.result, 'fail')
        # a critical checklist item not OK fails it too, whatever the numbers
        inspection.defective_qty = 0
        inspection.check_ids.filtered('critical')[:1].result = 'fail'
        self.assertEqual(inspection.result, 'fail')

    # ------------------------------------------------------------------ 5. inline (traffic light)

    def test_inline_traffic_light(self):
        plan = self._plan()
        employee = self.env['hr.employee'].create({'name': 'QM Operator'})
        inspection = self._inspection(plan, 'inline', line_id=self.line.id, operator_ids=[
            Command.create({'employee_id': employee.id, 'checked_qty': 7, 'defects': 0}),
            Command.create({'operation': 'Side seam', 'checked_qty': 7, 'defects': 1}),
        ])
        self.assertEqual(inspection.target_dhu, 5.0, "the plan's target wins over the line's")
        self.assertEqual(inspection.operator_ids.mapped('color'), ['green', 'yellow'])
        inspection.action_start()
        self.assertEqual(inspection.total_checked, 14)
        self.assertEqual(inspection.result, 'fail', 'DHU 7.14 is over the 5.0 target')
        inspection.target_dhu = 8.0
        self.assertEqual(inspection.result, 'pass')
        inspection.operator_ids[1].defects = 2
        self.assertEqual(inspection.operator_ids[1].color, 'red')
        self.assertEqual(inspection.result, 'fail', 'a red operator fails the round')

    # ------------------------------------------------------------------ 6. end-line

    def test_endline_hours(self):
        plan = self._plan()
        inspection = self._inspection(plan, 'endline', line_id=self.line.id, hour_ids=[
            Command.create({'hour': '1', 'checked_qty': 100, 'defective_qty': 3, 'defects': 3, 'rework_ok_qty': 3}),
            Command.create({'hour': '2', 'checked_qty': 100, 'defective_qty': 2, 'defects': 4}),
        ])
        inspection.action_start()
        inspection.action_all_ok()
        self.assertEqual(inspection.total_checked, 200)
        self.assertAlmostEqual(inspection.dhu, 3.5)
        self.assertAlmostEqual(inspection.fpy, 97.5)
        self.assertEqual(inspection.result, 'pass')
        inspection.action_done()
        self.assertEqual(plan.flow_data[5]['status'], 'pass')

    # ------------------------------------------------------------------ 8. final AQL, alert, re-inspection

    def test_final_aql_alert_and_reinspection(self):
        plan = self._plan()
        inspection = self._inspection(plan, 'final')
        self.assertEqual((inspection.lot_size, inspection.code_letter, inspection.sample_size), (1000, 'J', 80))
        self.assertEqual(inspection.measure_ids.pom, 'Chest 1/2', 'the measurement chart comes from the plan')
        inspection.action_start()
        self.assertEqual(inspection.checked_qty, 80)
        inspection.action_all_ok()
        inspection.write({'defect_ids': [Command.create({'defect_id': self.major.id, 'qty': 4})]})
        self.assertEqual(inspection.result, 'pass')
        # the buyer rates the stain major (defect criteria): 4 + 1 = 5 major, still Ac 5
        inspection.write({'defect_ids': [Command.create({'defect_id': self.stain.id, 'qty': 1})]})
        self.assertEqual(inspection.defect_ids[-1].severity, 'major')
        self.assertEqual(inspection.major_found, 5)
        self.assertEqual(inspection.result, 'pass')
        # a measurement out of tolerance counts as a major: 6 = Re
        inspection.measure_ids.actual = 54
        self.assertEqual(inspection.measure_out, 1)
        self.assertEqual(inspection.result, 'fail')
        inspection.action_done()
        self.assertEqual(inspection.alert_count, 1, 'a failed inspection opens an alert')
        alert = inspection.alert_ids
        self.assertEqual(alert.plan_id, plan)
        self.assertEqual(plan.flow_data[7]['status'], 'fail')
        self.assertTrue(plan.has_failure)
        # re-inspection after rework passes the stage
        action = inspection.action_reinspect()
        again = self.env['qm.inspection'].browse(action['res_id'])
        self.assertEqual((again.origin_id, again.stage, again.plan_id), (inspection, 'final', plan))
        self.assertFalse(again.defect_ids)
        self.assertTrue(all(c.result == 'todo' for c in again.check_ids))
        again.action_start()
        again.action_all_ok()
        again.measure_ids.actual = 52
        again.action_done()
        self.assertEqual(again.result, 'pass')
        self.assertEqual(plan.flow_data[7]['status'], 'pass')
        self.assertFalse(plan.has_failure)

    def test_close_needs_the_sample_and_the_checklist(self):
        plan = self._plan()
        inspection = self._inspection(plan, 'final')
        inspection.action_start()
        inspection.checked_qty = 50
        with self.assertRaises(UserError):
            inspection.action_done()
        inspection.checked_qty = 80
        with self.assertRaises(UserError):
            inspection.action_done()  # checklist not answered
        inspection.action_all_ok()
        inspection.action_done()
        self.assertEqual(inspection.state, 'done')

    # ------------------------------------------------------------------ 9. packing, shipment hold

    def test_packing_cartons(self):
        plan = self._plan()
        inspection = self._inspection(plan, 'packing', carton_total=50)
        self.assertEqual(inspection.cartons_to_open, 8)
        inspection.action_start()
        inspection.action_all_ok()
        inspection.write({'carton_ids': [
            Command.create({'carton_no': str(n), 'qty_expected': 24, 'qty_found': 24}) for n in range(1, 8)
        ]})
        with self.assertRaises(UserError):
            inspection.action_done()  # 7 of 8 cartons
        inspection.write({'carton_ids': [Command.create({'carton_no': '8', 'qty_expected': 24, 'qty_found': 23})]})
        self.assertEqual(inspection.cartons_failed, 1)
        self.assertEqual(inspection.result, 'fail')

    def test_delivery_held_until_final_and_packing_pass(self):
        order = self.env['sale.order'].create({
            'partner_id': self.buyer.id,
            'order_line': [Command.create({'product_id': self.style.id, 'product_uom_qty': 10})],
        })
        self.env['stock.quant']._update_available_quantity(
            self.style, self.env.ref('stock.warehouse0').lot_stock_id, 10)
        order.action_confirm()
        action = order.action_qm_plan()
        plan = self.env['qm.plan'].with_context(**action['context']).create({})
        self.assertEqual(plan.sale_order_id, order)
        self.assertEqual(plan.order_qty, 10)
        plan.action_approve()
        delivery = order.picking_ids
        delivery.move_ids.quantity = 10
        with self.assertRaises(UserError):
            delivery.button_validate()
        for stage, extra in (('final', {}), ('packing', {'carton_total': 1})):
            inspection = self._inspection(plan, stage, **extra)
            self.assertEqual(inspection.plan_id, plan)
            inspection.action_start()
            inspection.action_all_ok()
            if stage == 'final':
                inspection.checked_qty = inspection.sample_size
                inspection.measure_ids.unlink()
            else:
                inspection.write({'carton_ids': [Command.create({'carton_no': '1'})]})
            inspection.action_done()
            self.assertEqual(inspection.result, 'pass')
        self.assertEqual(plan.shipment_status, 'cleared')
        delivery.button_validate()
        self.assertEqual(delivery.state, 'done')
        self.assertEqual(plan.state, 'done', 'the plan is shipped with its last delivery')

    def test_overview_data(self):
        plan = self._plan()
        self._inspection(plan, 'inline', line_id=self.line.id)
        data = self.env['qm.overview'].get_data()
        self.assertEqual(len(data['stages']), 9)
        self.assertTrue(any(p['id'] == plan.id for p in data['plans']))
        self.assertGreaterEqual(data['kpis']['open'], 1)
