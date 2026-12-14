from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestFloorQc(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.line = cls.env['qm.line'].create({'name': 'QM Line 7', 'target_dhu': 5.0})
        cls.op_a = cls.env['hr.employee'].create({'name': 'QM Operator Rahima'})
        cls.op_b = cls.env['hr.employee'].create({'name': 'QM Operator Karim'})
        cls.defect = cls.env['qm.defect'].create({'name': 'QM skip stitch', 'severity': 'major'})

    def _round(self, a_defects, b_defects):
        return self.env['qm.tls.round'].create({
            'line_id': self.line.id,
            'check_ids': [
                (0, 0, {'employee_id': self.op_a.id, 'operation': 'Collar attach', 'defect_qty': a_defects}),
                (0, 0, {'employee_id': self.op_b.id, 'operation': 'Side seam', 'defect_qty': b_defects}),
            ],
        })

    def test_traffic_light_colours_and_repeat_red(self):
        first = self._round(2, 1)
        self.assertEqual(first.round_no, 1)
        colours = first.check_ids.sorted('sequence').mapped('color')
        self.assertEqual(sorted(colours), ['red', 'yellow'])
        self.assertEqual(first.line_color, 'red')
        self.assertEqual((first.operator_count, first.red_count, first.yellow_count), (2, 1, 1))
        self.assertAlmostEqual(first.dhu, 3 * 100.0 / 14, places=2)
        self.assertFalse(first.repeat_red_count)
        first.action_done()
        self.assertFalse(first.alert_ids, 'one red round is not an alert yet')

        # next round: same operators, Rahima red again, Karim green
        action = first.action_next_round()
        second = self.env['qm.tls.round'].browse(action['res_id'])
        self.assertEqual(second.round_no, 2)
        self.assertEqual(len(second.check_ids), 2)
        self.assertEqual(set(second.check_ids.mapped('checked_qty')), {7})
        check_a = second.check_ids.filtered(lambda c: c.employee_id == self.op_a)
        check_b = second.check_ids.filtered(lambda c: c.employee_id == self.op_b)
        check_a.defect_qty = 3
        self.assertEqual(check_a.previous_color, 'red')
        self.assertTrue(check_a.repeat_red)
        self.assertEqual(check_b.color, 'green')
        self.assertFalse(check_b.repeat_red)
        second.action_done()
        self.assertEqual(second.repeat_red_count, 1)
        self.assertEqual(len(second.alert_ids), 1)
        self.assertIn('Rahima', second.alert_ids.description)
        self.assertEqual(second.alert_ids.line_id, self.line)

    def test_traffic_light_needs_operators(self):
        empty = self.env['qm.tls.round'].create({'line_id': self.line.id})
        with self.assertRaises(UserError):
            empty.action_done()

    def test_hourly_endline(self):
        sheet = self.env['qm.endline.sheet'].create({'line_id': self.line.id, 'working_hours': 8})
        self.assertEqual(len(sheet.hour_ids), 8)
        self.assertEqual(sheet.target_dhu, 5.0)
        self.assertEqual(sheet.result, 'pending')
        h1, h2 = sheet.hour_ids.sorted('sequence')[:2]
        h1.write({'checked_qty': 100, 'defective_qty': 3, 'defect_count': 4, 'rework_ok_qty': 3})
        self.assertAlmostEqual(h1.dhu, 4.0)
        self.assertAlmostEqual(h1.fpy, 97.0)
        self.assertFalse(h1.over_target)
        h2.write({'checked_qty': 100, 'defective_qty': 6, 'defect_count': 8, 'rework_ok_qty': 4, 'reject_qty': 1})
        self.assertTrue(h2.over_target)
        self.assertEqual((sheet.checked_qty, sheet.defective_qty, sheet.defect_count), (200, 9, 12))
        self.assertAlmostEqual(sheet.dhu, 6.0)
        self.assertAlmostEqual(sheet.fpy, 95.5)
        self.assertAlmostEqual(sheet.defect_rate, 4.5)
        self.assertEqual(sheet.pending_rework_qty, 1)
        self.assertEqual(sheet.result, 'fail')
        sheet.action_add_hour()
        self.assertEqual(len(sheet.hour_ids), 9)
        sheet.write({'defect_ids': [(0, 0, {'defect_id': self.defect.id, 'qty': 5, 'employee_id': self.op_a.id})]})
        self.assertEqual(sheet.logged_defects, 5)
        alert_ctx = sheet.action_create_alert()['context']
        self.assertEqual(alert_ctx['default_defect_id'], self.defect.id)
        sheet.action_done()
        self.assertEqual(sheet.state, 'done')

    def test_needle_register(self):
        ok = self.env['qm.needle.log'].create({
            'employee_id': self.op_a.id, 'machine': 'SNLS-12', 'line_id': self.line.id,
        })
        self.assertFalse(ok.alert_ids)
        ok.action_close()
        self.assertEqual(ok.state, 'closed')
        self.assertEqual(ok.verified_by_id, self.env.user)

        missing = self.env['qm.needle.log'].create({
            'employee_id': self.op_b.id, 'machine': 'OL-03', 'parts_found': 'missing', 'bundle_no': 'B-118',
        })
        self.assertEqual(len(missing.alert_ids), 1)
        self.assertEqual(missing.alert_ids.severity, 'critical')
        with self.assertRaises(UserError):
            missing.action_close()
        missing.garment_action = 'detector'
        missing.action_close()
        self.assertEqual(missing.state, 'closed')

        # found complete at first, then a part turns out to be missing: alert then
        later = self.env['qm.needle.log'].create({'employee_id': self.op_a.id, 'machine': 'FL-01'})
        later.parts_found = 'missing'
        self.assertEqual(len(later.alert_ids), 1)

    def test_metal_detection(self):
        check = self.env['qm.metal.check'].create({'detector': 'MD-1'})
        self.assertEqual(check.result, 'pending')
        check.write({'checked_qty': 500})
        self.assertEqual(check.result, 'fail', 'not calibrated')
        with self.assertRaises(UserError):
            check.action_done()
        check.write({'test_fe': True, 'test_non_fe': True, 'test_sus': True})
        self.assertTrue(check.calibration_ok)
        self.assertEqual(check.result, 'pass')
        check.detected_qty = 1
        self.assertEqual(check.result, 'fail')
        with self.assertRaises(UserError):
            check.action_done()
        check.detected_action = 'found'
        check.action_done()
        self.assertEqual(check.state, 'done')

    def test_quick_entry_endline_taps(self):
        quick = self.env['qm.quick']
        data = quick.load()
        self.assertIn(self.line.id, [line['id'] for line in data['lines']])
        state = quick.endline_state(self.line.id)
        self.assertEqual(quick.endline_state(self.line.id)['id'], state['id'], 'one open sheet per line and day')
        hour_id = state['hours'][0]['id']
        for _i in range(9):
            state = quick.endline_tally(state['id'], hour_id, 'ok')
        defect_2 = self.env['qm.defect'].create({'name': 'QM open seam', 'severity': 'major'})
        state = quick.endline_tally(state['id'], hour_id, 'defect', [self.defect.id])
        state = quick.endline_tally(state['id'], hour_id, 'defect', [self.defect.id, defect_2.id])
        hour = state['hours'][0]
        self.assertEqual((hour['checked'], hour['defective'], hour['defects']), (11, 2, 3))
        sheet = self.env['qm.endline.sheet'].browse(state['id'])
        self.assertEqual(sheet.logged_defects, 3)
        self.assertEqual(state['top'][0], {'id': self.defect.id, 'qty': 2})
        # undo the last piece: counts and the defect lines go back
        state = quick.endline_tally(state['id'], hour_id, 'defect', [self.defect.id, defect_2.id], -1)
        hour = state['hours'][0]
        self.assertEqual((hour['checked'], hour['defective'], hour['defects']), (10, 1, 1))
        self.assertEqual(sheet.defect_ids.mapped('defect_id'), self.defect)
        state = quick.endline_tally(state['id'], hour_id, 'rework_ok')
        self.assertEqual(state['rework_ok'], 1)
        self.assertAlmostEqual(state['dhu'], 10.0)
        added = quick.endline_add_hour(state['id'])
        self.assertEqual(len(added['hours']), len(state['hours']) + 1)

    def test_quick_entry_tls_needle_metal(self):
        quick = self.env['qm.quick']
        res = quick.tls_save(self.line.id, [
            {'employee_id': self.op_a.id, 'operation': 'Collar', 'defects': 2},
            {'employee_id': self.op_b.id, 'operation': 'Hem', 'defects': 0},
            {'employee_id': False, 'defects': 5},
        ], 7)
        self.assertEqual((res['round_no'], res['green'], res['red']), (1, 1, 1))
        state = quick.tls_state(self.line.id)
        self.assertEqual(state['next_round'], 2)
        self.assertEqual([r['employee_id'] for r in state['rows']], [self.op_a.id, self.op_b.id])
        self.assertEqual(state['rows'][0]['last_color'], 'red')
        res = quick.tls_save(self.line.id, [{'employee_id': self.op_a.id, 'defects': 3}], 7)
        self.assertTrue(res['alert'], 'red again raises an alert')

        ok = quick.needle_save({'employee_id': self.op_a.id, 'machine': 'SN-1'})
        self.assertEqual(ok['state'], 'closed')
        bad = quick.needle_save({'employee_id': self.op_b.id, 'machine': 'OL-2', 'missing': True})
        self.assertEqual(bad['state'], 'open')
        self.assertTrue(bad['alert'])

        passed = quick.metal_save({'detector': 'MD-1', 'test_fe': 1, 'test_non_fe': 1, 'test_sus': 1, 'checked_qty': '300'})
        self.assertEqual((passed['result'], passed['state']), ('pass', 'done'))
        failed = quick.metal_save({'detector': 'MD-1', 'test_fe': 1, 'checked_qty': 50})
        self.assertEqual((failed['result'], failed['state'], failed['calibration_ok']), ('fail', 'draft', False))
