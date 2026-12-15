from odoo import api, fields, models

from . import aql
from .constants import HOURS, SEVERITIES, TLS_ACTIONS, TLS_COLORS


class QmInspectionLine(models.AbstractModel):
    _name = 'qm.inspection.line'
    _description = 'Inspection Line'
    _order = 'inspection_id, sequence, id'

    sequence = fields.Integer(default=10)
    inspection_id = fields.Many2one('qm.inspection', required=True, ondelete='cascade', index=True)


class QmInspectionDefect(models.Model):
    """Defects found, by type and severity (the buyer's criteria rate them when it has one)."""
    _name = 'qm.inspection.defect'
    _inherit = 'qm.inspection.line'
    _description = 'Inspection Defect'

    defect_id = fields.Many2one('qm.defect', string='Defect', required=True)
    area = fields.Selection(related='defect_id.area', store=True)
    severity = fields.Selection(SEVERITIES, compute='_compute_severity', store=True, readonly=False, required=True,
                                precompute=True)
    qty = fields.Integer(string='Qty', default=1, required=True)
    size = fields.Char()
    location = fields.Char(help='Where on the garment / roll, e.g. "left sleeve", "back neck".')
    note = fields.Char()
    picture = fields.Image(max_width=1024, max_height=1024)
    # for the defect analysis (Pareto by stage, buyer, line, period)
    stage = fields.Selection(related='inspection_id.stage', store=True)
    date = fields.Datetime(related='inspection_id.date', store=True)
    plan_id = fields.Many2one(related='inspection_id.plan_id', store=True)
    partner_id = fields.Many2one(related='inspection_id.partner_id', store=True, string='Buyer')
    line_id = fields.Many2one(related='inspection_id.line_id', store=True)
    state = fields.Selection(related='inspection_id.state', store=True, string='Inspection Status')
    company_id = fields.Many2one(related='inspection_id.company_id', store=True)

    @api.depends('defect_id', 'inspection_id.plan_id')
    def _compute_severity(self):
        for line in self:
            criteria = line.inspection_id.plan_id.defect_ids.filtered(lambda c: c.defect_id == line.defect_id)[:1]
            line.severity = criteria.severity or line.defect_id.severity or line.severity or 'major'

    _qty_positive = models.Constraint('CHECK(qty >= 0)', 'Defect quantities cannot be negative.')


class QmInspectionMeasure(models.Model):
    """One point of measure (POM) for one size: spec, tolerance, what was measured."""
    _name = 'qm.inspection.measure'
    _inherit = 'qm.inspection.line'
    _description = 'Inspection Measurement'

    pom = fields.Char(string='Point of Measure', required=True)
    size = fields.Char()
    spec = fields.Float(digits=(16, 2))
    tol_minus = fields.Float(string='Tol −', digits=(16, 2))
    tol_plus = fields.Float(string='Tol +', digits=(16, 2))
    actual = fields.Float(digits=(16, 2))
    measured = fields.Boolean(compute='_compute_deviation', store=True)
    deviation = fields.Float(compute='_compute_deviation', store=True, digits=(16, 2))
    within_tolerance = fields.Boolean(string='OK', compute='_compute_deviation', store=True)

    @api.depends('spec', 'tol_minus', 'tol_plus', 'actual')
    def _compute_deviation(self):
        for line in self:
            line.measured = bool(line.actual)
            line.deviation = line.actual - line.spec if line.actual else 0.0
            line.within_tolerance = not line.actual or (-abs(line.tol_minus) <= line.deviation <= abs(line.tol_plus))


class QmInspectionCheck(models.Model):
    """One checklist item: OK, Not OK or not applicable."""
    _name = 'qm.inspection.check'
    _inherit = 'qm.inspection.line'
    _description = 'Inspection Checklist Item'

    name = fields.Char(string='Check', required=True)
    critical = fields.Boolean(help='Not OK fails the whole inspection.')
    instructions = fields.Char()
    result = fields.Selection([('todo', 'To Check'), ('pass', 'OK'), ('fail', 'Not OK'), ('na', 'N/A')],
                              default='todo', required=True)
    note = fields.Char(string='Remark')


