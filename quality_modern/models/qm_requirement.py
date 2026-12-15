from odoo import api, fields, models

from . import aql
from .constants import LEVELS, SEVERITIES, STAGES

ASSORTMENTS = [
    ('sss', 'Solid colour, solid size'),
    ('ssa', 'Solid colour, assorted sizes'),
    ('asa', 'Assorted colours and sizes'),
]
# the settings a buyer standard hands down to a plan (and a plan to its inspections)
REQUIREMENT_FIELDS = [
    'aql_level', 'aql_critical', 'aql_major', 'aql_minor', 'incoming_level', 'incoming_aql',
    'fabric_points', 'cutting_max_pct', 'target_dhu_inline', 'target_dhu_endline', 'target_dhu_finishing',
    'tls_sample', 'tls_yellow', 'tls_red', 'measure_as_major', 'assortment', 'pcs_per_carton',
    'carton_mark', 'packing_note',
]
# requirement lines (One2many on the standard and on the plan, same names)
REQUIREMENT_LINES = ['test_ids', 'check_ids', 'defect_ids', 'measure_ids']


class QmRequirementMixin(models.AbstractModel):
    """What the buyer asks for: AQL, defect criteria, measurements, tests, targets, packing.

    Shared by the buyer's Quality Standard (the template) and the order's Quality Plan
    (the copy the inspections follow)."""
    _name = 'qm.requirement.mixin'
    _description = 'Quality Requirements'

    # final inspection (AQL)
    aql_level = fields.Selection(LEVELS, string='Inspection Level', default='II', required=True)
    aql_critical = fields.Selection(aql.AQL_SELECTION, string='Critical AQL', default='0', required=True)
    aql_major = fields.Selection(aql.AQL_SELECTION, string='Major AQL', default='2.5', required=True)
    aql_minor = fields.Selection(aql.AQL_SELECTION, string='Minor AQL', default='4.0', required=True)
    measure_as_major = fields.Boolean(
        string='Out of Tolerance = Major', default=True,
        help='A measurement out of tolerance counts as a major defect (most buyer manuals).')
    # incoming trims and accessories
    incoming_level = fields.Selection(LEVELS, string='Incoming Level', default='II', required=True)
    incoming_aql = fields.Selection(aql.AQL_SELECTION, string='Incoming AQL', default='2.5', required=True,
                                    help='AQL of trims and accessories (buttons, zippers, labels…).')
    # fabric
    fabric_points = fields.Float(string='Fabric Acceptance (pts / 100 yd²)', default=40.0, digits=(16, 1),
                                 help='4-point system: a roll above this is rejected, and the lot fails '
                                      'when its average is above it.')
    # cutting
    cutting_max_pct = fields.Float(string='Cutting: Max Defective %', default=2.0, digits=(16, 2),
                                   help='Defective panels × 100 ÷ panels checked, above which the cutting fails.')
    # sewing and finishing
    target_dhu_inline = fields.Float(string='Inline Target DHU', default=5.0, digits=(16, 2))
    target_dhu_endline = fields.Float(string='End-line Target DHU', default=4.0, digits=(16, 2))
    target_dhu_finishing = fields.Float(string='Finishing Target DHU', default=2.5, digits=(16, 2))
    tls_sample = fields.Integer(string='Traffic Light: Pieces per Operator', default=7)
    tls_yellow = fields.Integer(string='Yellow from (defects)', default=1)
    tls_red = fields.Integer(string='Red from (defects)', default=2)
    # packing
    assortment = fields.Selection(ASSORTMENTS, default='ssa')
    pcs_per_carton = fields.Integer(string='Pieces per Carton')
    carton_mark = fields.Text(string='Shipping Marks', help='What the carton must show (main and side marks).')
    packing_note = fields.Html(string='Packing Instructions')


class QmRequirementLine(models.AbstractModel):
    """A line of a standard or of a plan (one of the two is set)."""
    _name = 'qm.requirement.line'
    _description = 'Quality Requirement Line'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    standard_id = fields.Many2one('qm.standard', ondelete='cascade', index='btree_not_null')
    plan_id = fields.Many2one('qm.plan', ondelete='cascade', index='btree_not_null')

    def _values_for_plan(self):
        """Create values of these lines for a plan (copied from a standard or another plan)."""
        return self.copy_data({'standard_id': False, 'plan_id': False})


class QmRequirementTest(models.Model):
    _name = 'qm.requirement.test'
    _inherit = 'qm.requirement.line'
    _description = 'Testing Requirement'

    method_id = fields.Many2one('qm.test.method', string='Test', required=True)
    method_stage = fields.Selection(related='method_id.stage', string='Tested On')
    result_type = fields.Selection(related='method_id.result_type')
    unit = fields.Char(related='method_id.unit')
    standard = fields.Char(related='method_id.standard', string='Test Standard')
    min_value = fields.Float(string='Min', digits=(16, 2), compute='_compute_limits', store=True,
                             readonly=False, precompute=True, copy=True)
    max_value = fields.Float(string='Max', digits=(16, 2), compute='_compute_limits', store=True,
                             readonly=False, precompute=True, copy=True)
    note = fields.Char()

    @api.depends('method_id')
    def _compute_limits(self):
        for line in self:
            line.min_value = line.method_id.default_min
            line.max_value = line.method_id.default_max


class QmRequirementCheck(models.Model):
    _name = 'qm.requirement.check'
    _inherit = 'qm.requirement.line'
    _description = 'Checklist Requirement'
    _order = 'stage, sequence, id'

    stage = fields.Selection(STAGES, required=True, default='final')
    name = fields.Char(string='Check', required=True)
    critical = fields.Boolean(help='Not OK fails the whole inspection.')
    instructions = fields.Char()


class QmRequirementDefect(models.Model):
    """Defect criteria: how this buyer rates a defect (critical / major / minor)."""
    _name = 'qm.requirement.defect'
    _inherit = 'qm.requirement.line'
    _description = 'Defect Criteria'

    defect_id = fields.Many2one('qm.defect', string='Defect', required=True)
    area = fields.Selection(related='defect_id.area')
    default_severity = fields.Selection(related='defect_id.severity', string='Library Severity')
    severity = fields.Selection(SEVERITIES, string="Buyer's Severity", required=True, default='major')
    note = fields.Char()

    @api.onchange('defect_id')
    def _onchange_defect_id(self):
        if self.defect_id:
            self.severity = self.defect_id.severity


class QmRequirementMeasure(models.Model):
    """One point of measure (POM) of the measurement chart, for one size."""
    _name = 'qm.requirement.measure'
    _inherit = 'qm.requirement.line'
    _description = 'Measurement Requirement'

    pom = fields.Char(string='Point of Measure', required=True)
    size = fields.Char()
    spec = fields.Float(digits=(16, 2))
    tol_minus = fields.Float(string='Tol −', digits=(16, 2))
    tol_plus = fields.Float(string='Tol +', digits=(16, 2))
