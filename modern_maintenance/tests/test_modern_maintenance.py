from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestModernMaintenance(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Desk = cls.env['mx.desk']
        cls.machine = cls.env['maintenance.equipment'].create({'name': 'SNL-T01', 'mx_line': 'Line 1'})
        cls.problem = cls.env.ref('modern_maintenance.problem_thread')

    def _open(self):
        return self.env['maintenance.request'].search([
            ('equipment_id', '=', self.machine.id), ('maintenance_type', '=', 'corrective'),
            ('stage_id.done', '=', False)])

    def test_breakdown_flow(self):
        res = self.Desk.report(self.machine.id, self.problem.id, 'Line stopped')
        request = self._open()
        self.assertEqual(len(request), 1)
        self.assertFalse(res['duplicate'])
        self.assertEqual(request.mx_problem_id, self.problem)
        self.assertEqual(request.priority, '3')
        self.assertTrue(request.mx_stopped_at)
        self.assertEqual(self.machine.mx_status, 'down')
        self.assertIn(request.id, [r['id'] for r in res['down']])
        self.assertEqual(res['down'][-1]['location'], 'Line 1')
        tile = next(m for m in res['machines'] if m['id'] == self.machine.id)
        self.assertTrue(tile['down'])
        self.assertEqual(tile['request_id'], request.id)

        # a second tap on the same machine does not create a second breakdown
        again = self.Desk.report(self.machine.id, self.problem.id)
        self.assertTrue(again['duplicate'])
        self.assertEqual(len(self._open()), 1)

        self.Desk.start(request.id)
        self.assertEqual(request.user_id, self.env.user)

        request.mx_stopped_at = fields.Datetime.now() - timedelta(minutes=30)
        res = self.Desk.finish(request.id, 'Changed the needle')
        self.assertTrue(request.stage_id.done)
        self.assertTrue(request.mx_running_at)
        self.assertAlmostEqual(request.mx_downtime, 30, delta=1)
        self.assertEqual(self.machine.mx_status, 'running')
        self.assertNotIn(request.id, [r['id'] for r in res['down']])

        # reopening clears "running again"
        request.stage_id = self.env['maintenance.request']._default_stage()
        self.assertFalse(request.mx_running_at)
        self.assertEqual(self.machine.mx_status, 'down')

    def test_preventive_due_and_done(self):
        request = self.env['maintenance.request'].create({
            'name': 'Oil and clean',
            'equipment_id': self.machine.id,
            'maintenance_type': 'preventive',
            'schedule_date': fields.Datetime.now() - timedelta(days=1),
        })
        self.assertFalse(request.mx_stopped_at)
        self.assertEqual(self.machine.mx_status, 'running')
        data = self.Desk.load()
        row = next(r for r in data['due'] if r['id'] == request.id)
        self.assertTrue(row['late'])
        self.Desk.finish(request.id)
        self.assertTrue(request.stage_id.done)
        self.assertNotIn(request.id, [r['id'] for r in self.Desk.load()['due']])

    def test_load_shape(self):
        data = self.Desk.load()
        self.assertTrue({'machines', 'stats', 'down', 'due', 'problems'} <= set(data))
        self.assertTrue(data['problems'])
        self.assertIn(self.machine.id, [m['id'] for m in data['machines']])

    def test_reliability_notify_and_qr(self):
        member = self.env['res.users'].create({'name': 'TEST mechanic', 'login': 'test_mx_mech'})
        res = self.Desk.report(self.machine.id, self.problem.id)
        request = self._open()
        request.maintenance_team_id.member_ids = [(4, member.id)]
        request._mx_notify_breakdown()
        self.assertIn(member.partner_id, request.message_ids[:1].partner_ids)
        request.mx_stopped_at = request.mx_stopped_at - __import__('datetime').timedelta(minutes=30)
        self.Desk.finish(request.id)
        self.machine.invalidate_recordset()
        self.assertEqual(self.machine.mx_breakdown_count, 1)
        self.assertAlmostEqual(self.machine.mx_mttr, 30, delta=1)
        self.assertIn('/mx/m/%s' % self.machine.id, self.machine._mx_scan_url())
        self.assertTrue(res['down'])
