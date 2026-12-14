from odoo import api, fields, models
from odoo.exceptions import UserError

GARMENT_ACTIONS = [
    ('none', 'No garment affected'),
    ('detector', 'Garment passed the metal detector'),
    ('quarantine', 'Garment quarantined'),
    ('destroyed', 'Garment destroyed'),
]


class QmNeedleLog(models.Model):
    """Broken needle register (needle policy).

    A broken needle is changed only against all its parts: the operator brings every piece to
    the needle store, they are taped to the register and a new needle is issued. When a part is
    missing, the garment and the bundle are held and pass the metal detector (or are destroyed)
    before the case is closed — buyers (children's wear above all) audit this register.
    """
    _name = 'qm.needle.log'
    _description = 'Broken Needle Register'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    state = fields.Selection([('open', 'Open'), ('closed', 'Closed')], default='open', required=True,
                             tracking=True, copy=False)
    date = fields.Datetime(string='Broken At', default=fields.Datetime.now, required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    line_id = fields.Many2one('qm.line', string='Line', tracking=True)
    employee_id = fields.Many2one('hr.employee', string='Operator', required=True, tracking=True)
    machine = fields.Char(string='Machine No.', required=True)
    needle_type = fields.Char(string='Needle Type / Size', help='E.g. "DBx1 #11" or "UY128GAS #9".')
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True)
    style_ref = fields.Char(string='Style No.')
    buyer_po = fields.Char(string='Buyer PO')
    bundle_no = fields.Char(string='Bundle / Garment No.')
    parts_found = fields.Selection([('all', 'All parts found'), ('missing', 'Part(s) missing')],
                                   string='Broken Parts', default='all', required=True, tracking=True)
    pieces_found = fields.Integer(string='Pieces Found', default=2,
                                  help='Pieces of the broken needle brought to the needle store.')
    garment_action = fields.Selection(GARMENT_ACTIONS, string='Garment', default='none', required=True,
                                      tracking=True)
    issued_by_id = fields.Many2one('res.users', string='New Needle Issued By', default=lambda self: self.env.user,
                                   domain="[('share', '=', False)]")
    verified_by_id = fields.Many2one('res.users', string='Verified By (QA)', domain="[('share', '=', False)]",
                                     tracking=True, copy=False)
    date_close = fields.Datetime(string='Closed On', readonly=True, copy=False)
    note = fields.Text()
    alert_ids = fields.One2many('qm.alert', 'needle_log_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.needle.log') or 'New'
        logs = super().create(vals_list)
        for log in logs.filtered(lambda l: l.parts_found == 'missing'):
            log._create_missing_alert()
        return logs

    def write(self, vals):
        before = {log.id: log.parts_found for log in self} if 'parts_found' in vals else {}
        res = super().write(vals)
        for log in self:
            if before.get(log.id) == 'all' and log.parts_found == 'missing' and not log.alert_ids:
                log._create_missing_alert()
        return res

    def _compute_alert_count(self):
        for log in self:
            log.alert_count = len(log.alert_ids)

    def _create_missing_alert(self):
        """A missing needle part is critical: hold the garment and the bundle at once."""
        self.ensure_one()
        return self.env['qm.alert'].create({
            'title': self.env._('Needle part missing: %(machine)s, %(operator)s',
                                machine=self.machine, operator=self.employee_id.name),
            'description': '<p>%s</p>' % self.env._(
                'Hold the garment and the bundle (%s) and pass them through the metal detector '
                'before they go on.', self.bundle_no or '—'),
            'needle_log_id': self.id,
            'line_id': self.line_id.id,
            'production_id': self.production_id.id,
            'severity': 'critical',
            'priority': '3',
        })

    def action_close(self):
        for log in self:
            if log.parts_found == 'missing' and log.garment_action == 'none':
                raise UserError(self.env._(
                    '%s: a needle part is missing. Say what was done with the garment '
                    '(metal detector, quarantine or destroyed) before closing.', log.name))
            if not log.verified_by_id:
                log.verified_by_id = self.env.user
        self.write({'state': 'closed', 'date_close': fields.Datetime.now()})
        return True

    def action_reopen(self):
        self.write({'state': 'open', 'date_close': False})
        return True

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('needle_log_id', '=', self.id)]
        action['context'] = {'default_needle_log_id': self.id}
        return action


