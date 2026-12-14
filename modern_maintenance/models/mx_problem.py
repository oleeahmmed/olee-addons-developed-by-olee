from odoo import fields, models


class MxProblem(models.Model):
    """A common machine problem, tapped on the Machine Desk (thread breaking, skip stitch…)."""

    _name = 'mx.problem'
    _description = 'Machine Problem'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
