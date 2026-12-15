from odoo.tests import tagged

from .test_garment_erp import TestGarmentErp


@tagged('post_install', '-at_install')
class TestGarmentOrderFlow(TestGarmentErp):
    """Inquiry → costing → quotation → order, and the order's analytic account."""

    # the parent's tests run in their own class
    test_style_product_with_variants = None
    test_bom_from_techpack = None
    test_bookings_to_purchase = None
    test_knit_inhouse_books_yarn_and_services = None
    test_sales_order_from_breakdown = None

    def test_inquiry_funnel_and_order_analytic(self):
        lead = self.env['crm.lead'].create({
            'name': 'Crew tee inquiry', 'type': 'opportunity', 'partner_id': self.buyer.id,
            'tp_style_ref': 'ERP-001', 'tp_target_qty': 1300, 'tp_target_fob': 2.5,
        })
        self.assertEqual(lead.tp_funnel_stage, 'inquiry')

        # costing: the tech pack opened from the lead carries its data
        ctx = lead.action_tp_new_techpack()['context']
        self.assertEqual(ctx['default_style_no'], 'ERP-001')
        self.assertEqual(ctx['default_lead_id'], lead.id)
        tp = self._techpack()
        tp.lead_id = lead
        self.assertEqual(lead.tp_funnel_stage, 'costing')
        self.assertEqual(lead.tp_techpack_count, 1)

        # booking made before the order: its purchase gets the job later
        tp.bom_ids.write({'supplier_id': self.mill.id})
        tp.action_generate_bookings()
        fabric = tp.booking_ids.filtered(lambda b: b.booking_type == 'fabric')

        # quotation from the lead takes the tech pack along
        quote_ctx = lead.action_new_quotation()['context']
        order = self.env['sale.order'].with_context(
            {k: v for k, v in quote_ctx.items() if k.startswith('default_') and k != 'default_techpack_ids'}
        ).create({'partner_id': self.buyer.id})
        self.assertEqual(order.opportunity_id, lead)
        self.assertEqual(order.techpack_ids, tp)
        self.assertEqual(lead.tp_funnel_stage, 'quoted')
        order.action_tp_load_breakdown()
        fabric.sale_order_ids = order
        fabric.action_create_po()
        po = fabric.purchase_order_id
        self.assertFalse(po.order_line[0].analytic_distribution, 'no job yet')

        order.action_confirm()
        self.assertEqual(lead.tp_funnel_stage, 'ordered')
        self.assertTrue(lead.tp_ordered_amount > 0)
        account = order.tp_analytic_account_id
        self.assertTrue(account)
        self.assertEqual(account.code, order.tp_job_no)
        self.assertEqual(account.plan_id, self.env.ref('techpack_modern.analytic_plan_orders'))
        key = str(account.id)
        self.assertTrue(all(line.analytic_distribution == {key: 100.0} for line in order.order_line))
        self.assertTrue(all(line.analytic_distribution == {key: 100.0} for line in po.order_line),
                        'the booking purchase joins the job')
        action = order.action_tp_view_pl()
        self.assertEqual(action['domain'], [('account_id', '=', account.id)])
        self.assertEqual(order.tp_pl_margin, 0.0)

    def test_lost_inquiry(self):
        lead = self.env['crm.lead'].create({'name': 'Lost inquiry', 'type': 'opportunity',
                                            'partner_id': self.buyer.id})
        lead.action_set_lost()
        self.assertEqual(lead.tp_funnel_stage, 'lost')