class QmInspectionTest(models.Model):
    """A test result against the buyer's requirement (min / max, grade or pass / fail)."""
    _name = 'qm.inspection.test'
    _inherit = 'qm.inspection.line'
    _description = 'Inspection Test'

    method_id = fields.Many2one('qm.test.method', string='Test', required=True)
    result_type = fields.Selection(related='method_id.result_type', string='Result Type')
    unit = fields.Char(related='method_id.unit')
    standard = fields.Char(related='method_id.standard', string='Test Standard')
    min_value = fields.Float(string='Min', digits=(16, 2), compute='_compute_limits', store=True, readonly=False,
                             precompute=True, copy=True)
    max_value = fields.Float(string='Max', digits=(16, 2), compute='_compute_limits', store=True, readonly=False,
                             precompute=True, copy=True)
    value = fields.Float(string='Result Value', digits=(16, 2))
    tested = fields.Boolean(string='Done', help='The test was made (a 0 result is a result too).')
    manual_result = fields.Selection([('pass', 'Pass'), ('fail', 'Fail')], string='Pass / Fail')
    result = fields.Selection([('pending', 'Pending'), ('pass', 'Pass'), ('fail', 'Fail')],
                              compute='_compute_result', store=True)
    note = fields.Char()

    @api.depends('method_id')
    def _compute_limits(self):
        for test in self:
            test.min_value = test.method_id.default_min
            test.max_value = test.method_id.default_max

    @api.onchange('value')
    def _onchange_value(self):
        if self.value:
            self.tested = True

    @api.depends('result_type', 'value', 'tested', 'manual_result', 'min_value', 'max_value')
    def _compute_result(self):
        for test in self:
            if test.result_type == 'pass_fail':
                test.result = test.manual_result or 'pending'
            elif not (test.tested or test.value):
                test.result = 'pending'
            elif test.result_type == 'grade':
                test.result = 'pass' if test.value >= test.min_value else 'fail'
            else:
                too_low = test.value < test.min_value
                too_high = bool(test.max_value) and test.value > test.max_value
                test.result = 'fail' if too_low or too_high else 'pass'


class QmInspectionItem(models.Model):
    """Incoming: one material received (fabric, thread, button, zipper, label, carton…),
    judged on its own AQL sample (code letter of its quantity, the plan's incoming AQL)."""
    _name = 'qm.inspection.item'
    _inherit = 'qm.inspection.line'
    _description = 'Incoming Material'

    product_id = fields.Many2one('product.product', string='Material', required=True)
    description = fields.Char(help='Colour, size, spec as ordered.')
    received_qty = fields.Integer(string='Received')
    sample_size = fields.Integer(compute='_compute_sampling', store=True, string='Sample')
    accept = fields.Integer(compute='_compute_sampling', store=True, string='Ac')
    reject = fields.Integer(compute='_compute_sampling', store=True, string='Re')
    defects_found = fields.Integer(string='Defects Found')
    qty_ok = fields.Boolean(string='Qty OK', default=True, help='Quantity matches the packing list / PO.')
    shade_ok = fields.Boolean(string='Colour OK', default=True, help='Colour / shade matches the approved trim card.')
    spec_ok = fields.Boolean(string='Spec OK', default=True, help='Size, spec and content are as ordered.')
    result = fields.Selection([('pass', 'Accepted'), ('fail', 'Rejected')], compute='_compute_result', store=True)
    note = fields.Char()

    @api.depends('received_qty', 'inspection_id.level', 'inspection_id.aql_major')
    def _compute_sampling(self):
        for item in self:
            if not item.received_qty:
                item.update({'sample_size': 0, 'accept': 0, 'reject': 1})
                continue
            _letter, sample, limits = aql.sampling(
                item.received_qty, item.inspection_id.level or 'II', {'major': item.inspection_id.aql_major or '2.5'})
            item.update({'sample_size': sample, 'accept': limits['major'][0], 'reject': limits['major'][1]})

    @api.depends('defects_found', 'reject', 'qty_ok', 'shade_ok', 'spec_ok')
    def _compute_result(self):
        for item in self:
            failed = item.defects_found >= max(item.reject, 1) or not (item.qty_ok and item.shade_ok and item.spec_ok)
            item.result = 'fail' if failed else 'pass'


class QmInspectionRoll(models.Model):
    """Fabric: one roll by the 4-point system (ASTM D5430).

    Defects score 1 to 4 points by length (≤ 3", 3-6", 6-9", > 9" or a hole). Points per
    100 square yards = points × 3600 ÷ (yards inspected × cuttable width in inches)."""
    _name = 'qm.inspection.roll'
    _inherit = 'qm.inspection.line'
    _description = 'Inspected Fabric Roll'

    roll_no = fields.Char(string='Roll No.', required=True)
    shade = fields.Char(string='Shade / Batch')
    ticket_length = fields.Float(string='Ticket (yd)', digits=(16, 2))
    actual_length = fields.Float(string='Actual (yd)', digits=(16, 2), required=True)
    width = fields.Float(string='Width (in)', digits=(16, 2), required=True)
    points_1 = fields.Integer(string='1 pt', help='Defects up to 3 inches.')
    points_2 = fields.Integer(string='2 pts', help='Defects over 3 up to 6 inches.')
    points_3 = fields.Integer(string='3 pts', help='Defects over 6 up to 9 inches.')
    points_4 = fields.Integer(string='4 pts', help='Defects over 9 inches, and holes.')
    total_points = fields.Integer(compute='_compute_points', store=True, string='Points')
    points_per_100 = fields.Float(compute='_compute_points', store=True, string='Pts / 100 yd²', digits=(16, 2))
    length_diff = fields.Float(compute='_compute_points', store=True, string='Short / Excess (yd)', digits=(16, 2))
    result = fields.Selection([('pass', 'Accepted'), ('fail', 'Rejected')], compute='_compute_points', store=True)
    remarks = fields.Char()

    @api.depends('points_1', 'points_2', 'points_3', 'points_4', 'actual_length', 'ticket_length', 'width',
                 'inspection_id.acceptance_points')
    def _compute_points(self):
        for roll in self:
            roll.total_points = roll.points_1 + 2 * roll.points_2 + 3 * roll.points_3 + 4 * roll.points_4
            area = roll.actual_length * roll.width
            roll.points_per_100 = roll.total_points * 3600.0 / area if area else 0.0
            roll.length_diff = roll.actual_length - roll.ticket_length if roll.ticket_length else 0.0
            roll.result = 'fail' if roll.points_per_100 > roll.inspection_id.acceptance_points else 'pass'


