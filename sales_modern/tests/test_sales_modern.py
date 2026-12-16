"""Upgrade guard for Sales Modern.

Run after every Odoo update:
    odoo-bin -c odoo.conf -d <db> -u sales_modern --test-tags /sales_modern --stop-after-init

If an Odoo update renames a view, action, field or method this addon relies on,
one of these tests fails and names it, instead of the UI breaking later.
"""
from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.tools import date_utils


@tagged('post_install', '-at_install')
class TestSalesModern(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.SaleOrder = cls.env['sale.order']
        cls.partner = cls.env['res.partner'].create({'name': 'Sales Modern customer', 'email': 'customer@example.com'})
        cls.product = cls.env['product.product'].create({
            'name': 'Sales Modern service',
            'list_price': 100.0,
            'type': 'service',
            'invoice_policy': 'order',
            'taxes_id': [Command.clear()],
        })

    def test_views_and_actions_still_exist(self):
        ids = self.SaleOrder.sales_modern_view_ids()
        optional = {'stage_list'} if 'crm.stage' not in self.env else set()
        missing = sorted(key for key, value in ids.items() if not value and key not in optional)
        self.assertFalse(missing, f"Views no longer found after update: {missing}")
        for xmlid in ('sale.action_view_sale_advance_payment_inv', 'sale.action_sale_config_settings',
                      'sales_team.crm_team_action_config', 'product.product_category_action_form',
                      'sales_team.sales_team_crm_tag_action', 'product.product_pricelist_action2',
                      'account.action_payment_term_form', 'account.action_move_out_invoice'):
            self.assertTrue(self.env.ref(xmlid, raise_if_not_found=False), f"{xmlid} is gone")
        for name in ('overview', 'activities', 'team_activities', 'quotations', 'orders',
                     'to_invoice', 'products', 'deliveries', 'pending_deliveries',
                     'partial_deliveries', 'returns', 'teams', 'salespeople',
                     'sales_targets', 'commissions',
                     'customer_followups', 'customer_visits', 'customer_complaints',
                     'customer_groups', 'customer_credit', 'order_types',
                     'sales_stages', 'approval_rules', 'commission_plans'):
            self.assertEqual(self.env.ref(f'sales_modern.action_{name}').tag, f'sales_modern.{name}')
        self.assertTrue(self.env.ref('sales_modern.action_sm_commission_generate', raise_if_not_found=False))
        self.assertFalse(self.env.ref('sales_modern.action_sales_returns', raise_if_not_found=False))
        # Compile every new & extended Phase 2/3 view architecture to catch broken xpaths/modifiers.
        for model_name, prefix, view_types in (
            ('sm.customer.group', 'cgroup', ('list', 'kanban', 'form', 'search')),
            ('sm.customer.visit', 'visit', ('list', 'kanban', 'calendar', 'form', 'search')),
            ('sm.customer.complaint', 'complaint', ('list', 'kanban', 'form', 'search')),
            ('sm.order.type', 'otype', ('list', 'form', 'search')),
            ('sm.approval.rule', 'arule', ('list', 'form', 'search')),
            ('res.partner', 'credit', ('list', 'search', 'form')),
            ('sm.sales.target', 'target', ('list', 'kanban', 'pivot', 'graph', 'form', 'search')),
            ('sm.commission', 'comm', ('list', 'pivot', 'graph', 'form', 'search')),
            ('sm.commission.plan', 'cplan', ('list', 'form', 'search')),
            ('crm.team.member', 'member', ('list', 'kanban', 'form', 'search')),
        ):
            for vtype in view_types:
                self.env[model_name].get_view(ids[f'{prefix}_{vtype}'], vtype)
        self.env['sm.approval.request'].get_view(view_type='list')
        self.env['sm.approval.request'].get_view(view_type='form')
        self.env['sm.commission.generate'].get_view(view_type='form')
        self.SaleOrder.get_view(ids['order_form'], 'form')
        self.SaleOrder.get_view(ids['quotation_list'], 'list')
        self.SaleOrder.get_view(ids['order_list'], 'list')
        self.SaleOrder.get_view(ids['order_search'], 'search')
        self.env['res.partner'].get_view(view_type='search')
        for field_name in ('sale_id', 'picking_type_code', 'scheduled_date', 'backorder_id'):
            self.assertIn(field_name, self.env['stock.picking']._fields)
        for field_name in ('delivery_status', 'commitment_date', 'sm_order_type_id', 'sm_approval_state'):
            self.assertIn(field_name, self.SaleOrder._fields)
        for field_name in ('credit', 'credit_limit', 'use_partner_credit_limit', 'credit_to_invoice',
                           'sm_customer_group_id', 'sm_credit_hold', 'sm_credit_status'):
            self.assertIn(field_name, self.env['res.partner']._fields)
        report_fields = self.env['sale.report']._fields
        for name in ('price_subtotal', 'untaxed_amount_to_invoice', 'date', 'state', 'product_id',
                     'partner_id', 'company_id', 'order_reference', 'team_id'):
            self.assertIn(name, report_fields, f"sale.report.{name} is gone")

    def test_lives_inside_the_sales_app(self):
        """The Sales app opens on Overview ▸ Sales Dashboard and follows the structured menu tree."""
        root = self.env.ref('sale.sale_menu_root')
        for removed in ('sales_modern.menu_dashboard', 'sales_modern.action_dashboard',
                        'sales_modern.menu_sell', 'sales_modern.menu_catalog'):
            self.assertFalse(self.env.ref(removed, raise_if_not_found=False), f"{removed} still exists")

        groups = [
            self.env.ref(f'sales_modern.{xmlid}')
            for xmlid in ('menu_overview_group', 'menu_operations', 'menu_delivery',
                          'menu_team', 'menu_customer_mgmt', 'menu_config')
        ]
        for menu in groups:
            self.assertEqual(menu.parent_id, root)
        self.assertEqual([m.id for m in groups], [m.id for m in sorted(groups, key=lambda m: m.sequence)])

        expected_children = {
            'menu_overview_group': ['menu_overview', 'menu_activities'],
            'menu_operations': [
                'menu_quotations', 'menu_orders', 'menu_customers', 'menu_products',
                'menu_pricelists', 'menu_to_invoice', 'menu_invoices',
            ],
            'menu_delivery': [
                'menu_deliveries', 'menu_pending_deliveries', 'menu_partial_deliveries', 'menu_sales_returns',
            ],
            'menu_team': [
                'menu_salespeople', 'menu_teams', 'menu_sales_targets',
                'menu_team_activities', 'menu_commissions',
            ],
            'menu_customer_mgmt': [
                'menu_customer_followups', 'menu_customer_visits', 'menu_customer_complaints',
                'menu_customer_groups', 'menu_customer_credit',
            ],
            'menu_config': [
                'menu_config_settings', 'menu_config_teams', 'menu_order_types',
                'menu_payment_terms', 'menu_sales_stages', 'menu_approval_rules',
                'menu_commission_plans',
            ],
        }
        for parent_id, child_ids in expected_children.items():
            parent = self.env.ref(f'sales_modern.{parent_id}')
            children = [self.env.ref(f'sales_modern.{cid}') for cid in child_ids]
            for child in children:
                self.assertEqual(child.parent_id, parent, f"{child.name} not under {parent.name}")
            self.assertEqual([c.id for c in children], [c.id for c in sorted(children, key=lambda c: c.sequence)])

        overview = self.env.ref('sales_modern.menu_overview')
        self.assertEqual(overview.name, 'Sales Dashboard')
        self.assertEqual(overview.action.tag, 'sales_modern.overview')

        stock_user = self.env.ref('stock.group_stock_user')
        salesman = self.env.ref('sales_team.group_sale_salesman')
        system = self.env.ref('base.group_system')
        for xmlid in ('menu_deliveries', 'menu_pending_deliveries', 'menu_sales_returns'):
            self.assertIn(stock_user, self.env.ref(f'sales_modern.{xmlid}').group_ids)
        self.assertIn(salesman, self.env.ref('sales_modern.menu_partial_deliveries').group_ids)
        self.assertIn(system, self.env.ref('sales_modern.menu_config_settings').group_ids)
        self.assertIn(salesman, self.env.ref('sales_modern.menu_customer_followups').group_ids)
        self.assertIn(salesman, self.env.ref('sales_modern.menu_customer_visits').group_ids)
        self.assertIn(stock_user, self.env.ref('sales_modern.menu_customer_complaints').group_ids)
        self.assertIn(salesman, self.env.ref('sales_modern.menu_customer_groups').group_ids)
        self.assertIn(salesman, self.env.ref('sales_modern.menu_customer_credit').group_ids)

        reqs = self.env['ir.ui.menu']._mt_menu_requirements()
        self.assertEqual(reqs.get('sales_modern.menu_sales_stages'), 'crm.stage' in self.env)

        menus = self.env['ir.ui.menu'].load_web_menus(False)
        self.assertFalse(menus[root.id].get('actionID'))
        for xmlid in ('sale.sale_order_menu', 'sale.menu_sale_report', 'sale.menu_sale_config'):
            self.assertEqual(self.env.ref(xmlid).parent_id, root, f"{xmlid} moved")
        self.assertFalse(self.env['ir.module.module'].search([('name', '=', 'sales_modern')]).application)

    def test_overview_data(self):
        """The overview aggregates live Sales records and returns every dashboard section."""
        quote = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 2})],
        })
        order = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 3})],
        })
        order.action_confirm()

        data = self.env['sm.overview'].get_data()
        self.assertEqual(data['currency']['code'], self.env.company.currency_id.name)
        self.assertEqual({stage['key'] for stage in data['stages']}, {'draft', 'sent', 'sale', 'to_invoice'})
        self.assertGreaterEqual(data['kpis']['quotations_open'], 1)
        self.assertGreaterEqual(data['kpis']['orders_month'], 1)
        self.assertTrue(any(row['id'] == quote.id for row in data['orders']))
        self.assertTrue(any(row['id'] == order.id for row in data['orders']))
        for section in ('attention', 'products', 'customers', 'months', 'cashflow',
                        'teams', 'salespersons', 'receivables', 'loss_orders', 'flags'):
            self.assertIn(section, data)
        for key in ('revenue_period', 'invoiced_month', 'collected_month', 'collection_rate',
                    'pending_deliveries', 'late_deliveries', 'partial_deliveries',
                    'receivable_total', 'overdue_receivable', 'overdue_invoice_count',
                    'margin_month', 'margin_pct', 'loss_orders_count',
                    'forecast_next_month', 'forecast_raw', 'avg_monthly_3m',
                    'pending_approvals', 'credit_hold_count', 'open_complaints', 'targets_behind'):
            self.assertIn(key, data['kpis'])
        self.assertEqual(len(data['months']), 6)
        self.assertEqual(len(data['cashflow']), 6)
        self.assertIsInstance(data['can_see_teams'], bool)

    def test_standard_flow_and_team_cards(self):
        """Quotation → send → confirm with Odoo's own methods, then the team cards."""
        order = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 2})],
        })
        self.assertEqual(order.order_line.price_unit, 100)
        self.assertEqual(order.action_quotation_send()['res_model'], 'mail.compose.message')
        self.SaleOrder.create({'partner_id': self.partner.id,
                               'order_line': [(0, 0, {'product_id': self.product.id})]})
        order.action_confirm()
        self.assertEqual(order.state, 'sale')

        team = self.env['crm.team'].create({'name': 'Sales Modern team'})
        self.SaleOrder.create({'partner_id': self.partner.id, 'team_id': team.id,
                               'order_line': [(0, 0, {'product_id': self.product.id})]})
        team.invalidate_recordset()
        self.assertEqual(team.sales_modern_quotation_count, 1)
        self.assertEqual(team.sales_modern_open_quotations()['context'], {'sales_modern_team_id': team.id})
        kanban = self.env.ref('sales_modern.crm_team_kanban_sales_modern')
        self.env['crm.team'].get_view(kanban.id, 'kanban')

    def test_modern_document_layout(self):
        """The Modern layout is a real Odoo document layout and renders a sales order PDF/HTML."""
        layout = self.env.ref('sales_modern.report_layout_modern')
        self.assertEqual(layout.view_id, self.env.ref('sales_modern.external_layout_modern'))
        self.env.company.external_report_layout_id = layout.view_id
        order = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 3})],
        })
        html, _ = self.env['ir.actions.report']._render_qweb_html('sale.action_report_saleorder', order.ids)
        html = html.decode()
        for marker in ('o_report_layout_modern', 'o_ml_company_name', order.name):
            self.assertIn(marker, html)

    def test_customer_groups_and_credit_overview(self):
        """Customer groups, effective credit limit precedence, exposure status, search, and credit hold."""
        term = self.env['account.payment.term'].create({'name': 'SM Net Test'})
        existing_term = self.env['account.payment.term'].create({'name': 'SM Existing Term'})
        group = self.env['sm.customer.group'].create({
            'name': 'Dealers Test',
            'code': 'DLR',
            'payment_term_id': term.id,
            'default_credit_limit': 500.0,
        })
        dealer = self.env['res.partner'].create({'name': 'Dealer One', 'is_company': True, 'customer_rank': 1})
        with Form(dealer) as form:
            form.sm_customer_group_id = group
        self.assertEqual(dealer.property_payment_term_id, term)
        self.assertEqual(group.partner_count, 1)
        self.assertEqual(group.action_view_partners()['domain'], [('sm_customer_group_id', '=', group.id)])

        # Onchange keeps an existing payment term untouched.
        dealer2 = self.env['res.partner'].create({
            'name': 'Dealer Two',
            'is_company': True,
            'property_payment_term_id': existing_term.id,
        })
        with Form(dealer2) as form:
            form.sm_customer_group_id = group
        self.assertEqual(dealer2.property_payment_term_id, existing_term)

        # Effective credit limit falls back to group default when individual limit is unset.
        dealer.invalidate_recordset()
        self.assertEqual(dealer.sm_credit_limit, 500.0)
        self.assertEqual(dealer.sm_credit_status, 'safe')

        # Uninvoiced confirmed orders count toward exposure (near_limit at >= 80%, over_limit > 100%).
        so1 = self.SaleOrder.create({
            'partner_id': dealer.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 4, 'price_unit': 100.0})],
        })
        so1.action_confirm()
        dealer.invalidate_recordset()
        self.assertEqual(dealer.sm_credit_status, 'near_limit')
        self.assertAlmostEqual(dealer.sm_credit_utilization, 80.0)

        so2 = self.SaleOrder.create({
            'partner_id': dealer.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 2, 'price_unit': 100.0})],
        })
        so2.action_confirm()
        dealer.invalidate_recordset()
        self.assertEqual(dealer.sm_credit_status, 'over_limit')
        self.assertIn(dealer, self.env['res.partner'].search([('sm_credit_status', '=', 'over_limit')]))

        # Individual partner credit limit overrides group default.
        dealer.sudo().write({'use_partner_credit_limit': True, 'credit_limit': 2000.0})
        dealer.invalidate_recordset()
        self.assertEqual(dealer.sm_credit_limit, 2000.0)
        self.assertEqual(dealer.sm_credit_status, 'safe')

        # Credit hold blocks confirming without an approval rule; ordinary salesperson cannot toggle it.
        salesman = new_test_user(self.env, login='sm_exec_credit', groups='base.group_user,sales_team.group_sale_salesman')
        with self.assertRaises(AccessError):
            dealer.with_user(salesman).write({'sm_credit_hold': True})
        dealer.write({'sm_credit_hold': True, 'sm_credit_hold_reason': 'Overdue review'})
        dealer.invalidate_recordset()
        self.assertEqual(dealer.sm_credit_status, 'hold')
        blocked = self.SaleOrder.create({
            'partner_id': dealer.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 1, 'price_unit': 50.0})],
        })
        with self.assertRaises(UserError):
            blocked.action_confirm()

        # A credit-limit approval rule allows confirming a held customer's order once approved.
        mgr_group = self.env.ref('sales_team.group_sale_manager')
        self.env['sm.approval.rule'].create({
            'name': 'Credit Override Test',
            'on_credit_exceeded': True,
            'approver_group_id': mgr_group.id,
            'notify_approvers': False,
        })
        blocked.action_confirm()
        self.assertEqual(blocked.sm_approval_state, 'pending')
        blocked.action_sm_approve()
        blocked.action_confirm()
        self.assertEqual(blocked.state, 'sale')

    def test_customer_visits_and_complaints(self):
        """Visit and complaint sequences, state transitions, and partner smart-button counts."""
        visit = self.env['sm.customer.visit'].create({
            'partner_id': self.partner.id,
            'summary': 'Quarterly dealer review',
            'purpose': 'follow_up',
        })
        self.assertTrue(visit.name.startswith('VIS/'))
        self.assertEqual(visit.state, 'planned')
        self.assertEqual(visit.action_create_quotation()['context']['default_partner_id'], self.partner.id)
        visit.action_complete()
        self.assertEqual(visit.state, 'done')
        self.assertTrue(visit.completed_date)
        visit.action_reset_planned()
        self.assertEqual(visit.state, 'planned')
        visit.action_cancel()
        self.assertEqual(visit.state, 'cancel')

        complaint = self.env['sm.customer.complaint'].create({
            'partner_id': self.partner.id,
            'subject': 'Damaged carton',
            'category': 'damage',
            'priority': '3',
        })
        self.assertTrue(complaint.name.startswith('CMP/'))
        self.assertEqual(complaint.state, 'new')
        complaint.action_investigate()
        self.assertEqual(complaint.state, 'investigating')
        complaint.action_resolve()
        self.assertEqual(complaint.state, 'resolved')
        self.assertTrue(complaint.date_resolved)
        complaint.action_close()
        self.assertEqual(complaint.state, 'closed')
        complaint.action_reopen()
        self.assertEqual(complaint.state, 'investigating')
        complaint.action_cancel()
        self.assertEqual(complaint.state, 'cancel')

        self.partner.invalidate_recordset()
        self.assertEqual(self.partner.sm_visit_count, 1)
        self.assertEqual(self.partner.sm_complaint_count, 1)

    def test_order_types_and_approval_workflow(self):
        """Order type sequence/defaults, approval rule validation, 2-step approval, reset, and batch confirm."""
        seq = self.env['ir.sequence'].create({
            'name': 'Export SO Test',
            'prefix': 'EXP/%(year)s/',
            'padding': 4,
            'company_id': False,
        })
        term = self.env['account.payment.term'].create({'name': 'Export LC'})
        otype = self.env['sm.order.type'].create({
            'name': 'Export',
            'code': 'EXP',
            'sequence_id': seq.id,
            'payment_term_id': term.id,
        })
        exp_order = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'sm_order_type_id': otype.id,
        })
        self.assertTrue(exp_order.name.startswith('EXP/'))
        exp_order._onchange_sm_order_type_id()
        self.assertEqual(exp_order.payment_term_id, term)

        Rule = self.env['sm.approval.rule']
        mgr_group = self.env.ref('sales_team.group_sale_manager')
        with self.assertRaises(ValidationError):
            Rule.create({'name': 'No trigger', 'approver_group_id': mgr_group.id})
        with self.assertRaises(ValidationError):
            Rule.create({'name': 'No approver', 'min_amount': 100.0})

        salesman = new_test_user(self.env, login='sm_exec_appr', groups='base.group_user,sales_team.group_sale_salesman')
        director = new_test_user(self.env, login='sm_dir_appr', groups='base.group_user,sales_team.group_sale_salesman_all_leads')
        manager = new_test_user(self.env, login='sm_mgr_appr', groups='base.group_user,sales_team.group_sale_manager')

        rule1 = Rule.create({
            'name': 'Manager >= 500',
            'sequence': 10,
            'min_amount': 500.0,
            'approver_group_id': mgr_group.id,
            'notify_approvers': False,
        })
        Rule.create({
            'name': 'Director >= 1000',
            'sequence': 20,
            'min_amount': 1000.0,
            'approver_user_id': director.id,
            'notify_approvers': False,
        })
        disc_rule = Rule.create({
            'name': 'Export Discount > 5%',
            'sequence': 15,
            'order_type_ids': [Command.link(otype.id)],
            'check_discount': True,
            'max_discount_pct': 5.0,
            'approver_group_id': mgr_group.id,
            'notify_approvers': False,
        })
        self.assertEqual(otype.approval_rule_count, 1)
        self.assertEqual(otype.action_view_approval_rules()['domain'], [('order_type_ids', 'in', otype.id)])

        # Batch confirm: small order confirms immediately; big order routes to pending approval.
        small = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 2, 'price_unit': 100.0})],
        })
        big = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'user_id': salesman.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 12, 'price_unit': 100.0})],
        })
        (small | big).action_confirm()
        self.assertEqual(small.state, 'sale')
        self.assertEqual(big.state, 'draft')
        self.assertEqual(big.sm_approval_state, 'pending')
        self.assertEqual(len(big.sm_approval_request_ids), 2)
        self.assertEqual(rule1.request_count, 1)

        # Cannot confirm while pending; unauthorized user cannot approve or forge request state.
        with self.assertRaises(UserError):
            big.action_confirm()
        with self.assertRaises(AccessError):
            big.with_user(salesman).action_sm_approve()
        with self.assertRaises(AccessError):
            big.sm_approval_request_ids[0].with_user(salesman).write({'state': 'approved'})
        # Director cannot skip step 1 (sequence 10).
        with self.assertRaises(AccessError):
            big.with_user(director).action_sm_approve()

        # Step 1 (manager) then step 2 (director).
        big.with_user(manager).action_sm_approve()
        self.assertEqual(big.sm_approval_state, 'pending')
        big.with_user(director).action_sm_approve()
        self.assertEqual(big.sm_approval_state, 'approved')

        # Editing commercial terms after approval invalidates approval.
        big.order_line.write({'price_unit': 110.0})
        self.assertEqual(big.sm_approval_state, 'none')

        # Resubmit returns notification on single order; reject cancels remaining pending requests.
        res = big.action_confirm()
        self.assertEqual(res.get('tag'), 'display_notification')
        self.assertEqual(big.sm_approval_state, 'pending')
        big.with_user(manager).action_sm_reject()
        self.assertEqual(big.sm_approval_state, 'rejected')
        self.assertFalse(big.sm_approval_request_ids.filtered(lambda r: r.state == 'pending'))

        # Re-approve both steps, then confirm succeeds.
        big.action_sm_request_approval()
        big.with_user(manager).action_sm_approve()
        big.with_user(director).action_sm_approve()
        big.action_confirm()
        self.assertEqual(big.state, 'sale')

        # Discount rule triggers only on matching order type; _action_cancel clears pending requests.
        exp_order.write({
            'order_line': [Command.create({
                'product_id': self.product.id, 'product_uom_qty': 1, 'price_unit': 100.0, 'discount': 10.0,
            })],
        })
        exp_order.action_confirm()
        self.assertEqual(exp_order.sm_approval_state, 'pending')
        self.assertEqual(exp_order.sm_approval_request_ids.rule_id, disc_rule)
        exp_order._action_cancel()
        self.assertEqual(exp_order.state, 'cancel')
        self.assertEqual(exp_order.sm_approval_state, 'none')
        self.assertFalse(exp_order.sm_approval_request_ids.filtered(lambda r: r.state == 'pending'))

    def test_phase3_targets_and_team_menu_visibility(self):
        """Sales Targets compute live actuals, block overlaps, and enforce menu/record rules."""
        salesman_a = new_test_user(self.env, login='sm_p3_a', groups='sales_team.group_sale_salesman')
        salesman_b = new_test_user(self.env, login='sm_p3_b', groups='sales_team.group_sale_salesman')
        manager = new_test_user(self.env, login='sm_p3_mgr', groups='sales_team.group_sale_manager')
        accountant = new_test_user(self.env, login='sm_p3_acc', groups='account.group_account_invoice')

        # Menu group visibility: Sales Team parent opens to salesman/accountant; manager-only leaves stay restricted.
        menu_team = self.env.ref('sales_modern.menu_team')
        menu_sp = self.env.ref('sales_modern.menu_salespeople')
        menu_targets = self.env.ref('sales_modern.menu_sales_targets')
        menu_comm = self.env.ref('sales_modern.menu_commissions')
        grp_salesman = self.env.ref('sales_team.group_sale_salesman')
        grp_manager = self.env.ref('sales_team.group_sale_manager')
        grp_inv = self.env.ref('account.group_account_invoice')
        self.assertIn(grp_salesman, menu_team.group_ids)
        self.assertIn(grp_inv, menu_team.group_ids)
        self.assertEqual(menu_sp.group_ids, grp_manager)
        self.assertIn(grp_salesman, menu_targets.group_ids)
        self.assertIn(grp_inv, menu_comm.group_ids)
        self.assertTrue(menu_targets.group_ids <= grp_salesman)

        today = fields.Date.context_today(self)
        m_start = date_utils.start_of(today, 'month')
        m_end = date_utils.end_of(today, 'month')
        team = self.env['crm.team'].create({'name': 'SM P3 Team', 'user_id': salesman_a.id})
        member_a = self.env['crm.team.member'].create({'crm_team_id': team.id, 'user_id': salesman_a.id})
        member_b = self.env['crm.team.member'].create({'crm_team_id': team.id, 'user_id': salesman_b.id})

        # Confirm one order for salesman_a (500) and one quotation (200, excluded from confirmed).
        order = self.SaleOrder.create({
            'partner_id': self.partner.id,
            'user_id': salesman_a.id,
            'team_id': team.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 5, 'price_unit': 100.0})],
        })
        order.action_confirm()
        self.SaleOrder.create({
            'partner_id': self.partner.id,
            'user_id': salesman_a.id,
            'team_id': team.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 2, 'price_unit': 100.0})],
        })

        Target = self.env['sm.sales.target']
        t_a = Target.create({
            'target_scope': 'user',
            'user_id': salesman_a.id,
            'metric': 'confirmed',
            'period_type': 'monthly',
            'date_from': m_start,
            'date_to': m_end,
            'target_amount': 400.0,
        })
        t_b = Target.create({
            'target_scope': 'user',
            'user_id': salesman_b.id,
            'metric': 'confirmed',
            'period_type': 'monthly',
            'date_from': m_start,
            'date_to': m_end,
            'target_amount': 400.0,
        })
        t_team = Target.create({
            'target_scope': 'team',
            'team_id': team.id,
            'metric': 'confirmed',
            'period_type': 'monthly',
            'date_from': m_start,
            'date_to': m_end,
            'target_amount': 1000.0,
        })

        self.assertAlmostEqual(t_a.achieved_amount, 500.0)
        self.assertEqual(t_a.remaining_amount, 0.0)
        self.assertAlmostEqual(t_a.variance_amount, 100.0)
        self.assertEqual(t_a.progress_status, 'achieved')
        self.assertAlmostEqual(t_team.achieved_amount, 500.0)
        self.assertIn(t_a.id, Target.search([('progress_status', '=', 'achieved')]).ids)
        self.assertNotIn(t_a.id, Target.search([('progress_status', '!=', 'achieved')]).ids)

        # Overlapping same-period target is blocked; yearly target for same metric is allowed.
        with self.assertRaises(ValidationError):
            Target.create({
                'target_scope': 'user',
                'user_id': salesman_a.id,
                'metric': 'confirmed',
                'period_type': 'monthly',
                'date_from': m_start,
                'date_to': m_end,
                'target_amount': 300.0,
            })
        t_year = Target.create({
            'target_scope': 'user',
            'user_id': salesman_a.id,
            'metric': 'confirmed',
            'period_type': 'yearly',
            'date_from': date_utils.start_of(today, 'year'),
            'date_to': date_utils.end_of(today, 'year'),
            'target_amount': 5000.0,
        })
        self.assertTrue(t_year.id)

        # Record rules: salesman_a sees own + led team target, not salesman_b's; cannot create.
        seen_a = Target.with_user(salesman_a).search([('id', 'in', (t_a | t_b | t_team).ids)])
        self.assertEqual(seen_a, t_a | t_team)
        seen_b = Target.with_user(salesman_b).search([('id', 'in', (t_a | t_b | t_team).ids)])
        self.assertEqual(seen_b, t_b)
        self.assertFalse(Target.with_user(salesman_a).has_access('create'))
        self.assertFalse(Target.with_user(accountant).has_access('read'))

        # Enriched crm.team.member stats prefer shortest active target (monthly 400 over yearly 5000)
        # and zero out other users for non-managers.
        member_a_mgr = member_a.with_user(manager)
        member_a_mgr.invalidate_recordset()
        self.assertAlmostEqual(member_a_mgr.sm_month_sold, 500.0)
        self.assertEqual(member_a_mgr.sm_quotation_count, 1)
        self.assertAlmostEqual(member_a_mgr.sm_target_amount, 400.0)
        self.assertAlmostEqual(member_a_mgr.sm_target_pct, 125.0)
        member_a_as_b = member_a.with_user(salesman_b)
        member_a_as_b.invalidate_recordset()
        self.assertEqual(member_a_as_b.sm_month_sold, 0.0)
        self.assertEqual(member_a_as_b.sm_target_amount, 0.0)
        self.assertTrue(member_b.action_sm_view_targets()['res_model'] == 'sm.sales.target')

        # State transitions
        t_b.action_close()
        self.assertEqual(t_b.state, 'closed')
        t_b.action_draft()
        self.assertEqual(t_b.state, 'draft')
        t_b.action_activate()
        self.assertEqual(t_b.state, 'active')

    def test_phase3_commission_plans_workflow_and_security(self):
        """Commission plans compute flat/tiered rates; wizard, workflow and confidentiality hold."""
        salesman_a = new_test_user(self.env, login='sm_c_a', groups='sales_team.group_sale_salesman')
        salesman_all = new_test_user(self.env, login='sm_c_all', groups='sales_team.group_sale_salesman_all_leads')
        manager = new_test_user(self.env, login='sm_c_mgr', groups='sales_team.group_sale_manager')
        accountant = new_test_user(self.env, login='sm_c_acc', groups='account.group_account_invoice')

        Plan = self.env['sm.commission.plan']
        flat = Plan.create({'name': 'Flat 5%', 'basis': 'confirmed', 'rate_type': 'flat', 'flat_rate': 5.0})
        self.assertEqual(flat._compute_commission_amount(1000.0), (5.0, 50.0))
        self.assertEqual(flat._compute_commission_amount(0.0), (0.0, 0.0))

        # Min achievement gate
        gated = Plan.create({
            'name': 'Gated', 'basis': 'confirmed', 'rate_type': 'flat',
            'flat_rate': 5.0, 'min_achievement_pct': 80.0,
        })
        self.assertEqual(gated._compute_commission_amount(1000.0, 75.0), (0.0, 0.0))
        self.assertEqual(gated._compute_commission_amount(1000.0, 80.0), (5.0, 50.0))

        # Tiered by amount: retroactive vs progressive
        retro = Plan.create({
            'name': 'Retro', 'basis': 'confirmed', 'rate_type': 'tiered_amount', 'tier_mode': 'retroactive',
            'tier_ids': [Command.create({'threshold': 0, 'rate': 2.0}), Command.create({'threshold': 1000, 'rate': 5.0})],
        })
        self.assertEqual(retro._compute_commission_amount(1500.0), (5.0, 75.0))
        prog = Plan.create({
            'name': 'Prog', 'basis': 'confirmed', 'rate_type': 'tiered_amount', 'tier_mode': 'progressive',
            'tier_ids': [Command.create({'threshold': 0, 'rate': 2.0}), Command.create({'threshold': 1000, 'rate': 5.0})],
        })
        # 1000 * 2% + 500 * 5% = 20 + 25 = 45 (3.0%)
        self.assertEqual(prog._compute_commission_amount(1500.0), (3.0, 45.0))

        # Tiered by achievement %
        ach_plan = Plan.create({
            'name': 'Ach', 'basis': 'confirmed', 'rate_type': 'tiered_achievement',
            'tier_ids': [Command.create({'threshold': 0, 'rate': 1.0}), Command.create({'threshold': 100, 'rate': 4.0})],
            'user_ids': [Command.link(salesman_a.id), Command.link(salesman_all.id)],
        })
        self.assertEqual(ach_plan._compute_commission_amount(1000.0, 50.0), (1.0, 10.0))
        self.assertEqual(ach_plan._compute_commission_amount(1000.0, 110.0), (4.0, 40.0))

        # Tiered plan without tiers rejected.
        with self.assertRaises(ValidationError):
            Plan.create({'name': 'Empty Tiered', 'rate_type': 'tiered_amount'})

        today = fields.Date.context_today(self)
        m_start = date_utils.start_of(today, 'month')
        m_end = date_utils.end_of(today, 'month')
        self.env['sm.sales.target'].create({
            'target_scope': 'user', 'user_id': salesman_a.id, 'metric': 'confirmed',
            'period_type': 'monthly', 'date_from': m_start, 'date_to': m_end, 'target_amount': 800.0,
        })
        order = self.SaleOrder.create({
            'partner_id': self.partner.id, 'user_id': salesman_a.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 10, 'price_unit': 100.0})],
        })
        order.action_confirm()

        # Generate via wizard; skip_existing prevents duplicates on re-run.
        wiz = self.env['sm.commission.generate'].with_user(manager).create({
            'plan_id': ach_plan.id, 'date_from': m_start, 'date_to': m_end, 'skip_existing': True,
        })
        res = wiz.action_generate()
        self.assertEqual(res['res_model'], 'sm.commission')
        res_dup = wiz.action_generate()
        self.assertEqual(res_dup.get('tag'), 'display_notification')

        Commission = self.env['sm.commission']
        c_a = Commission.search([('plan_id', '=', ach_plan.id), ('user_id', '=', salesman_a.id)])
        c_all = Commission.search([('plan_id', '=', ach_plan.id), ('user_id', '=', salesman_all.id)])
        self.assertTrue(c_a.name.startswith('COM/'))
        self.assertAlmostEqual(c_a.base_amount, 1000.0)
        self.assertAlmostEqual(c_a.achievement_pct, 125.0)
        self.assertAlmostEqual(c_a.effective_rate, 4.0)
        self.assertAlmostEqual(c_a.commission_amount, 40.0)
        self.assertAlmostEqual(c_all.commission_amount, 0.0)

        # Confidentiality: even all-documents salesperson sees only own commission.
        self.assertEqual(Commission.with_user(salesman_a).search([('plan_id', '=', ach_plan.id)]), c_a)
        self.assertEqual(Commission.with_user(salesman_all).search([('plan_id', '=', ach_plan.id)]), c_all)
        self.assertEqual(Commission.with_user(accountant).search([('plan_id', '=', ach_plan.id)]), c_a | c_all)

        # Adjustment + approval + immutability + accountant payout
        c_a.with_user(manager).write({'adjustment_amount': 10.0, 'adjustment_reason': 'Bonus'})
        self.assertAlmostEqual(c_a.commission_amount, 50.0)
        c_a.with_user(manager).action_approve()
        self.assertEqual(c_a.state, 'approved')
        with self.assertRaises(UserError):
            c_a.with_user(manager).action_recalculate()
        with self.assertRaises(UserError):
            c_a.with_user(manager).write({'adjustment_amount': 99.0})
        with self.assertRaises(UserError):
            c_a.with_user(manager).unlink()

        # Accountant cannot tamper with adjustment_amount, can write payment_ref and mark paid.
        with self.assertRaises(AccessError):
            c_a.with_user(accountant).write({'adjustment_amount': 0.0})
        with self.assertRaises(AccessError):
            c_a.with_user(accountant).action_reset_draft()
        c_a.with_user(accountant).write({'payment_ref': 'BNK-2026-01'})
        c_a.with_user(accountant).action_mark_paid()
        self.assertEqual(c_a.state, 'paid')
        self.assertTrue(c_a.paid_date)
        with self.assertRaises(UserError):
            c_a.with_user(manager).action_cancel()
        with self.assertRaises(UserError):
            c_a.with_user(accountant).write({'payment_ref': 'TAMPER'})

