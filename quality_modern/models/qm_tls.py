from odoo import api, fields, models
from odoo.exceptions import UserError

TLS_COLORS = [('green', 'Green'), ('yellow', 'Yellow'), ('red', 'Red')]
# kanban highlight colours of Odoo's palette
TLS_COLOR_INDEX = {'green': 10, 'yellow': 3, 'red': 1}
TLS_ACTIONS = [
    ('none', 'No action yet'),
    ('counsel', 'Counselled'),
    ('train', 'Retrained'),
    ('machine', 'Machine repaired / adjusted'),
    ('method', 'Method / attachment changed'),
    ('replace', 'Operator changed'),
]


class QmTlsRound(models.Model):
    """One round of the Traffic Light System (TLS) on a sewing line.

    The inline inspector walks the line and checks a few pieces (usually 7) of every operator.
    By the defects found the operator gets a colour: green (none), yellow (1) or red (2 or more;
    the limits are set on the round). The colour card hangs at the machine; red operators are
    checked again in the next round, and an operator red in two rounds in a row gets an alert
    (retraining, machine, method) — the CAPA of the floor.
    """
    _name = 'qm.tls.round'
    _description = 'Traffic Light Round (Inline QC)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, line_id, round_no desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    state = fields.Selection([('draft', 'In Progress'), ('done', 'Done')], default='draft', required=True,
                             tracking=True, copy=False)
    date = fields.Date(default=fields.Date.context_today, required=True, tracking=True)
    round_no = fields.Integer(string='Round', copy=False,
                              help='Round of the day on this line (1st, 2nd…). Filled in when left empty.')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    line_id = fields.Many2one('qm.line', string='Line', required=True, tracking=True)
    inspector_id = fields.Many2one('res.users', string='Inline Inspector', default=lambda self: self.env.user,
                                   domain="[('share', '=', False)]")
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True)
    product_id = fields.Many2one('product.product', string='Style / Product', check_company=True)
    style_ref = fields.Char(string='Style No.')
    buyer_po = fields.Char(string='Buyer PO')
    sample_size = fields.Integer(string='Pieces per Operator', default=7, required=True)
    yellow_at = fields.Integer(string='Yellow from (defects)', default=1, required=True)
    red_at = fields.Integer(string='Red from (defects)', default=2, required=True)
    check_ids = fields.One2many('qm.tls.check', 'round_id', string='Operators', copy=True)
    operator_count = fields.Integer(compute='_compute_totals', store=True, string='Operators')
    green_count = fields.Integer(compute='_compute_totals', store=True, string='Green')
    yellow_count = fields.Integer(compute='_compute_totals', store=True, string='Yellow')
    red_count = fields.Integer(compute='_compute_totals', store=True, string='Red')
    repeat_red_count = fields.Integer(compute='_compute_totals', store=True, string='Red Again')
    checked_qty = fields.Integer(compute='_compute_totals', store=True, string='Pieces Checked')
    total_defects = fields.Integer(compute='_compute_totals', store=True, string='Defects')
    dhu = fields.Float(string='DHU', compute='_compute_totals', store=True, digits=(16, 2))
    line_color = fields.Selection(TLS_COLORS, string='Line Status', compute='_compute_totals', store=True,
                                  help='Red when any operator is red, yellow when any is yellow.')
    note = fields.Html(string='Remarks')
    alert_ids = fields.One2many('qm.alert', 'tls_round_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')

    _sample_positive = models.Constraint('CHECK(sample_size > 0)', 'Check at least one piece per operator.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.tls.round') or 'New'
        rounds = super().create(vals_list)
        for rnd in rounds.filtered(lambda r: not r.round_no):
            rnd.round_no = rnd._next_round_no()
        return rounds

    def _next_round_no(self):
        self.ensure_one()
        last = self.search([
            ('line_id', '=', self.line_id.id), ('date', '=', self.date), ('id', '!=', self.id),
        ], order='round_no desc', limit=1)
        return (last.round_no or 0) + 1

    @api.depends('check_ids.color', 'check_ids.repeat_red', 'check_ids.checked_qty', 'check_ids.defect_qty')
    def _compute_totals(self):
        for rnd in self:
            checks = rnd.check_ids
            rnd.operator_count = len(checks)
            rnd.green_count = len(checks.filtered(lambda c: c.color == 'green'))
            rnd.yellow_count = len(checks.filtered(lambda c: c.color == 'yellow'))
            rnd.red_count = len(checks.filtered(lambda c: c.color == 'red'))
            rnd.repeat_red_count = len(checks.filtered('repeat_red'))
            rnd.checked_qty = sum(checks.mapped('checked_qty'))
            rnd.total_defects = sum(checks.mapped('defect_qty'))
            rnd.dhu = rnd.total_defects * 100.0 / rnd.checked_qty if rnd.checked_qty else 0.0
            if rnd.red_count:
                rnd.line_color = 'red'
            elif rnd.yellow_count:
                rnd.line_color = 'yellow'
            else:
                rnd.line_color = 'green'

    def _compute_alert_count(self):
        for rnd in self:
            rnd.alert_count = len(rnd.alert_ids)

    @api.onchange('production_id')
    def _onchange_production(self):
        if self.production_id:
            self.product_id = self.production_id.product_id

    @api.onchange('product_id')
    def _onchange_product(self):
        if self.product_id and not self.style_ref:
            self.style_ref = self.product_id.default_code

    def action_done(self):
        for rnd in self:
            if not rnd.check_ids:
                raise UserError(self.env._('Add the operators checked in %s first.', rnd.name))
        self.write({'state': 'done'})
        for rnd in self.filtered('repeat_red_count'):
            if not rnd.alert_ids:
                rnd._create_repeat_red_alert()
        return True

    def action_reset(self):
        self.write({'state': 'draft'})
        return True

    def _create_repeat_red_alert(self):
        """Operators red in two rounds in a row: one alert for the line supervisor."""
        self.ensure_one()
        reds = self.check_ids.filtered('repeat_red')
        items = ''.join(
            '<li>%s%s%s — %s</li>' % (
                check.employee_id.name,
                ' · %s' % check.operation if check.operation else '',
                ' · %s' % check.machine if check.machine else '',
                self.env._('%s defects in %s pcs', check.defect_qty, check.checked_qty),
            ) for check in reds)
        alert = self.env['qm.alert'].create({
            'title': self.env._('Red again (TLS): %(line)s, round %(round)s',
                                line=self.line_id.name, round=self.round_no),
            'description': '<p>%s</p><ul>%s</ul>' % (
                self.env._('Operators red in two rounds in a row:'), items),
            'tls_round_id': self.id,
            'line_id': self.line_id.id,
            'product_id': self.product_id.id,
            'production_id': self.production_id.id,
            'severity': 'major',
            'priority': '2',
            'user_id': (self.line_id.supervisor_id or self.env.user).id,
            'affected_qty': sum(reds.mapped('defect_qty')),
        })
        self.message_post(body=self.env._('Alert %s raised for operators red again.', alert.name))
        return alert

    def action_next_round(self):
        """Start the next round on the same line with the same operators and operations."""
        self.ensure_one()
        new = self.copy({
            'date': fields.Date.context_today(self),
            'round_no': False,
            'note': False,
            'check_ids': [(0, 0, {
                'sequence': check.sequence,
                'employee_id': check.employee_id.id,
                'operation': check.operation,
                'machine': check.machine,
                'checked_qty': self.sample_size,
            }) for check in self.check_ids],
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.tls.round',
            'res_id': new.id,
            'views': [[False, 'form']],
            'target': 'current',
        }

    def action_create_alert(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.alert',
            'views': [[False, 'form']],
            'target': 'current',
            'context': {
                'default_tls_round_id': self.id,
                'default_title': self.env._('Inline (TLS): %s', self.name),
                'default_line_id': self.line_id.id,
                'default_product_id': self.product_id.id,
                'default_production_id': self.production_id.id,
            },
        }

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('tls_round_id', '=', self.id)]
        action['context'] = {'default_tls_round_id': self.id}
        return action


