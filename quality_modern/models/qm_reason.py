from odoo import fields, models

CATEGORIES = [
    ('man', 'Man (operator)'),
    ('machine', 'Machine'),
    ('material', 'Material'),
    ('method', 'Method'),
    ('measurement', 'Measurement'),
    ('environment', 'Environment'),
]


class QmReason(models.Model):
    """Root cause of an alert, grouped by the 6M of the fishbone (Ishikawa) diagram."""
    _name = 'qm.reason'
    _description = 'Root Cause'
    _order = 'category, name'

    name = fields.Char(required=True, translate=True)
    category = fields.Selection(CATEGORIES, required=True, default='method')
    active = fields.Boolean(default=True)
