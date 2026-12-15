"""Sewing line plan from the construction (operation bulletin), the way Bangladesh factories
balance a line:

    target / hour at 100 %   = operators × 60 ÷ total SMV
    target / hour            = that × line efficiency
    target / day             = target / hour × working hours
    pitch time (min)         = total SMV ÷ operators
    manpower of an operation = its SMV ÷ pitch time   (all operations add up to the operators)
    machines of a type       = manpower of its operations, rounded up
"""
import math

from markupsafe import Markup, escape

from odoo import api, fields, models


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    line_operators = fields.Integer('Operators on the Line', default=30,
                                    help='Sewing operators and helpers of the line that makes this style')
    working_hours = fields.Float('Working Hours / Day', default=10.0, digits=(16, 1),
                                 help='Hours the line works in a day, overtime included')
    pitch_time = fields.Float('Pitch Time (min)', compute='_compute_line_plan', digits=(16, 3),
                              help='Total SMV ÷ operators: the work one operator gets in a balanced line')
    target_full_hr = fields.Integer('Target / Hour at 100 %', compute='_compute_line_plan')
    target_hr = fields.Integer('Target / Hour', compute='_compute_line_plan',
                               help='At the line efficiency of the costing')
    target_day = fields.Integer('Target / Day', compute='_compute_line_plan')
    line_days = fields.Float('Line Days for the Order', compute='_compute_line_plan', digits=(16, 1))
    machine_summary = fields.Html('Machines Needed', compute='_compute_line_plan', sanitize=False)

    @api.depends('total_smv', 'line_operators', 'working_hours', 'efficiency', 'order_qty',
                 'operation_ids.smv', 'operation_ids.machine_id')
    def _compute_line_plan(self):
        for tp in self:
            smv, operators = tp.total_smv, tp.line_operators
            if smv <= 0 or operators <= 0:
                tp.update({'pitch_time': 0.0, 'target_full_hr': 0, 'target_hr': 0, 'target_day': 0,
                           'line_days': 0.0, 'machine_summary': False})
                continue
            full_hr = operators * 60 / smv
            target_hr = full_hr * (tp.efficiency or 0.0) / 100
            target_day = target_hr * (tp.working_hours or 0.0)
            tp.update({
                'pitch_time': smv / operators,
                'target_full_hr': round(full_hr),
                'target_hr': round(target_hr),
                'target_day': round(target_day),
                'line_days': (tp.order_qty / target_day) if target_day else 0.0,
                'machine_summary': tp._machine_summary_html(),
            })

    def machine_needs(self):
        """[(machine name or 'Manual / helper', manpower, machines)] of the balanced line."""
        self.ensure_one()
        smv = sum(self.operation_ids.mapped('smv'))
        if smv <= 0 or self.line_operators <= 0:
            return []
        needs = {}
        for operation in self.operation_ids:
            key = operation.machine_id
            needs[key] = needs.get(key, 0.0) + operation.smv * self.line_operators / smv
        result = []
        for machine, manpower in sorted(needs.items(), key=lambda item: -item[1]):
            manual = not machine or machine.code in ('Manual', 'Iron')
            name = machine.display_name if machine else self.env._('Manual / helper')
            result.append((name, manpower, 0 if manual else math.ceil(manpower - 0.05)))
        return result

    def _machine_summary_html(self):
        rows = self.machine_needs()
        if not rows:
            return False
        head = Markup('<table class="table table-sm o_tp_machine_table mb-0"><thead><tr><th>%s</th>'
                      '<th class="text-end">%s</th><th class="text-end">%s</th></tr></thead><tbody>') % (
            self.env._('Machine'), self.env._('Manpower'), self.env._('Machines'))
        body = Markup('').join(
            Markup('<tr><td>%s</td><td class="text-end">%s</td><td class="text-end"><b>%s</b></td></tr>') % (
                escape(name), '%.1f' % manpower, machines or '—')
            for name, manpower, machines in rows)
        total = sum(machines for _name, _mp, machines in rows)
        foot = Markup('<tr class="o_tp_machine_total"><td>%s</td><td class="text-end">%s</td>'
                      '<td class="text-end"><b>%s</b></td></tr></tbody></table>') % (
            self.env._('Total'), '%.1f' % sum(mp for _name, mp, _m in rows), total)
        return head + body + foot

    def action_print_bulletin(self):
        return self.env.ref('techpack_modern.action_report_bulletin').report_action(self)


class TpOperation(models.Model):
    _inherit = 'tp.operation'

    name_bn = fields.Char('Operation (Bangla)', help='Name of the operation for the floor, e.g. কাঁধ জোড়া')
    target_full_hr = fields.Integer('Target / Hr (1 operator)', compute='_compute_balance',
                                    help='Pieces one operator makes in an hour at 100 %: 60 ÷ SMV')
    manpower = fields.Float('Manpower', compute='_compute_balance', digits=(16, 2),
                            help='Operators this operation needs in the balanced line: SMV ÷ pitch time')

    @api.depends('smv', 'techpack_id.total_smv', 'techpack_id.line_operators')
    def _compute_balance(self):
        for operation in self:
            tp = operation.techpack_id
            operation.target_full_hr = round(60 / operation.smv) if operation.smv > 0 else 0
            # SMV ÷ pitch time, pitch time = total SMV ÷ operators
            operation.manpower = (operation.smv * tp.line_operators / tp.total_smv) if tp.total_smv > 0 else 0.0


class TpOperationTemplate(models.Model):
    _inherit = 'tp.operation.template'

    name_bn = fields.Char('Operation (Bangla)')
