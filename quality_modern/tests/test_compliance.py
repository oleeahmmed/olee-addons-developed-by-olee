from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCompliance(TransactionCase):

    def setUp(self):
        super().setUp()
        self.buyer = self.env['res.partner'].create({'name': 'TEST Buyer Compliance'})
        self.plan = self.env['qm.plan'].create({'partner_id': self.buyer.id, 'style_ref': 'CMP-01'})

    def test_metal_check(self):
        Check = self.env['qm.metal.check']
        ok = Check.create({'plan_id': self.plan.id, 'detector': 'MD-1', 'cal_fe': 'pass', 'cal_nfe': 'pass',
                           'cal_sus': 'pass', 'checked_qty': 500})
        self.assertEqual(ok.partner_id, self.buyer)
        self.assertEqual(ok.style_ref, 'CMP-01')
        self.assertTrue(ok.name.startswith('MD/'))
        ok.action_done()
        self.assertEqual(ok.result, 'pass')
        self.assertFalse(ok.alert_id)
        self.assertEqual(self.plan.metal_check_count, 1)

        with self.assertRaises(UserError):
            Check.create({'cal_fe': 'pass'}).action_done()

        bad = Check.create({'plan_id': self.plan.id, 'cal_fe': 'fail', 'cal_nfe': 'pass', 'cal_sus': 'pass',
                            'checked_qty': 300})
        bad.action_done()
        self.assertEqual(bad.result, 'fail')
        self.assertEqual(bad.alert_id.severity, 'critical')
        self.assertEqual(bad.alert_id.plan_id, self.plan)
        self.assertEqual(bad.alert_id.metal_check_id, bad)

        held = Check.create({'cal_fe': 'pass', 'cal_nfe': 'pass', 'cal_sus': 'pass', 'detected_qty': 3,
                             'found_qty': 1})
        held.action_done()
        self.assertEqual(held.result, 'hold')
        self.assertEqual(held.alert_id.affected_qty, 2)

    def test_third_party(self):
        agency = self.env['res.partner'].create({'name': 'TEST Agency'})
        tpi = self.env['qm.third.party'].create({'plan_id': self.plan.id, 'agency_id': agency.id,
                                                 'inspection_type': 'final', 'offered_qty': 1200})
        with self.assertRaises(UserError):
            tpi.action_book()  # no date
        tpi.inspection_date = fields.Date.today()
        tpi.action_book()
        self.assertEqual(tpi.state, 'booked')
        with self.assertRaises(UserError):
            tpi.action_done()  # no result
        tpi.result = 'fail'
        tpi.action_done()
        self.assertEqual(tpi.alert_id.severity, 'critical')
        action = tpi.action_reinspect()
        again = self.env['qm.third.party'].browse(action['res_id'])
        self.assertEqual(again.reinspection_of_id, tpi)
        self.assertEqual(again.result, 'pending')
        self.assertEqual(again.state, 'draft')
        self.assertEqual(self.plan.third_party_count, 2)

    def test_audit_cap(self):
        today = fields.Date.today()
        audit = self.env['qm.audit'].create({
            'title': 'TEST BSCI', 'audit_type': 'social', 'valid_until': today + timedelta(days=30),
            'finding_ids': [
                (0, 0, {'name': 'Fire extinguisher expired', 'area': 'fire', 'severity': 'major',
                        'user_id': self.env.user.id, 'deadline': today + timedelta(days=7)}),
                (0, 0, {'name': 'Overtime records', 'area': 'hours', 'severity': 'minor'}),
            ],
        })
        self.assertEqual(audit.expiry_status, 'soon')
        self.assertIn(audit, self.env['qm.audit'].search([('expiry_status', 'in', ['soon', 'expired'])]))
        self.assertNotIn(audit, self.env['qm.audit'].search([('expiry_status', '=', 'valid')]))
        with self.assertRaises(UserError):
            audit.action_done()  # result pending
        audit.result = 'conditional'
        audit.action_done()
        self.assertEqual(audit.state, 'cap')
        self.assertEqual(audit.open_count, 2)
        first, second = audit.finding_ids
        with self.assertRaises(UserError):
            first.action_mark_done()  # no action written
        (first | second).write({'action': 'Fixed'})
        (first | second).action_mark_done()
        first.action_verify()
        self.assertEqual(audit.state, 'cap')
        second.action_verify()
        self.assertEqual(audit.state, 'closed')
        second.action_reopen()
        self.assertEqual(audit.state, 'cap')