class QmInspectionOperator(models.Model):
    """Sewing inline: one operator in a Traffic Light round.

    The inline inspector checks a few pieces (usually 7) of every operator; by the defects
    found the operator gets green, yellow or red (limits from the plan). Red operators get an
    action (counselling, training, machine) and are checked again in the next round."""
    _name = 'qm.inspection.operator'
    _inherit = 'qm.inspection.line'
    _description = 'Inline Operator Check'

    employee_id = fields.Many2one('hr.employee', string='Operator')
    operation = fields.Char()
    machine_no = fields.Char(string='Machine')
    checked_qty = fields.Integer(string='Checked', default=lambda self: self._default_checked())
    defects = fields.Integer()
    defect_id = fields.Many2one('qm.defect', string='Main Defect')
    color = fields.Selection(TLS_COLORS, compute='_compute_color', store=True, string='Light')
    action = fields.Selection(TLS_ACTIONS, default='none')
    note = fields.Char()

    def _default_checked(self):
        return self.env.context.get('qm_tls_sample') or 7

    @api.depends('defects', 'inspection_id.tls_yellow', 'inspection_id.tls_red')
    def _compute_color(self):
        for operator in self:
            inspection = operator.inspection_id
            red = max(inspection.tls_red or 2, 1)
            yellow = max(inspection.tls_yellow or 1, 1)
            if operator.defects >= red:
                operator.color = 'red'
            elif operator.defects >= yellow:
                operator.color = 'yellow'
            else:
                operator.color = 'green'


class QmInspectionHour(models.Model):
    """End-line: one hour of the sheet."""
    _name = 'qm.inspection.hour'
    _inherit = 'qm.inspection.line'
    _description = 'End-line Hour'

    hour = fields.Selection(HOURS, required=True, default='1')
    checked_qty = fields.Integer(string='Checked')
    defective_qty = fields.Integer(string='Defective')
    defects = fields.Integer()
    rework_ok_qty = fields.Integer(string='Reworked OK')
    reject_qty = fields.Integer(string='Rejects')
    dhu = fields.Float(string='DHU', compute='_compute_dhu', store=True, digits=(16, 2))
    note = fields.Char()

    @api.depends('checked_qty', 'defects')
    def _compute_dhu(self):
        for hour in self:
            hour.dhu = hour.defects * 100.0 / hour.checked_qty if hour.checked_qty else 0.0

    _defective_le_checked = models.Constraint(
        'CHECK(defective_qty <= checked_qty)', 'Defective pieces cannot be more than the pieces checked.')


class QmInspectionCarton(models.Model):
    """Packing: one carton opened in the carton audit."""
    _name = 'qm.inspection.carton'
    _inherit = 'qm.inspection.line'
    _description = 'Audited Carton'

    carton_no = fields.Char(string='Carton No.', required=True)
    color = fields.Char(string='Colour')
    size = fields.Char(string='Size / Ratio')
    qty_expected = fields.Integer(string='Qty (packing list)')
    qty_found = fields.Integer(string='Qty Found')
    assortment_ok = fields.Boolean(string='Assortment', default=True, help='Colour / size assortment as per packing list.')
    barcode_ok = fields.Boolean(string='Barcode', default=True, help='Carton and polybag barcodes scan right.')
    marks_ok = fields.Boolean(string='Marks', default=True, help='Shipping marks, labels and stickers as required.')
    condition_ok = fields.Boolean(string='Condition', default=True, help='Carton not damaged, wet or under weight.')
    result = fields.Selection([('pass', 'OK'), ('fail', 'Not OK')], compute='_compute_result', store=True)
    note = fields.Char()

    @api.depends('qty_expected', 'qty_found', 'assortment_ok', 'barcode_ok', 'marks_ok', 'condition_ok')
    def _compute_result(self):
        for carton in self:
            qty_ok = not carton.qty_expected or carton.qty_found == carton.qty_expected
            ok = qty_ok and carton.assortment_ok and carton.barcode_ok and carton.marks_ok and carton.condition_ok
            carton.result = 'pass' if ok else 'fail'
