"""Time & Action (TNA) plan of an order: the critical path from order confirmation to
ex-factory, planned backwards from the ex-factory date the way merchandisers do it.

Each task has a planned date (ex-factory − days before) and an actual date. Lab dips, the
fit / size set / PP samples and the buyer's tech pack approval close their task by themselves.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from .constants import TNA_STATUS

DUE_SOON_DAYS = 3


class TpTnaTemplate(models.Model):
    """A task of the standard TNA calendar (Configuration ▸ TNA Tasks)."""
    _name = 'tp.tna.template'
    _description = 'TNA Task'
    _order = 'sequence, days_before desc, id'

    name = fields.Char('Task', required=True, translate=True)
    code = fields.Char(help='Key of the task when the system closes it by itself: lab_dip, fit_sample, '
                            'size_set, pp_sample, techpack_approval')
    sequence = fields.Integer(default=10)
    days_before = fields.Integer('Days before Ex-Factory', required=True,
                                 help='Planned date = ex-factory date − these days (0 = ex-factory day)')
    active = fields.Boolean(default=True)


class TpTnaLine(models.Model):
    """A task of one style's TNA plan."""
    _name = 'tp.tna.line'
    _description = 'TNA Task of a Style'
    _order = 'techpack_id, planned_date, sequence, id'

    techpack_id = fields.Many2one('tp.techpack', string='Tech Pack', required=True, ondelete='cascade', index=True)
    partner_id = fields.Many2one(related='techpack_id.partner_id', store=True, string='Buyer')
    style_no = fields.Char(related='techpack_id.style_no', store=True, string='Style')
    company_id = fields.Many2one(related='techpack_id.company_id', store=True)
    template_id = fields.Many2one('tp.tna.template', string='Standard Task', ondelete='set null')
    code = fields.Char()
    sequence = fields.Integer(default=10)
    name = fields.Char('Task', required=True)
    planned_date = fields.Date('Planned', required=True)
    actual_date = fields.Date('Done On')
    user_id = fields.Many2one('res.users', string='Responsible', domain="[('share', '=', False)]")
    note = fields.Char('Remarks')
    status = fields.Selection(TNA_STATUS, compute='_compute_status')
    delay_days = fields.Integer('Days Late', compute='_compute_status',
                                help='Done: days after the plan. Open: days past the plan today.')

    @api.depends('planned_date', 'actual_date')
    def _compute_status(self):
        today = fields.Date.context_today(self)
        for line in self:
            planned = line.planned_date
            if line.actual_date:
                line.status = 'done'
                line.delay_days = max((line.actual_date - planned).days, 0) if planned else 0
            elif planned and planned < today:
                line.status = 'late'
                line.delay_days = (today - planned).days
            else:
                line.status = 'soon' if planned and (planned - today).days <= DUE_SOON_DAYS else 'open'
                line.delay_days = 0

    def action_done(self):
        self.filtered(lambda line: not line.actual_date).write({'actual_date': fields.Date.context_today(self)})

    def action_open_techpack(self):
        self.ensure_one()
        return self.techpack_id._open(self.techpack_id)


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    tna_line_ids = fields.One2many('tp.tna.line', 'techpack_id', string='TNA Plan', copy=False)
    tna_late_count = fields.Integer('TNA Tasks Late', compute='_compute_tna', search='_search_tna_late')
    tna_next = fields.Char('Next TNA Task', compute='_compute_tna')

    @api.depends('tna_line_ids.planned_date', 'tna_line_ids.actual_date', 'tna_line_ids.name')
    def _compute_tna(self):
        today = fields.Date.context_today(self)
        for tp in self:
            open_lines = tp.tna_line_ids.filtered(lambda line: not line.actual_date).sorted('planned_date')
            tp.tna_late_count = len(open_lines.filtered(lambda line: line.planned_date < today))
            upcoming = open_lines.filtered(lambda line: line.planned_date >= today)[:1]
            tp.tna_next = '%s · %s' % (upcoming.name, upcoming.planned_date.strftime('%d %b')) if upcoming else False

    def _search_tna_late(self, operator, value):
        if operator not in ('>', '>=', '=', '!=') or not isinstance(value, int):
            return NotImplemented
        late = self.env['tp.tna.line']._search([
            ('actual_date', '=', False), ('planned_date', '<', fields.Date.context_today(self)),
        ])
        has_late = (operator in ('>', '!=') and value == 0) or (operator == '>=' and value == 1) \
            or (operator == '=' and value != 0)
        domain = [('tna_line_ids', 'any', late)]
        return domain if has_late else ['!', *domain]

    def action_tna_plan(self):
        """Make the TNA plan from the standard tasks, or move its planned dates after the
        ex-factory date changed (done tasks keep their dates)."""
        templates = self.env['tp.tna.template'].search([])
        for tp in self:
            if not tp.ex_factory_date:
                raise UserError(self.env._('%s: set the ex-factory date first: the plan counts back from it.',
                                           tp.display_name))
            existing = {line.template_id: line for line in tp.tna_line_ids if line.template_id}
            commands = []
            for template in templates:
                planned = tp.ex_factory_date - timedelta(days=template.days_before)
                line = existing.get(template)
                if line:
                    if not line.actual_date:
                        line.planned_date = planned
                    continue
                commands.append(fields.Command.create({
                    'template_id': template.id, 'code': template.code, 'sequence': template.sequence,
                    'name': template.name, 'planned_date': planned, 'user_id': tp.user_id.id,
                }))
            if commands:
                tp.tna_line_ids = commands
            tp._tna_auto_done()
        return True

    def _tna_done(self, code, date=None):
        """Close the open TNA task `code` of these tech packs (a lab dip / sample was approved…)."""
        if not code:
            return
        lines = self.tna_line_ids.filtered(lambda line: line.code == code and not line.actual_date)
        if lines:
            lines.actual_date = date or fields.Date.context_today(self)

    def _tna_auto_done(self):
        """Tasks already done when the plan is made."""
        for tp in self:
            if tp.colorway_ids and all(c.lab_dip_state == 'approved' for c in tp.colorway_ids):
                tp._tna_done('lab_dip', max(filter(None, tp.colorway_ids.mapped('lab_dip_date')), default=None))
            if tp.approved_date:
                tp._tna_done('techpack_approval', tp.approved_date)
            for sample in tp.sample_ids.filtered(lambda s: s.state in ('approved', 'approved_comments')):
                tp._tna_done(sample._tna_code(), sample.comment_date)

    def action_approve(self):
        result = super().action_approve()
        for tp in self:
            tp._tna_done('techpack_approval', tp.approved_date)
        return result

    def action_view_tna(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('TNA · %s', self.display_name),
            'res_model': 'tp.tna.line',
            'views': [[False, 'list']],
            'domain': [('techpack_id', '=', self.id)],
            'context': {'default_techpack_id': self.id},
        }


class TpColorway(models.Model):
    _inherit = 'tp.colorway'

    def write(self, vals):
        result = super().write(vals)
        if vals.get('lab_dip_state') == 'approved':
            for tp in self.techpack_id:
                if tp.colorway_ids and all(c.lab_dip_state == 'approved' for c in tp.colorway_ids):
                    tp._tna_done('lab_dip', max(filter(None, tp.colorway_ids.mapped('lab_dip_date')), default=None))
        return result
