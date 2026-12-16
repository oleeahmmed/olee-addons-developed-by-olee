from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.modern_theme.models.shared_views import SALE_ORDER_VIEWS, shared_view_ids

_APPROVAL_SENSITIVE_ORDER_FIELDS = frozenset({
    'order_line',
    'partner_id',
    'pricelist_id',
    'payment_term_id',
    'sm_order_type_id',
    'fiscal_position_id',
    'currency_id',
})
_APPROVAL_SENSITIVE_LINE_FIELDS = frozenset({
    'product_id',
    'product_uom_qty',
    'price_unit',
    'discount',
    'tax_ids',
})


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    sm_order_type_id = fields.Many2one(
        'sm.order.type',
        string='Order Type',
        index=True,
        check_company=True,
        tracking=True,
    )
    sm_credit_hold = fields.Boolean(
        related='partner_id.commercial_partner_id.sm_credit_hold',
        readonly=True,
    )
    sm_approval_state = fields.Selection(
        [
            ('none', 'Not Required'),
            ('pending', 'Pending Approval'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
        ],
        string='Approval Status',
        default='none',
        required=True,
        copy=False,
        index=True,
        tracking=True,
    )
    sm_approval_request_ids = fields.One2many(
        'sm.approval.request',
        'order_id',
        string='Approval Requests',
        copy=False,
    )
    sm_needs_approval = fields.Boolean(compute='_compute_sm_approval_flags')
    sm_can_approve = fields.Boolean(compute='_compute_sm_approval_flags')
    sm_approval_summary = fields.Char(compute='_compute_sm_approval_flags')

    # ------------------------------------------------------------------
    # Order Type defaults & custom sequence
    # ------------------------------------------------------------------

    @api.onchange('sm_order_type_id')
    def _onchange_sm_order_type_id(self):
        order_type = self.sm_order_type_id
        if not order_type or self.state not in ('draft', 'sent'):
            return
        if order_type.warehouse_id:
            self.warehouse_id = order_type.warehouse_id
        if order_type.pricelist_id:
            self.pricelist_id = order_type.pricelist_id
        if order_type.payment_term_id:
            self.payment_term_id = order_type.payment_term_id

    @api.model_create_multi
    def create(self, vals_list):
        OrderType = self.env['sm.order.type'].sudo()
        new_labels = {'New', self.env._('New'), '', False}
        for vals in vals_list:
            if vals.get('sm_order_type_id') and vals.get('name', 'New') in new_labels:
                order_type = OrderType.browse(vals['sm_order_type_id'])
                if order_type.exists() and order_type.sequence_id:
                    company_id = vals.get('company_id') or self.env.company.id
                    seq_date = None
                    if vals.get('date_order'):
                        seq_date = fields.Datetime.context_timestamp(
                            self, fields.Datetime.to_datetime(vals['date_order'])
                        )
                    vals['name'] = order_type.sequence_id.with_company(company_id).next_by_id(
                        sequence_date=seq_date
                    )
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Approval Rules & Workflow
    # ------------------------------------------------------------------

    def _sm_active_pending_requests(self):
        """Return pending requests belonging to the lowest pending approval sequence."""
        self.ensure_one()
        pending = self.sm_approval_request_ids.sudo().filtered(lambda r: r.state == 'pending')
        if not pending:
            return pending
        min_seq = min(pending.mapped('sequence'))
        return pending.filtered(lambda r: r.sequence == min_seq)

    def _sm_matching_approval_rules(self, rules=None):
        """Return [(rule, reason_text), ...] for active rules matching this order."""
        self.ensure_one()
        if rules is None:
            rules = self.env['sm.approval.rule'].sudo().search([
                ('company_id', '=', self.company_id.id),
                ('active', '=', True),
            ])
        if not rules:
            return []
        company_currency = self.company_id.currency_id
        if self.currency_id and company_currency and self.currency_id != company_currency:
            rate_date = self.date_order or fields.Date.context_today(self)
            order_amount_company = self.currency_id._convert(
                self.amount_total, company_currency, self.company_id, rate_date
            )
        else:
            order_amount_company = self.amount_total or 0.0

        product_lines = self.order_line.filtered(lambda l: not l.display_type)
        max_discount = max((line.discount or 0.0 for line in product_lines), default=0.0)

        credit_hold = False
        credit_exceeded = False
        if self.partner_id and any(r.on_credit_exceeded for r in rules):
            cp = self.partner_id.commercial_partner_id.with_company(self.company_id)
            credit_hold = bool(cp.sm_credit_hold)
            if cp.sm_credit_limit > 0:
                credit_exceeded = (cp.sm_credit_exposure + order_amount_company) > cp.sm_credit_limit

        matches = []
        for rule in rules:
            matched, reasons = rule._matches_order(
                self, order_amount_company, max_discount, credit_exceeded, credit_hold
            )
            if matched:
                matches.append((rule, '; '.join(reasons)))
        return matches

    @api.depends(
        'state', 'sm_approval_state', 'sm_approval_request_ids.state',
        'sm_approval_request_ids.sequence', 'sm_order_type_id',
        'partner_id', 'team_id', 'amount_total', 'order_line.discount',
    )
    def _compute_sm_approval_flags(self):
        user = self.env.user
        company_ids = list({o.company_id.id for o in self if o.company_id and o.state in ('draft', 'sent')})
        rules_by_company = {}
        if company_ids:
            all_rules = self.env['sm.approval.rule'].sudo().search([
                ('company_id', 'in', company_ids),
                ('active', '=', True),
            ])
            for rule in all_rules:
                rules_by_company.setdefault(rule.company_id.id, self.env['sm.approval.rule'].sudo())
                rules_by_company[rule.company_id.id] |= rule
        for order in self:
            needs = False
            can_approve = False
            summary = ''
            if order.state in ('draft', 'sent'):
                if order.sm_approval_state == 'pending':
                    active_reqs = order._sm_active_pending_requests()
                    can_approve = any(req._user_can_approve(user) for req in active_reqs)
                    summary = ', '.join(active_reqs.mapped('rule_id.name'))
                elif order.sm_approval_state in ('none', 'rejected') and order.partner_id and order.company_id:
                    comp_rules = rules_by_company.get(order.company_id.id)
                    matches = order._sm_matching_approval_rules(rules=comp_rules) if comp_rules else []
                    needs = bool(matches)
                    if matches:
                        summary = ', '.join(rule.name for rule, _ in matches)
            order.sm_needs_approval = needs
            order.sm_can_approve = can_approve
            order.sm_approval_summary = summary

    def action_sm_request_approval(self):
        Request = self.env['sm.approval.request'].sudo()
        for order in self:
            if order.state not in ('draft', 'sent'):
                raise UserError(self.env._('Only draft or sent quotations can be submitted for approval.'))
            matches = order._sm_matching_approval_rules()
            if not matches:
                continue
            # Cancel any lingering open requests from an earlier round (audit trail stays intact).
            old_pending = order.sm_approval_request_ids.sudo().filtered(lambda r: r.state == 'pending')
            if old_pending:
                old_pending._close_activities()
                old_pending.write({'state': 'cancelled'})
            created = Request.create([
                {
                    'order_id': order.id,
                    'rule_id': rule.id,
                    'sequence': rule.sequence,
                    'approver_group_id': rule.approver_group_id.id,
                    'approver_user_id': rule.approver_user_id.id,
                    'reason': reason,
                    'state': 'pending',
                }
                for rule, reason in matches
            ])
            order.sudo().write({'sm_approval_state': 'pending'})
            min_seq = min(created.mapped('sequence'))
            created.filtered(lambda r: r.sequence == min_seq)._schedule_activities()
            details = '; '.join(f'{rule.name} ({reason})' for rule, reason in matches)
            order.sudo().message_post(
                body=self.env._('Submitted for approval: %s', details),
                author_id=self.env.user.partner_id.id,
            )
        return True

    def action_sm_approve(self):
        user = self.env.user
        now = fields.Datetime.now()
        for order in self:
            if order.state not in ('draft', 'sent') or order.sm_approval_state != 'pending':
                raise UserError(self.env._('Sales order %s is not pending approval.', order.name))
            active_reqs = order._sm_active_pending_requests()
            mine = active_reqs.filtered(lambda r: r._user_can_approve(user))
            if not mine:
                raise AccessError(self.env._(
                    'You are not authorized to approve the current approval step for %s.', order.name
                ))
            mine._close_activities()
            mine.write({
                'state': 'approved',
                'decided_by': user.id,
                'decided_date': now,
            })
            remaining = order.sm_approval_request_ids.sudo().filtered(lambda r: r.state == 'pending')
            if remaining:
                next_step = order._sm_active_pending_requests()
                # Only schedule activities when advancing to a newly unlocked sequence step.
                if next_step and next_step[0].sequence > mine[0].sequence:
                    next_step._schedule_activities()
                order.sudo().message_post(
                    body=self.env._(
                        'Approved step: %s. Waiting for remaining approval: %s.',
                        ', '.join(mine.mapped('rule_id.name')),
                        ', '.join(next_step.mapped('rule_id.name')),
                    ),
                    author_id=user.partner_id.id,
                )
            else:
                order.sudo().write({'sm_approval_state': 'approved'})
                order.sudo().message_post(
                    body=self.env._(
                        'Approved (%s). This quotation can now be confirmed.',
                        ', '.join(mine.mapped('rule_id.name')),
                    ),
                    author_id=user.partner_id.id,
                )
        return True

    def action_sm_reject(self):
        user = self.env.user
        now = fields.Datetime.now()
        for order in self:
            if order.state not in ('draft', 'sent') or order.sm_approval_state != 'pending':
                raise UserError(self.env._('Sales order %s is not pending approval.', order.name))
            active_reqs = order._sm_active_pending_requests()
            mine = active_reqs.filtered(lambda r: r._user_can_approve(user))
            if not mine:
                raise AccessError(self.env._(
                    'You are not authorized to reject the current approval step for %s.', order.name
                ))
            all_pending = order.sm_approval_request_ids.sudo().filtered(lambda r: r.state == 'pending')
            all_pending._close_activities()
            mine.write({
                'state': 'rejected',
                'decided_by': user.id,
                'decided_date': now,
            })
            others = all_pending - mine
            if others:
                others.write({'state': 'cancelled'})
            order.sudo().write({'sm_approval_state': 'rejected'})
            order.sudo().message_post(
                body=self.env._(
                    'Approval rejected (%s). Update the quotation and resubmit for approval.',
                    ', '.join(mine.mapped('rule_id.name')),
                ),
                author_id=user.partner_id.id,
            )
        return True

    def action_sm_reset_approval(self):
        for order in self:
            if order.state not in ('draft', 'sent') or order.sm_approval_state == 'none':
                continue
            pending = order.sm_approval_request_ids.sudo().filtered(lambda r: r.state == 'pending')
            if pending:
                pending._close_activities()
                pending.write({'state': 'cancelled'})
            order.sudo().write({'sm_approval_state': 'none'})
            order.sudo().message_post(
                body=self.env._('Approval status reset.'),
                author_id=self.env.user.partner_id.id,
            )
        return True

    def _sm_invalidate_approved_if_edited(self):
        affected = self.filtered(
            lambda o: o.state in ('draft', 'sent') and o.sm_approval_state in ('pending', 'approved')
        )
        for order in affected:
            was_pending = order.sm_approval_state == 'pending'
            if was_pending:
                pending = order.sm_approval_request_ids.sudo().filtered(lambda r: r.state == 'pending')
                if pending:
                    pending._close_activities()
                    pending.write({'state': 'cancelled'})
            order.sudo().write({'sm_approval_state': 'none'})
            order.sudo().message_post(
                body=self.env._('Commercial terms changed — approval reset; please resubmit if required.'),
                author_id=self.env.user.partner_id.id,
            )

    def write(self, vals):
        invalidate = (
            bool(_APPROVAL_SENSITIVE_ORDER_FIELDS.intersection(vals))
            and 'sm_approval_state' not in vals
            and vals.get('state') not in ('sale', 'cancel')
        )
        res = super().write(vals)
        if invalidate:
            self._sm_invalidate_approved_if_edited()
        return res

    def action_confirm(self):
        ready = self.env['sale.order']
        to_request = self.env['sale.order']
        for order in self:
            if order.state not in ('draft', 'sent') or order.sm_approval_state == 'approved':
                ready |= order
                continue
            if order.sm_approval_state == 'pending':
                raise UserError(self.env._(
                    'Sales order %s is pending approval and cannot be confirmed yet.', order.name
                ))
            matches = order._sm_matching_approval_rules()
            if matches:
                to_request |= order
            elif order.partner_id.commercial_partner_id.sm_credit_hold:
                raise UserError(self.env._(
                    'Customer %s is on credit hold. Release the hold or configure a credit-limit '
                    'approval rule before confirming %s.',
                    order.partner_id.commercial_partner_id.display_name,
                    order.name,
                ))
            else:
                ready |= order

        if to_request:
            to_request.action_sm_request_approval()

        res = True
        if ready:
            res = super(SaleOrder, ready).action_confirm()

        if to_request and not ready and len(self) == 1:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': self.env._('Approval Required'),
                    'message': self.env._(
                        '%s has been submitted for approval (%s).',
                        to_request.name,
                        to_request.sm_approval_summary,
                    ),
                    'type': 'warning',
                    'sticky': False,
                },
            }
        return res

    def _action_cancel(self):
        pending = self.mapped('sm_approval_request_ids').sudo().filtered(lambda r: r.state == 'pending')
        if pending:
            pending._close_activities()
            pending.write({'state': 'cancelled'})
        to_reset = self.filtered(lambda o: o.sm_approval_state != 'none')
        if to_reset:
            to_reset.sudo().write({'sm_approval_state': 'none'})
        return super()._action_cancel()

    # ------------------------------------------------------------------
    # Standard views embedded in the pages (resolved by xml id, never by
    # name; a missing one just falls back to the model's default view)
    # ------------------------------------------------------------------

    @api.model
    def sales_modern_view_ids(self):
        def ref(xmlid):
            record = self.env.ref(xmlid, raise_if_not_found=False)
            return record.id if record else False

        ids = {
            'invoice_list': ref('sale.view_order_tree'),
            'invoice_search': ref('sale.view_sales_order_filter'),
            'team_list': ref('sales_team.crm_team_view_tree'),
            'team_kanban': ref('sales_modern.crm_team_kanban_sales_modern') or ref('sales_team.crm_team_view_kanban'),
            'team_search': ref('sales_team.crm_team_view_search'),
            'team_form': ref('sales_team.crm_team_view_form'),
            'member_list': ref('sales_modern.crm_team_member_list_sales_modern') or ref('sales_team.crm_team_member_view_tree'),
            'member_kanban': ref('sales_modern.crm_team_member_kanban_sales_modern') or ref('sales_team.crm_team_member_view_kanban'),
            'member_search': ref('sales_team.crm_team_member_view_search'),
            'member_form': ref('sales_team.crm_team_member_view_form'),
            'product_list': ref('product.product_template_tree_view'),
            'product_kanban': ref('product.product_template_kanban_view'),
            'product_search': ref('product.product_template_search_view'),
            'activity_list': ref('mail.mail_activity_view_tree'),
            'activity_kanban': ref('mail.mail_activity_view_kanban_open_target'),
            'activity_calendar': ref('mail.mail_activity_view_calendar'),
            'activity_search': ref('mail.mail_activity_view_search'),
            'delivery_list': ref('stock.vpicktree'),
            'delivery_kanban': ref('stock.stock_picking_kanban'),
            'delivery_calendar': ref('stock.stock_picking_calendar'),
            'delivery_activity': ref('stock.stock_picking_view_activity'),
            'delivery_form': ref('stock.view_picking_form'),
            'delivery_search': ref('stock.view_picking_internal_search'),
            'stage_list': ref('crm.crm_stage_tree'),
            # Phase 2: Customer Management
            'visit_list': ref('sales_modern.sm_customer_visit_view_list'),
            'visit_kanban': ref('sales_modern.sm_customer_visit_view_kanban'),
            'visit_calendar': ref('sales_modern.sm_customer_visit_view_calendar'),
            'visit_form': ref('sales_modern.sm_customer_visit_view_form'),
            'visit_search': ref('sales_modern.sm_customer_visit_view_search'),
            'complaint_list': ref('sales_modern.sm_customer_complaint_view_list'),
            'complaint_kanban': ref('sales_modern.sm_customer_complaint_view_kanban'),
            'complaint_form': ref('sales_modern.sm_customer_complaint_view_form'),
            'complaint_search': ref('sales_modern.sm_customer_complaint_view_search'),
            'cgroup_list': ref('sales_modern.sm_customer_group_view_list'),
            'cgroup_kanban': ref('sales_modern.sm_customer_group_view_kanban'),
            'cgroup_form': ref('sales_modern.sm_customer_group_view_form'),
            'cgroup_search': ref('sales_modern.sm_customer_group_view_search'),
            'credit_list': ref('sales_modern.res_partner_credit_view_list'),
            'credit_search': ref('sales_modern.res_partner_credit_view_search'),
            'credit_form': ref('customer_modern.view_partner_form_profile') or ref('base.view_partner_form'),
            # Phase 2: Configuration
            'otype_list': ref('sales_modern.sm_order_type_view_list'),
            'otype_form': ref('sales_modern.sm_order_type_view_form'),
            'otype_search': ref('sales_modern.sm_order_type_view_search'),
            'arule_list': ref('sales_modern.sm_approval_rule_view_list'),
            'arule_form': ref('sales_modern.sm_approval_rule_view_form'),
            'arule_search': ref('sales_modern.sm_approval_rule_view_search'),
            # Phase 3: Sales Team
            'target_list': ref('sales_modern.sm_sales_target_view_list'),
            'target_kanban': ref('sales_modern.sm_sales_target_view_kanban'),
            'target_pivot': ref('sales_modern.sm_sales_target_view_pivot'),
            'target_graph': ref('sales_modern.sm_sales_target_view_graph'),
            'target_form': ref('sales_modern.sm_sales_target_view_form'),
            'target_search': ref('sales_modern.sm_sales_target_view_search'),
            'comm_list': ref('sales_modern.sm_commission_view_list'),
            'comm_pivot': ref('sales_modern.sm_commission_view_pivot'),
            'comm_graph': ref('sales_modern.sm_commission_view_graph'),
            'comm_form': ref('sales_modern.sm_commission_view_form'),
            'comm_search': ref('sales_modern.sm_commission_view_search'),
            'cplan_list': ref('sales_modern.sm_commission_plan_view_list'),
            'cplan_form': ref('sales_modern.sm_commission_plan_view_form'),
            'cplan_search': ref('sales_modern.sm_commission_plan_view_search'),
        }
        # quotation_* / order_* / product_form: the forms shared by every modern app
        ids.update(shared_view_ids(self.env))
        for view_type, xmlid in SALE_ORDER_VIEWS.items():
            ids[f'invoice_{view_type}'] = ref(xmlid)
        return ids


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.filtered(lambda l: not l.display_type).mapped('order_id')._sm_invalidate_approved_if_edited()
        return lines

    def write(self, vals):
        invalidate = bool(_APPROVAL_SENSITIVE_LINE_FIELDS.intersection(vals))
        res = super().write(vals)
        if invalidate:
            self.filtered(lambda l: not l.display_type).mapped('order_id')._sm_invalidate_approved_if_edited()
        return res

    def unlink(self):
        orders = self.filtered(lambda l: not l.display_type).mapped('order_id')
        res = super().unlink()
        orders.exists()._sm_invalidate_approved_if_edited()
        return res
