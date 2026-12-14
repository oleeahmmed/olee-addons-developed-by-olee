from odoo import fields, models


class QmTeam(models.Model):
    _name = 'qm.team'
    _description = 'Quality Team'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    color = fields.Integer()
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    leader_id = fields.Many2one('res.users', string='Team Leader', domain="[('share', '=', False)]")
    member_ids = fields.Many2many('res.users', string='Members', domain="[('share', '=', False)]")
    check_count = fields.Integer(compute='_compute_counts')
    alert_count = fields.Integer(compute='_compute_counts')

    def _compute_counts(self):
        checks = dict(self.env['qm.check']._read_group(
            [('team_id', 'in', self.ids), ('quality_state', '=', 'none')], ['team_id'], ['__count']))
        alerts = dict(self.env['qm.alert']._read_group(
            [('team_id', 'in', self.ids), ('stage_id.done', '=', False)], ['team_id'], ['__count']))
        for team in self:
            team.check_count = checks.get(team, 0)
            team.alert_count = alerts.get(team, 0)
