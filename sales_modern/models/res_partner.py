import operator as py_op

from odoo import api, fields, models
from odoo.exceptions import AccessError

_NEAR_LIMIT_RATIO = 0.8
_NUMERIC_OPS = {
    '>': py_op.gt,
    '>=': py_op.ge,
    '<': py_op.lt,
    '<=': py_op.le,
    '=': py_op.eq,
    '!=': py_op.ne,
}
_CREDIT_HOLD_GROUPS = (
    'sales_team.group_sale_manager',
    'account.group_account_invoice',
    'account.group_account_manager',
)


class ResPartner(models.Model):
    _inherit = 'res.partner'

    sm_customer_group_id = fields.Many2one(
        'sm.customer.group',
        string='Customer Group',
        index=True,
        check_company=True,
    )
    sm_credit_hold = fields.Boolean(
        string='Credit Hold',
        default=False,
        copy=False,
        tracking=True,
        help='Prevent confirming new sales orders unless an approval rule approves the order.',
    )
    sm_credit_hold_reason = fields.Char(string='Hold Reason', copy=False)
    sm_can_edit_credit_hold = fields.Boolean(compute='_compute_sm_can_edit_credit_hold')

    # Company-currency credit overview fields computed safely for both Sales and Accounting
    # users from Odoo's own account/sale credit figures (no duplicate ledger).
    sm_currency_id = fields.Many2one('res.currency', compute='_compute_sm_currency_id')
    sm_credit_limit = fields.Monetary(
        string='Credit Limit',
        currency_field='sm_currency_id',
        compute='_compute_sm_credit_overview',
    )
    sm_credit_used = fields.Monetary(
        string='Receivable',
        currency_field='sm_currency_id',
        compute='_compute_sm_credit_overview',
    )
    sm_credit_to_invoice = fields.Monetary(
        string='To Invoice',
        currency_field='sm_currency_id',
        compute='_compute_sm_credit_overview',
    )
    sm_credit_exposure = fields.Monetary(
        string='Total Exposure',
        currency_field='sm_currency_id',
        compute='_compute_sm_credit_overview',
        help='Posted receivable plus confirmed uninvoiced sales orders in company currency.',
    )
    sm_overdue_amount = fields.Monetary(
        string='Overdue',
        currency_field='sm_currency_id',
        compute='_compute_sm_credit_overview',
        search='_search_sm_overdue_amount',
    )
    sm_credit_available = fields.Monetary(
        string='Available Credit',
        currency_field='sm_currency_id',
        compute='_compute_sm_credit_overview',
    )
    sm_credit_utilization = fields.Float(
        string='Utilization %',
        digits=(16, 1),
        compute='_compute_sm_credit_overview',
    )
    sm_credit_status = fields.Selection(
        [
            ('hold', 'On Hold'),
            ('over_limit', 'Over Limit'),
            ('near_limit', 'Near Limit'),
            ('safe', 'Within Limit'),
            ('no_limit', 'No Limit'),
        ],
        string='Credit Status',
        compute='_compute_sm_credit_overview',
        search='_search_sm_credit_status',
    )
    sm_visit_count = fields.Integer(string='Visits', compute='_compute_sm_activity_counts')
    sm_complaint_count = fields.Integer(string='Complaints', compute='_compute_sm_activity_counts')

    def _compute_sm_can_edit_credit_hold(self):
        allowed = self.env.su or any(self.env.user.has_group(g) for g in _CREDIT_HOLD_GROUPS)
        for partner in self:
            partner.sm_can_edit_credit_hold = allowed

    @api.depends_context('company')
    def _compute_sm_currency_id(self):
        currency = self.env.company.currency_id
        for partner in self:
            partner.sm_currency_id = currency

    @api.onchange('sm_customer_group_id')
    def _onchange_sm_customer_group_id(self):
        group = self.sm_customer_group_id
        if not group:
            return
        if group.payment_term_id and not self.property_payment_term_id:
            self.property_payment_term_id = group.payment_term_id
        if group.pricelist_id and 'property_product_pricelist' in self._fields and not self.property_product_pricelist:
            self.property_product_pricelist = group.pricelist_id

    def write(self, vals):
        if ('sm_credit_hold' in vals or 'sm_credit_hold_reason' in vals) and not self.env.su:
            if not any(self.env.user.has_group(g) for g in _CREDIT_HOLD_GROUPS):
                raise AccessError(self.env._(
                    'Only a Sales Manager or Accounting user can change a customer credit hold.'
                ))
        return super().write(vals)

    @api.depends(
        'company_id', 'commercial_partner_id', 'sm_customer_group_id',
        'sm_customer_group_id.default_credit_limit', 'sm_credit_hold',
    )
    @api.depends_context('company')
    def _compute_sm_credit_overview(self):
        company = self.env.company
        company_sudo = company.sudo()
        today = fields.Date.context_today(self)

        real_ids = set()
        for partner in self:
            cp = partner.commercial_partner_id or partner
            rid = cp._origin.id if getattr(cp, '_origin', False) else cp.id
            if isinstance(rid, int) and rid > 0:
                real_ids.add(rid)

        overdue_map = {}
        credit_map = {}
        to_invoice_map = {}
        limit_map = {}
        if real_ids:
            id_list = sorted(real_ids)
            for cp_rec, residual in self.env['account.move'].sudo()._read_group(
                [
                    ('company_id', '=', company.id),
                    ('move_type', '=', 'out_invoice'),
                    ('state', '=', 'posted'),
                    ('payment_state', 'in', ('not_paid', 'partial')),
                    ('invoice_date_due', '<', today),
                    ('commercial_partner_id', 'in', id_list),
                ],
                ['commercial_partner_id'],
                ['amount_residual_signed:sum'],
            ):
                if cp_rec:
                    overdue_map[cp_rec.id] = max(residual or 0.0, 0.0)

            cps = self.env['res.partner'].sudo().with_company(company).browse(id_list)
            has_to_inv = 'credit_to_invoice' in cps._fields
            for cp_sudo in cps:
                credit_map[cp_sudo.id] = cp_sudo.credit or 0.0
                to_invoice_map[cp_sudo.id] = (cp_sudo.credit_to_invoice or 0.0) if has_to_inv else 0.0
                if cp_sudo.use_partner_credit_limit and (cp_sudo.credit_limit or 0.0) > 0:
                    limit_map[cp_sudo.id] = cp_sudo.credit_limit

            # Fallback: compute uninvoiced confirmed-sale exposure directly from sale orders.
            # Some environments/contexts do not populate res.partner.credit_to_invoice as expected.
            if 'sale.order' in self.env:
                sale_domain = [
                    ('company_id', '=', company.id),
                    ('state', '=', 'sale'),
                    ('invoice_status', '=', 'to invoice'),
                    '|',
                    ('partner_id.commercial_partner_id', 'in', id_list),
                    ('partner_invoice_id.commercial_partner_id', 'in', id_list),
                ]
                for order in self.env['sale.order'].sudo().search_read(
                    sale_domain, ['partner_id', 'partner_invoice_id', 'amount_to_invoice', 'amount_untaxed']
                ):
                    amt = order.get('amount_to_invoice')
                    if amt is None:
                        amt = order.get('amount_untaxed') or 0.0
                    amt = max(amt or 0.0, 0.0)
                    if not amt:
                        continue
                    cp_id = False
                    for pkey in ('partner_invoice_id', 'partner_id'):
                        pval = order.get(pkey)
                        pid = pval[0] if isinstance(pval, (list, tuple)) else pval
                        if not pid:
                            continue
                        if pid in real_ids:
                            cp_id = pid
                            break
                        partner = self.env['res.partner'].sudo().browse(pid)
                        cpid = (partner.commercial_partner_id or partner).id
                        if cpid in real_ids:
                            cp_id = cpid
                            break
                    if cp_id:
                        to_invoice_map[cp_id] = to_invoice_map.get(cp_id, 0.0) + amt

        company_default_limit = 0.0
        if 'account_use_credit_limit' in company_sudo._fields and company_sudo.account_use_credit_limit:
            company_default_limit = company_sudo.account_default_credit_limit or 0.0

        for partner in self:
            cp = partner.commercial_partner_id or partner
            rid = cp._origin.id if getattr(cp, '_origin', False) else cp.id
            if isinstance(rid, int) and rid > 0:
                used = credit_map.get(rid, 0.0)
                to_inv = to_invoice_map.get(rid, 0.0)
                overdue = overdue_map.get(rid, 0.0)
                limit = limit_map.get(rid, 0.0)
            else:
                used = to_inv = overdue = limit = 0.0
            if limit <= 0:
                group = cp.sm_customer_group_id
                if group and group.default_credit_limit > 0:
                    limit = group.default_credit_limit
                else:
                    limit = company_default_limit

            exposure = used + to_inv
            if limit > 0:
                available = limit - exposure
                utilization = round(max(exposure, 0.0) / limit * 100.0, 1)
            else:
                available = 0.0
                utilization = 0.0

            if cp.sm_credit_hold:
                status = 'hold'
            elif limit <= 0:
                status = 'no_limit'
            elif exposure > limit:
                status = 'over_limit'
            elif exposure >= limit * _NEAR_LIMIT_RATIO:
                status = 'near_limit'
            else:
                status = 'safe'

            partner.sm_credit_limit = limit
            partner.sm_credit_used = used
            partner.sm_credit_to_invoice = to_inv
            partner.sm_credit_exposure = exposure
            partner.sm_overdue_amount = overdue
            partner.sm_credit_available = available
            partner.sm_credit_utilization = utilization
            partner.sm_credit_status = status

    @api.model
    def _search_sm_overdue_amount(self, operator, value):
        fn = _NUMERIC_OPS.get(operator)
        if not fn:
            raise NotImplementedError(f'Unsupported operator {operator} on sm_overdue_amount')
        target = float(value or 0.0)
        company = self.env.company
        today = fields.Date.context_today(self)
        rows = self.env['account.move'].sudo()._read_group(
            [
                ('company_id', '=', company.id),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('payment_state', 'in', ('not_paid', 'partial')),
                ('invoice_date_due', '<', today),
            ],
            ['commercial_partner_id'],
            ['amount_residual_signed:sum'],
        )
        overdue_by_id = {cp.id: max(amt or 0.0, 0.0) for cp, amt in rows if cp}
        if not fn(0.0, target):
            matched = [pid for pid, amt in overdue_by_id.items() if fn(amt, target)]
            return [('commercial_partner_id', 'in', matched)]
        excluded = [pid for pid, amt in overdue_by_id.items() if not fn(amt, target)]
        return [('commercial_partner_id', 'not in', excluded)]

    @api.model
    def _search_sm_credit_status(self, operator, value):
        if operator not in ('=', '!=', 'in', 'not in'):
            raise NotImplementedError(f'Unsupported operator {operator} on sm_credit_status')
        if isinstance(value, (list, tuple, set)):
            targets = set(value)
        else:
            try:
                targets = set(value)
            except TypeError:
                targets = {value}
        negate = operator in ('!=', 'not in')
        # Evaluate top-level customers (credit lives on the commercial partner).
        candidates = self.search([
            ('parent_id', '=', False),
            '|', '|',
            ('customer_rank', '>', 0),
            ('sm_customer_group_id', '!=', False),
            ('sm_credit_hold', '=', True),
        ])
        matched = candidates.filtered(lambda p: p.sm_credit_status in targets).ids
        return [('commercial_partner_id', 'not in' if negate else 'in', matched)]

    def _compute_sm_activity_counts(self):
        real = self.filtered(lambda p: isinstance(p.id, int))
        visit_counts = {}
        complaint_counts = {}
        if real:
            if self.env['sm.customer.visit'].has_access('read'):
                visit_counts = dict(self.env['sm.customer.visit']._read_group(
                    [('partner_id', 'in', real.ids)], ['partner_id'], ['__count'],
                ))
            if self.env['sm.customer.complaint'].has_access('read'):
                complaint_counts = dict(self.env['sm.customer.complaint']._read_group(
                    [('partner_id', 'in', real.ids)], ['partner_id'], ['__count'],
                ))
        for partner in self:
            partner.sm_visit_count = visit_counts.get(partner, 0)
            partner.sm_complaint_count = complaint_counts.get(partner, 0)

    def action_sm_view_unpaid_invoices(self):
        self.ensure_one()
        cp = self.commercial_partner_id
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Unpaid Invoices — %s', cp.display_name),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [
                ('commercial_partner_id', '=', cp.id),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('payment_state', 'in', ('not_paid', 'partial')),
            ],
            'context': {'default_move_type': 'out_invoice', 'default_partner_id': cp.id, 'create': False},
        }

    def action_sm_view_visits(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Visits — %s', self.display_name),
            'res_model': 'sm.customer.visit',
            'view_mode': 'list,kanban,calendar,form',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }

    def action_sm_view_complaints(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Complaints — %s', self.display_name),
            'res_model': 'sm.customer.complaint',
            'view_mode': 'list,kanban,form',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }
