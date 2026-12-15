"""Quality plan from a tech pack: the spec sheet becomes the plan's measurement chart."""
from odoo import Command, api, fields, models
from odoo.exceptions import UserError


class QmPlan(models.Model):
    _inherit = 'qm.plan'

    techpack_id = fields.Many2one('tp.techpack', string='Tech Pack', index=True, tracking=True,
                                  domain="[('partner_id', 'child_of', partner_id)]")


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    qm_plan_ids = fields.One2many('qm.plan', 'techpack_id', string='Quality Plans')
    qm_plan_count = fields.Integer(compute='_compute_qm_plan_count')

    @api.depends('qm_plan_ids')
    def _compute_qm_plan_count(self):
        for tp in self:
            tp.qm_plan_count = len(tp.qm_plan_ids)

    def _qm_measure_commands(self):
        """The spec sheet as quality measurement lines: one per point of measure and size."""
        self.ensure_one()
        table = self.spec_table()
        commands = []
        sequence = 0
        for row in table['rows']:
            name = ' '.join(filter(None, [row.get('code'), row.get('name')]))
            for (size_id, size_name), value in zip(table['sizes'], row['cells']):
                if value == '':
                    continue
                sequence += 1
                commands.append(Command.create({
                    'sequence': sequence, 'pom': name, 'size': size_name, 'spec': value,
                    'tol_minus': row.get('tol_minus') or 0.0, 'tol_plus': row.get('tol_plus') or 0.0,
                }))
        return commands

    def action_create_quality_plan(self):
        self.ensure_one()
        if not (self.spec_sheet or {}).get('rows'):
            raise UserError(self.env._('Add the spec sheet first: it becomes the measurement chart of the plan.'))
        plan = self.env['qm.plan'].create({
            'partner_id': self.partner_id.id,
            'techpack_id': self.id,
            'product_id': self.product_tmpl_id.product_variant_id.id,
            'style_ref': self.style_no,
            'order_qty': self.order_qty,
            'ship_date': self.ex_factory_date,
            'sale_order_id': self.sale_order_ids[:1].id,
            'colors': ', '.join(self.colorway_ids.mapped('name')),
            'sizes': ', '.join(name for _id, name in self.spec_table()['sizes']),
            'measure_ids': self._qm_measure_commands(),
            'company_id': self.company_id.id,
        })
        return {'type': 'ir.actions.act_window', 'res_model': 'qm.plan', 'res_id': plan.id, 'views': [[False, 'form']]}

    def action_view_quality_plans(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Quality Plans'),
            'res_model': 'qm.plan',
            'views': [[False, 'list'], [False, 'form']],
            'domain': [('techpack_id', '=', self.id)],
            'context': {'default_techpack_id': self.id, 'default_partner_id': self.partner_id.id},
        }