class QmTlsCheck(models.Model):
    """One operator in one traffic light round: pieces checked, defects, colour."""
    _name = 'qm.tls.check'
    _description = 'Traffic Light Check (Operator)'
    _order = 'date desc, round_id desc, sequence, id'

    round_id = fields.Many2one('qm.tls.round', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    date = fields.Date(related='round_id.date', store=True)
    line_id = fields.Many2one(related='round_id.line_id', store=True)
    round_no = fields.Integer(related='round_id.round_no', store=True, string='Round')
    company_id = fields.Many2one(related='round_id.company_id', store=True)
    employee_id = fields.Many2one('hr.employee', string='Operator', required=True, index=True)
    operation = fields.Char(help='Operation the operator sews, e.g. "Collar attach".')
    machine = fields.Char(string='Machine No.')
    checked_qty = fields.Integer(string='Pcs Checked', default=7, required=True)
    defect_qty = fields.Integer(string='Defects')
    defect_ids = fields.Many2many('qm.defect', string='Defect Types')
    color = fields.Selection(TLS_COLORS, compute='_compute_color', store=True, index=True)
    color_index = fields.Integer(compute='_compute_color')
    previous_color = fields.Selection(TLS_COLORS, string='Previous Round', compute='_compute_previous', store=True)
    repeat_red = fields.Boolean(string='Red Again', compute='_compute_previous', store=True,
                                help='Red in this round and in the operator\'s previous round on this line.')
    action_taken = fields.Selection(TLS_ACTIONS, string='Action', default='none', required=True)
    note = fields.Char()

    @api.depends('defect_qty', 'round_id.yellow_at', 'round_id.red_at')
    def _compute_color(self):
        for check in self:
            rnd = check.round_id
            if check.defect_qty >= (rnd.red_at or 2):
                check.color = 'red'
            elif check.defect_qty >= (rnd.yellow_at or 1):
                check.color = 'yellow'
            else:
                check.color = 'green'
            check.color_index = TLS_COLOR_INDEX[check.color]

    @api.depends('employee_id', 'color', 'round_id.line_id', 'round_id.date', 'round_id.round_no')
    def _compute_previous(self):
        for check in self:
            previous = self.browse()
            if check.employee_id and check.round_id.line_id and check.round_id.date:
                rnd = check.round_id
                domain = [
                    ('employee_id', '=', check.employee_id.id),
                    ('line_id', '=', rnd.line_id.id),
                    '|', ('date', '<', rnd.date),
                    '&', ('date', '=', rnd.date), ('round_no', '<', rnd.round_no or 0),
                ]
                if check.id:
                    domain.append(('id', '!=', check.id))
                previous = self.search(domain, order='date desc, round_no desc, id desc', limit=1)
            check.previous_color = previous.color or False
            check.repeat_red = check.color == 'red' and previous.color == 'red'
