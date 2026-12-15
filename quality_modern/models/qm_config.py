from odoo import fields, models

from .constants import DEFECT_AREAS, SEVERITIES, STAGES

LINE_TYPES = [
    ('store', 'Store / Warehouse'),
    ('cutting', 'Cutting'),
    ('sewing', 'Sewing Line'),
    ('finishing', 'Finishing'),
    ('packing', 'Packing'),
    ('other', 'Other'),
]
ROOT_CAUSES = [
    ('man', 'Man (operator)'),
    ('machine', 'Machine'),
    ('material', 'Material'),
    ('method', 'Method'),
    ('measurement', 'Measurement'),
    ('environment', 'Environment'),
]


class QmDefect(models.Model):
    """The defect library: what can go wrong, where, and how bad it is by default.
    A buyer standard can rate a defect differently (Defect Criteria)."""
    _name = 'qm.defect'
    _description = 'Defect Type'
    _order = 'area, sequence, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    area = fields.Selection(DEFECT_AREAS, required=True, default='sewing')
    severity = fields.Selection(SEVERITIES, string='Default Severity', required=True, default='major')
    description = fields.Text(translate=True)

    _code_uniq = models.Constraint('unique(code)', 'Defect codes must be unique.')

    def _compute_display_name(self):
        for defect in self:
            defect.display_name = '[%s] %s' % (defect.code, defect.name) if defect.code else defect.name


class QmLine(models.Model):
    """A production line or section where goods are inspected (Cutting 1, Sewing Line 4…)."""
    _name = 'qm.line'
    _description = 'Production Line / Section'
    _order = 'floor, sequence, name'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    line_type = fields.Selection(LINE_TYPES, string='Section', required=True, default='sewing')
    floor = fields.Char(help='Floor or unit, e.g. "Floor 3" or "Unit B".')
    supervisor_id = fields.Many2one('res.users', domain="[('share', '=', False)]")
    workcenter_id = fields.Many2one('mrp.workcenter', string='Work Center')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    target_dhu = fields.Float(string='Target DHU', default=5.0, digits=(16, 2),
                              help='Defects per hundred units the line should stay under, when the '
                                   "order's quality plan sets none.")


class QmReason(models.Model):
    """Root cause of an alert, grouped by the 6M of the fishbone (Ishikawa) diagram."""
    _name = 'qm.reason'
    _description = 'Root Cause'
    _order = 'category, name'

    name = fields.Char(required=True, translate=True)
    category = fields.Selection(ROOT_CAUSES, required=True, default='method')
    active = fields.Boolean(default=True)


class QmTestMethod(models.Model):
    """A lab or floor test the buyer can ask for: GSM, shrinkage, colour fastness…"""
    _name = 'qm.test.method'
    _description = 'Test Method'
    _order = 'stage, sequence, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    stage = fields.Selection(
        [('fabric', 'Fabric'), ('garment', 'Garment / Wash'), ('trims', 'Trims')],
        string='Tested On', required=True, default='fabric',
        help='Fabric tests are made in Fabric Inspection & Testing, garment tests in the Final '
             'Inspection, trims tests in the Incoming Inspection.')
    result_type = fields.Selection(
        [('value', 'Value (min / max)'), ('grade', 'Grey scale grade (1-5)'), ('pass_fail', 'Pass / Fail')],
        string='Result', required=True, default='value')
    unit = fields.Char(help='E.g. g/m², %, grade.')
    standard = fields.Char(string='Test Standard', help='E.g. ISO 3801, ISO 5077, ISO 105-C06.')
    default_min = fields.Float(string='Min', digits=(16, 2))
    default_max = fields.Float(string='Max', digits=(16, 2),
                               help='0 means no upper limit. For a grade, Min is the lowest grade accepted.')
    description = fields.Text(translate=True)


class QmChecklistItem(models.Model):
    """The default checklist of each stage; a buyer standard copies and adjusts it."""
    _name = 'qm.checklist.item'
    _description = 'Checklist Item'
    _order = 'stage, sequence, id'

    name = fields.Char(string='Check', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    stage = fields.Selection(STAGES, required=True, default='final')
    critical = fields.Boolean(help='A critical item that is not OK fails the whole inspection.')
    instructions = fields.Char(translate=True)
