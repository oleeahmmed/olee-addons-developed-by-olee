from odoo import fields, models

LINE_TYPES = [
    ('cutting', 'Cutting'),
    ('sewing', 'Sewing Line'),
    ('finishing', 'Finishing'),
    ('packing', 'Packing'),
    ('store', 'Store / Warehouse'),
    ('other', 'Other'),
]


class QmLine(models.Model):
    """A production line or section where inspections are made (Sewing Line 1, Finishing…)."""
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
    target_dhu = fields.Float(string='Target DHU', default=5.0,
                              help='Defects per hundred units the line should stay under.')
