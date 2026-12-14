from odoo import fields, models

DEFECT_AREAS = [
    ('fabric', 'Fabric'),
    ('cutting', 'Cutting'),
    ('sewing', 'Sewing / Workmanship'),
    ('measurement', 'Measurement'),
    ('print', 'Print / Embroidery'),
    ('wash', 'Washing / Dyeing'),
    ('finishing', 'Finishing / Ironing'),
    ('accessories', 'Trims & Accessories'),
    ('packing', 'Packing & Labelling'),
    ('other', 'Other'),
]
SEVERITIES = [('critical', 'Critical'), ('major', 'Major'), ('minor', 'Minor')]


class QmDefect(models.Model):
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
