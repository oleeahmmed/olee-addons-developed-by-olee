from odoo import Command, fields, models


class SmOrderType(models.Model):
    _name = 'sm.order.type'
    _description = 'Sales Order Type'
    _order = 'sequence, name, id'
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    code = fields.Char(copy=False, index=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=False, index=True)
    warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Default Warehouse',
        check_company=True,
    )
    pricelist_id = fields.Many2one(
        'product.pricelist',
        string='Default Pricelist',
        check_company=True,
    )
    payment_term_id = fields.Many2one(
        'account.payment.term',
        string='Default Payment Terms',
        check_company=True,
    )
    sequence_id = fields.Many2one(
        'ir.sequence',
        string='Order Sequence',
        check_company=True,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        help='Optional custom numbering sequence used when creating orders of this type.',
    )
    description = fields.Text()
    approval_rule_count = fields.Integer(
        string='Approval Rules',
        compute='_compute_approval_rule_count',
    )

    _name_company_uniq = models.Constraint(
        'unique(name, company_id)',
        'A sales order type with this name already exists for this company.',
    )

    def _compute_approval_rule_count(self):
        rules = self.env['sm.approval.rule'].sudo().search([
            ('order_type_ids', 'in', self.ids),
            ('company_id', 'in', self.env.companies.ids),
        ])
        counts = {ot.id: 0 for ot in self}
        for rule in rules:
            for ot in rule.order_type_ids:
                if ot.id in counts:
                    counts[ot.id] += 1
        for ot in self:
            ot.approval_rule_count = counts.get(ot.id, 0)

    def action_view_approval_rules(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Approval Rules — %s', self.name),
            'res_model': 'sm.approval.rule',
            'view_mode': 'list,form',
            'domain': [('order_type_ids', 'in', self.id)],
            'context': {'default_order_type_ids': [Command.link(self.id)]},
        }