class QmMetalCheck(models.Model):
    """Metal detection of finished garments, with the detector's calibration check.

    Before (and every hour of) use the detector is tested with the test cards — ferrous
    (Fe 1.0 / 1.2 mm), non-ferrous and stainless steel. The batch passes only when the
    calibration passed and no garment set the detector off; detected garments are held.
    """
    _name = 'qm.metal.check'
    _description = 'Metal Detection Check'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    state = fields.Selection([('draft', 'In Progress'), ('done', 'Done')], default='draft', required=True,
                             tracking=True, copy=False)
    date = fields.Datetime(default=fields.Datetime.now, required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    detector = fields.Char(string='Detector', required=True, help='Machine name or number.')
    line_id = fields.Many2one('qm.line', string='Line / Section')
    inspector_id = fields.Many2one('res.users', string='Checked By', default=lambda self: self.env.user,
                                   domain="[('share', '=', False)]")
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True)
    product_id = fields.Many2one('product.product', string='Style / Product', check_company=True)
    style_ref = fields.Char(string='Style No.')
    buyer_po = fields.Char(string='Buyer PO')
    color = fields.Char(string='Colour')
    test_card = fields.Char(string='Test Card', default='Fe 1.0 mm')
    test_fe = fields.Boolean(string='Ferrous Detected')
    test_non_fe = fields.Boolean(string='Non-ferrous Detected')
    test_sus = fields.Boolean(string='Stainless Detected')
    calibration_ok = fields.Boolean(string='Calibration OK', compute='_compute_result', store=True)
    checked_qty = fields.Integer(string='Pcs Passed Through')
    detected_qty = fields.Integer(string='Pcs Detected')
    detected_action = fields.Selection(
        [('none', '—'), ('found', 'Metal found and removed, re-checked OK'),
         ('quarantine', 'Quarantined'), ('destroyed', 'Destroyed')],
        string='Detected Pcs', default='none', required=True)
    result = fields.Selection([('pending', 'Pending'), ('pass', 'Passed'), ('fail', 'Failed')],
                              compute='_compute_result', store=True, tracking=True)
    note = fields.Text()
    alert_ids = fields.One2many('qm.alert', 'metal_check_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.metal.check') or 'New'
        return super().create(vals_list)

    @api.depends('test_fe', 'test_non_fe', 'test_sus', 'checked_qty', 'detected_qty')
    def _compute_result(self):
        for check in self:
            check.calibration_ok = check.test_fe and check.test_non_fe and check.test_sus
            if not check.checked_qty:
                check.result = 'pending'
            elif not check.calibration_ok or check.detected_qty:
                check.result = 'fail'
            else:
                check.result = 'pass'

    def _compute_alert_count(self):
        for check in self:
            check.alert_count = len(check.alert_ids)

    @api.onchange('production_id')
    def _onchange_production(self):
        if self.production_id:
            self.product_id = self.production_id.product_id

    def action_done(self):
        for check in self:
            if not check.calibration_ok:
                raise UserError(self.env._(
                    '%s: the detector did not find every test card. Stop and adjust it; garments '
                    'since the last good calibration must be checked again.', check.name))
            if check.detected_qty and check.detected_action == 'none':
                raise UserError(self.env._('%s: say what was done with the detected pieces.', check.name))
        self.write({'state': 'done'})
        return True

    def action_reset(self):
        self.write({'state': 'draft'})
        return True

    def action_create_alert(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.alert',
            'views': [[False, 'form']],
            'target': 'current',
            'context': {
                'default_metal_check_id': self.id,
                'default_title': self.env._('Metal detection: %s', self.name),
                'default_line_id': self.line_id.id,
                'default_product_id': self.product_id.id,
                'default_production_id': self.production_id.id,
                'default_affected_qty': self.detected_qty,
                'default_severity': 'critical',
                'default_priority': '3',
            },
        }

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('metal_check_id', '=', self.id)]
        action['context'] = {'default_metal_check_id': self.id}
        return action
