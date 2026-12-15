from odoo import Command, api, fields, models


class QmStandard(models.Model):
    """A buyer's quality standard (from the buyer's quality manual): AQL, defect criteria,
    measurement tolerances, testing requirements, checklists and packing rules.

    Every order of that buyer gets a Quality Plan copied from it, which can then be adjusted
    for the order (sizes, measurement chart, extra tests)."""
    _name = 'qm.standard'
    _inherit = ['qm.requirement.mixin', 'mail.thread']
    _description = 'Buyer Quality Standard'
    _order = 'sequence, name'

    name = fields.Char(required=True, tracking=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    partner_id = fields.Many2one('res.partner', string='Buyer', tracking=True,
                                 help='The buyer this standard belongs to; new plans of this buyer use it.')
    test_ids = fields.One2many('qm.requirement.test', 'standard_id', string='Testing Requirements', copy=True)
    check_ids = fields.One2many('qm.requirement.check', 'standard_id', string='Checklists', copy=True)
    defect_ids = fields.One2many('qm.requirement.defect', 'standard_id', string='Defect Criteria', copy=True)
    measure_ids = fields.One2many('qm.requirement.measure', 'standard_id', string='Measurement Chart', copy=True)
    note = fields.Html(string='Buyer Manual Notes')
    plan_count = fields.Integer(compute='_compute_plan_count')

    @api.model_create_multi
    def create(self, vals_list):
        standards = super().create(vals_list)
        standards.filtered(lambda s: not s.check_ids).action_load_checklists()
        return standards

    def _compute_plan_count(self):
        counts = dict(self.env['qm.plan']._read_group([('standard_id', 'in', self.ids)], ['standard_id'], ['__count']))
        for standard in self:
            standard.plan_count = counts.get(standard, 0)

    def action_load_checklists(self):
        """Fill in the default checklist of every stage (Configuration → Checklist Library)."""
        items = self.env['qm.checklist.item'].search([])
        for standard in self:
            have = {(check.stage, check.name) for check in standard.check_ids}
            standard.check_ids = [
                Command.create({
                    'stage': item.stage, 'name': item.name, 'critical': item.critical,
                    'instructions': item.instructions, 'sequence': item.sequence,
                })
                for item in items if (item.stage, item.name) not in have
            ]
        return True

    def action_view_plans(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_plan_window')
        action['domain'] = [('standard_id', '=', self.id)]
        action['context'] = {'default_standard_id': self.id, 'default_partner_id': self.partner_id.id}
        return action
