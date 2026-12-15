from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestTechpackQuality(TransactionCase):

    def test_quality_plan_from_techpack(self):
        buyer = self.env['res.partner'].create({'name': 'TPQ Buyer'})
        tp = self.env['tp.techpack'].create({
            'partner_id': buyer.id, 'style_no': 'TPQ-1', 'order_qty': 1200,
            'garment_type_id': self.env.ref('techpack_modern.garment_tee').id,
            'colorway_ids': [(0, 0, {'name': 'Navy'}), (0, 0, {'name': 'White'})],
        })
        action = tp.action_create_quality_plan()
        plan = self.env['qm.plan'].browse(action['res_id'])
        self.assertEqual((plan.techpack_id, plan.partner_id, plan.style_ref, plan.order_qty), (tp, buyer, 'TPQ-1', 1200))
        self.assertEqual(plan.colors, 'Navy, White')
        self.assertTrue(plan.sizes.startswith('XS, S, M'))
        chest_m = plan.measure_ids.filtered(lambda m: m.pom == 'B Chest width' and m.size == 'M')
        self.assertEqual((chest_m.spec, chest_m.tol_minus), (52, 1))
        self.assertEqual(len(plan.measure_ids), 13 * 7)
        self.assertEqual(tp.qm_plan_count, 1)

    def test_needs_spec(self):
        tp = self.env['tp.techpack'].create({'partner_id': self.env.user.partner_id.id, 'style_no': 'TPQ-2'})
        with self.assertRaises(UserError):
            tp.action_create_quality_plan()
