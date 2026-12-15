"""Compliance beside the order flow: metal detection log, third-party inspections, social /
technical compliance audits with their corrective action plan (CAP)."""
from odoo import api, fields, models
from odoo.fields import Domain
from odoo.exceptions import UserError

CAL_RESULTS = [('pass', 'Detected'), ('fail', 'Not detected')]
TP_TYPES = [
    ('pps', 'Pre-production (PPM)'),
    ('inline', 'Inline'),
    ('dupro', 'During production (DUPRO)'),
    ('final', 'Final random (FRI)'),
    ('psi', 'Pre-shipment (PSI)'),
    ('loading', 'Container loading (CLS)'),
    ('lab', 'Lab test'),
]
TP_RESULTS = [('pending', 'Pending'), ('pass', 'Pass'), ('hold', 'On hold / pending approval'), ('fail', 'Fail')]
AUDIT_TYPES = [
    ('social', 'Social (amfori BSCI)'),
    ('wrap', 'WRAP'),
    ('smeta', 'SEDEX / SMETA'),
    ('coc', 'Buyer code of conduct'),
    ('fire', 'Fire safety'),
    ('electrical', 'Electrical safety'),
    ('structural', 'Structural (RSC / Accord)'),
    ('environment', 'Environment (Higg FEM)'),
    ('chemical', 'Chemical (ZDHC / RSL)'),
    ('security', 'Security (C-TPAT / CTPAT)'),
    ('quality', 'Quality system (FCCA / ISO 9001)'),
    ('other', 'Other'),
]
AUDIT_KINDS = [('initial', 'Initial'), ('annual', 'Annual / renewal'), ('followup', 'Follow-up'),
               ('semi', 'Semi-announced'), ('unannounced', 'Unannounced'), ('internal', 'Internal')]
AUDIT_RESULTS = [('pending', 'Pending'), ('pass', 'Pass'), ('conditional', 'Conditional pass'), ('fail', 'Fail')]
FINDING_SEVERITIES = [('zero', 'Zero tolerance'), ('critical', 'Critical'), ('major', 'Major'),
                      ('minor', 'Minor'), ('observation', 'Observation')]
FINDING_AREAS = [
    ('management', 'Management system'), ('hours', 'Working hours'), ('wages', 'Wages & benefits'),
    ('child', 'Child / young workers'), ('forced', 'Forced labour'), ('discrimination', 'Discrimination'),
    ('association', 'Freedom of association'), ('health', 'Health & safety'), ('fire', 'Fire safety'),
    ('electrical', 'Electrical'), ('building', 'Building / structure'), ('environment', 'Environment'),
    ('chemical', 'Chemicals'), ('security', 'Security'), ('quality', 'Quality'), ('other', 'Other'),
]


class QmComplianceMixin(models.AbstractModel):
    """Common parts: reference from a sequence, company, the order's quality plan, an alert."""
    _name = 'qm.compliance.mixin'
    _description = 'Quality Compliance Record'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _check_company_auto = True
    _qm_sequence = ''

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    user_id = fields.Many2one('res.users', string='Responsible', default=lambda self: self.env.user,
                              domain="[('share', '=', False)]", tracking=True)
    alert_id = fields.Many2one('qm.alert', string='Alert', readonly=True, copy=False)
    note = fields.Html('Notes')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(self._qm_sequence) or 'New'
        return super().create(vals_list)

    def _qm_raise_alert(self, title, severity='major', **extra):
        """One open alert per record (CAPA follows in the alert)."""
        self.ensure_one()
        if self.alert_id and not self.alert_id.done:
            return self.alert_id
        vals = {'title': title, 'severity': severity, 'company_id': self.company_id.id,
                'user_id': self.user_id.id or self.env.user.id, 'priority': '3' if severity == 'critical' else '2'}
        vals.update(extra)
        alert = self.env['qm.alert'].create(vals)
        self.alert_id = alert
        self.message_post(body=self.env._("Quality alert %s opened.", alert._get_html_link()))
        return alert

    def action_view_alert(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'qm.alert', 'res_id': self.alert_id.id,
                'view_mode': 'form'}


# ---------------------------------------------------------------------------- metal detection

class QmMetalCheck(models.Model):
    """One metal detector check: calibration with the test cards, then the garments passed.

    Calibration (every hour / at start of shift): Fe, non-Fe and stainless test pieces must each be
    detected. A failed calibration makes every garment since the last good check suspect: they go
    through again. Garments that beep are held until the metal is found and removed."""
    _name = 'qm.metal.check'
    _inherit = ['qm.compliance.mixin']
    _description = 'Metal Detection Check'
    _order = 'date desc, id desc'
    _qm_sequence = 'qm.metal.check'

    date = fields.Datetime(required=True, default=fields.Datetime.now, index=True, tracking=True)
    state = fields.Selection([('draft', 'Draft'), ('done', 'Done')], default='draft', required=True,
                             copy=False, tracking=True, index=True)
    plan_id = fields.Many2one('qm.plan', string='Quality Plan', check_company=True, index='btree_not_null')
    partner_id = fields.Many2one('res.partner', string='Buyer', compute='_compute_from_plan', store=True,
                                 readonly=False, precompute=True)
    style_ref = fields.Char('Style No.', compute='_compute_from_plan', store=True, readonly=False, precompute=True)
    line_id = fields.Many2one('qm.line', string='Line / Section')
    detector = fields.Char('Detector', help="Machine name / number of the needle (metal) detector.")
    sensitivity = fields.Char('Sensitivity Setting')
    cal_fe_size = fields.Char('Fe Test Piece', default='1.0 mm')
    cal_fe = fields.Selection(CAL_RESULTS, string='Ferrous (Fe)')
    cal_nfe_size = fields.Char('Non-Fe Test Piece', default='1.5 mm')
    cal_nfe = fields.Selection(CAL_RESULTS, string='Non-ferrous')
    cal_sus_size = fields.Char('Stainless Test Piece', default='2.0 mm')
    cal_sus = fields.Selection(CAL_RESULTS, string='Stainless (SUS)')
    calibration_ok = fields.Boolean('Calibration OK', compute='_compute_result', store=True)
    checked_qty = fields.Integer('Garments Passed')
    cartons = fields.Integer('Cartons')
    detected_qty = fields.Integer('Garments Detected', help="Garments that made the detector beep.")
    found_qty = fields.Integer('Metal Found & Removed', help="Of the detected garments: metal found and removed.")
    metal_found = fields.Char('What Was Found', help="e.g. needle tip, staple, pin.")
    result = fields.Selection([('pass', 'Pass'), ('hold', 'Garments held'), ('fail', 'Calibration failed')],
                              compute='_compute_result', store=True, tracking=True)

    @api.depends('plan_id')
    def _compute_from_plan(self):
        for check in self:
            check.partner_id = check.plan_id.partner_id or check.partner_id
            check.style_ref = check.plan_id.style_ref or check.style_ref

    @api.depends('cal_fe', 'cal_nfe', 'cal_sus', 'detected_qty', 'found_qty')
    def _compute_result(self):
        for check in self:
            cal = (check.cal_fe, check.cal_nfe, check.cal_sus)
            check.calibration_ok = all(c == 'pass' for c in cal)
            if any(c == 'fail' for c in cal):
                check.result = 'fail'
            elif check.detected_qty > check.found_qty:
                check.result = 'hold'
            elif check.calibration_ok:
                check.result = 'pass'
            else:
                check.result = False

    def action_done(self):
        for check in self.filtered(lambda c: c.state == 'draft'):
            if not all((check.cal_fe, check.cal_nfe, check.cal_sus)):
                raise UserError(self.env._("%s: pass the three test pieces (Fe, non-Fe, stainless) first.",
                                           check.name))
            if check.found_qty > check.detected_qty:
                raise UserError(self.env._("%s: metal found on more garments than were detected.", check.name))
            check.state = 'done'
            if check.result == 'fail':
                check._qm_raise_alert(
                    self.env._("Metal detector %s failed calibration: re-check garments since the last good check",
                               check.detector or ''),
                    severity='critical', plan_id=check.plan_id.id, partner_id=check.partner_id.id,
                    line_id=check.line_id.id, affected_qty=check.checked_qty)
            elif check.result == 'hold':
                check._qm_raise_alert(
                    self.env._("%s garments held: metal detected, not found yet", check.detected_qty - check.found_qty),
                    severity='critical', plan_id=check.plan_id.id, partner_id=check.partner_id.id,
                    line_id=check.line_id.id, affected_qty=check.detected_qty - check.found_qty)
        return True

    def action_draft(self):
        self.write({'state': 'draft'})
        return True


# ---------------------------------------------------------------------------- third-party inspection

class QmThirdParty(models.Model):
    """An inspection by the buyer's QA or an agency (SGS, Intertek, BV, QIMA…): booked, done, result."""
    _name = 'qm.third.party'
    _inherit = ['qm.compliance.mixin']
    _description = 'Third-party Inspection'
    _order = 'inspection_date desc, id desc'
    _qm_sequence = 'qm.third.party'

    state = fields.Selection([('draft', 'To book'), ('booked', 'Booked'), ('done', 'Done'), ('cancel', 'Cancelled')],
                             default='draft', required=True, copy=False, tracking=True, index=True)
    inspection_type = fields.Selection(TP_TYPES, string='Type', required=True, default='final', tracking=True)
    plan_id = fields.Many2one('qm.plan', string='Quality Plan', check_company=True, index='btree_not_null')
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', check_company=True,
                                    compute='_compute_from_plan', store=True, readonly=False, precompute=True)
    partner_id = fields.Many2one('res.partner', string='Buyer', compute='_compute_from_plan', store=True,
                                 readonly=False, precompute=True)
    style_ref = fields.Char('Style No.', compute='_compute_from_plan', store=True, readonly=False, precompute=True)
    buyer_po = fields.Char('Buyer PO', compute='_compute_from_plan', store=True, readonly=False, precompute=True)
    agency_id = fields.Many2one('res.partner', string='Agency', tracking=True,
                                help="Inspection company or the buyer's QA office.")
    inspector = fields.Char('Inspector')
    booking_date = fields.Date('Booked On', tracking=True)
    inspection_date = fields.Date('Inspection Date', tracking=True, index=True)
    booking_ref = fields.Char('Booking Ref.')
    offered_qty = fields.Integer('Offered Qty (pcs)')
    cartons = fields.Integer('Cartons Offered')
    aql = fields.Char('AQL', default='2.5 / 4.0')
    sample_size = fields.Integer('Sample Size')
    critical_found = fields.Integer('Critical')
    major_found = fields.Integer('Major')
    minor_found = fields.Integer('Minor')
    result = fields.Selection(TP_RESULTS, default='pending', required=True, tracking=True)
    report_no = fields.Char('Report No.')
    report_file = fields.Binary('Report', attachment=True)
    report_filename = fields.Char()
    currency_id = fields.Many2one(related='company_id.currency_id')
    fee = fields.Monetary('Fee')
    fee_by = fields.Selection([('factory', 'Factory'), ('buyer', 'Buyer')], string='Fee Paid By', default='buyer')
    reinspection_of_id = fields.Many2one('qm.third.party', string='Re-inspection Of', copy=False, readonly=True)
    reinspection_ids = fields.One2many('qm.third.party', 'reinspection_of_id', string='Re-inspections')

    @api.depends('plan_id')
    def _compute_from_plan(self):
        for record in self:
            plan = record.plan_id
            record.sale_order_id = plan.sale_order_id or record.sale_order_id
            record.partner_id = plan.partner_id or record.partner_id
            record.style_ref = plan.style_ref or record.style_ref
            record.buyer_po = plan.buyer_po or record.buyer_po

    def action_book(self):
        for record in self.filtered(lambda r: r.state == 'draft'):
            if not record.inspection_date:
                raise UserError(self.env._("%s: give the inspection date first.", record.name))
            record.write({'state': 'booked', 'booking_date': record.booking_date or fields.Date.context_today(self)})
        return True

    def action_done(self):
        for record in self.filtered(lambda r: r.state in ('draft', 'booked')):
            if record.result == 'pending':
                raise UserError(self.env._("%s: enter the result (pass, on hold or fail).", record.name))
            record.state = 'done'
            if record.result == 'fail':
                type_label = dict(TP_TYPES)[record.inspection_type]
                record._qm_raise_alert(
                    self.env._("%(type)s failed (%(agency)s): rework and re-offer",
                               type=type_label, agency=record.agency_id.name or self.env._("third party")),
                    severity='critical' if record.inspection_type in ('final', 'psi') else 'major',
                    plan_id=record.plan_id.id, partner_id=record.partner_id.id,
                    affected_qty=record.offered_qty)
        return True

    def action_reinspect(self):
        """Failed: book the same inspection again after the rework."""
        self.ensure_one()
        new = self.copy({'reinspection_of_id': self.id, 'result': 'pending', 'state': 'draft',
                         'inspection_date': False, 'booking_date': False, 'report_no': False,
                         'report_file': False, 'critical_found': 0, 'major_found': 0, 'minor_found': 0})
        return {'type': 'ir.actions.act_window', 'res_model': 'qm.third.party', 'res_id': new.id, 'view_mode': 'form'}

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.write({'state': 'draft'})
        return True


# ---------------------------------------------------------------------------- compliance audit

class QmAudit(models.Model):
    """A compliance audit of the factory (social, WRAP, SMETA, fire / electrical / structural,
    environment, chemical, security, buyer COC…): result, certificate validity, findings and the
    corrective action plan (CAP) followed to closure."""
    _name = 'qm.audit'
    _inherit = ['qm.compliance.mixin']
    _description = 'Compliance Audit'
    _order = 'date_start desc, id desc'
    _qm_sequence = 'qm.audit'

    title = fields.Char('Audit', required=True, tracking=True, help="e.g. amfori BSCI 2026 full audit.")
    state = fields.Selection([('draft', 'Planned'), ('done', 'Audited'), ('cap', 'CAP open'), ('closed', 'Closed'),
                              ('cancel', 'Cancelled')],
                             default='draft', required=True, copy=False, tracking=True, index=True)
    audit_type = fields.Selection(AUDIT_TYPES, string='Type', required=True, default='social', tracking=True)
    audit_kind = fields.Selection(AUDIT_KINDS, string='Kind', default='annual')
    partner_id = fields.Many2one('res.partner', string='Buyer', help="Buyer who asked for the audit, if any.")
    auditor_id = fields.Many2one('res.partner', string='Audit Firm')
    auditor_name = fields.Char('Auditor')
    date_start = fields.Date('Audit Date', required=True, default=fields.Date.context_today, tracking=True)
    date_end = fields.Date('Last Day')
    score = fields.Float('Score', tracking=True)
    grade = fields.Char('Rating / Grade', tracking=True, help="e.g. A-E for BSCI, Gold / Silver for WRAP.")
    result = fields.Selection(AUDIT_RESULTS, default='pending', required=True, tracking=True)
    valid_until = fields.Date('Valid Until', tracking=True, index=True)
    expiry_status = fields.Selection([('valid', 'Valid'), ('soon', 'Expires within 60 days'), ('expired', 'Expired')],
                                     compute='_compute_expiry_status', search='_search_expiry_status')
    report_file = fields.Binary('Report / Certificate', attachment=True)
    report_filename = fields.Char()
    finding_ids = fields.One2many('qm.audit.finding', 'audit_id', string='Findings & CAP', copy=False)
    finding_count = fields.Integer(compute='_compute_findings', store=True)
    open_count = fields.Integer('Open Findings', compute='_compute_findings', store=True)
    overdue_count = fields.Integer('Overdue Findings', compute='_compute_overdue')
    followup_of_id = fields.Many2one('qm.audit', string='Follow-up Of', readonly=True, copy=False)

    @api.depends('finding_ids.state')
    def _compute_findings(self):
        for audit in self:
            audit.finding_count = len(audit.finding_ids)
            audit.open_count = len(audit.finding_ids.filtered(lambda f: f.state != 'verified'))

    def _compute_overdue(self):
        today = fields.Date.context_today(self)
        for audit in self:
            audit.overdue_count = len(audit.finding_ids.filtered(
                lambda f: f.state != 'verified' and f.deadline and f.deadline < today))

    def _compute_expiry_status(self):
        today = fields.Date.context_today(self)
        for audit in self:
            if not audit.valid_until:
                audit.expiry_status = False
            elif audit.valid_until < today:
                audit.expiry_status = 'expired'
            elif (audit.valid_until - today).days <= 60:
                audit.expiry_status = 'soon'
            else:
                audit.expiry_status = 'valid'

    def _search_expiry_status(self, operator, value):
        if operator not in ('=', 'in'):
            return NotImplemented
        values = [value] if operator == '=' else list(value)
        today = fields.Date.context_today(self)
        soon = fields.Date.add(today, days=60)
        parts = []
        if 'expired' in values:
            parts.append([('valid_until', '<', today)])
        if 'soon' in values:
            parts.append([('valid_until', '>=', today), ('valid_until', '<=', soon)])
        if 'valid' in values:
            parts.append([('valid_until', '>', soon)])
        return Domain.OR(parts) if parts else Domain.FALSE

    def action_done(self):
        """Audit over: result entered; findings open a CAP to follow."""
        for audit in self.filtered(lambda a: a.state == 'draft'):
            if audit.result == 'pending':
                raise UserError(self.env._("%s: enter the audit result first.", audit.name))
            audit.state = 'cap' if audit.open_count else 'done'
            if audit.result == 'fail' or audit.finding_ids.filtered(lambda f: f.severity == 'zero'):
                audit._qm_raise_alert(
                    self.env._("Compliance audit failed: %s", audit.title), severity='critical',
                    partner_id=audit.partner_id.id)
            for finding in audit.finding_ids.filtered(lambda f: f.user_id and f.deadline and f.state == 'open'):
                audit.activity_schedule('mail.mail_activity_data_todo', date_deadline=finding.deadline,
                                          user_id=finding.user_id.id,
                                          summary=self.env._("CAP: %s", finding.name[:80]))
        return True

    def _qm_check_closed(self):
        for audit in self.filtered(lambda a: a.state == 'cap' and not a.open_count):
            audit.state = 'closed'
            audit.message_post(body=self.env._("All findings verified: corrective action plan closed."))

    def action_close(self):
        for audit in self:
            if audit.open_count:
                raise UserError(self.env._("%s: %s finding(s) are not verified yet.", audit.name, audit.open_count))
            audit.state = 'closed'
        return True

    def action_followup(self):
        """Book the follow-up audit on the open findings."""
        self.ensure_one()
        new = self.copy({'followup_of_id': self.id, 'audit_kind': 'followup', 'result': 'pending',
                         'title': self.env._("%s — follow-up", self.title), 'score': 0, 'grade': False,
                         'report_file': False, 'date_start': fields.Date.context_today(self)})
        return {'type': 'ir.actions.act_window', 'res_model': 'qm.audit', 'res_id': new.id, 'view_mode': 'form'}

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.write({'state': 'draft'})
        return True


class QmAuditFinding(models.Model):
    """One non-compliance of an audit and its corrective action (CAP line)."""
    _name = 'qm.audit.finding'
    _description = 'Audit Finding / CAP'
    _order = 'audit_id, sequence, id'

    audit_id = fields.Many2one('qm.audit', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='audit_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    clause = fields.Char('Clause / Ref.')
    area = fields.Selection(FINDING_AREAS, default='health', required=True)
    name = fields.Text('Finding', required=True)
    severity = fields.Selection(FINDING_SEVERITIES, default='major', required=True)
    action = fields.Text('Corrective Action')
    user_id = fields.Many2one('res.users', string='Responsible', domain="[('share', '=', False)]")
    deadline = fields.Date('Deadline')
    state = fields.Selection([('open', 'Open'), ('done', 'Done'), ('verified', 'Verified')], default='open',
                             required=True)
    evidence = fields.Binary('Evidence', attachment=True)
    evidence_filename = fields.Char()
    done_date = fields.Date('Done On', readonly=True)

    def action_mark_done(self):
        for finding in self.filtered(lambda f: f.state == 'open'):
            if not finding.action:
                raise UserError(self.env._("Write the corrective action taken first."))
            finding.write({'state': 'done', 'done_date': fields.Date.context_today(self)})
        return True

    def action_verify(self):
        self.filtered(lambda f: f.state == 'done').write({'state': 'verified'})
        self.audit_id._qm_check_closed()
        return True

    def action_reopen(self):
        self.write({'state': 'open', 'done_date': False})
        self.audit_id.filtered(lambda a: a.state == 'closed').write({'state': 'cap'})
        return True


class QmPlan(models.Model):
    _inherit = 'qm.plan'

    metal_check_ids = fields.One2many('qm.metal.check', 'plan_id', string='Metal Detection')
    third_party_ids = fields.One2many('qm.third.party', 'plan_id', string='Third-party Inspections')
    metal_check_count = fields.Integer(compute='_compute_compliance_counts')
    third_party_count = fields.Integer(compute='_compute_compliance_counts')

    def _compute_compliance_counts(self):
        for plan in self:
            plan.metal_check_count = len(plan.metal_check_ids)
            plan.third_party_count = len(plan.third_party_ids.filtered(lambda r: r.state != 'cancel'))

    def _qm_open(self, model, name):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': name, 'res_model': model, 'view_mode': 'list,form',
                'domain': [('plan_id', '=', self.id)], 'context': {'default_plan_id': self.id}}

    def action_view_metal_checks(self):
        return self._qm_open('qm.metal.check', self.env._("Metal Detection"))

    def action_view_third_party(self):
        return self._qm_open('qm.third.party', self.env._("Third-party Inspections"))


class QmAlert(models.Model):
    _inherit = 'qm.alert'

    metal_check_id = fields.Many2one('qm.metal.check', compute='_compute_compliance_source', string='Metal Check')
    third_party_id = fields.Many2one('qm.third.party', compute='_compute_compliance_source',
                                     string='Third-party Inspection')
    audit_id = fields.Many2one('qm.audit', compute='_compute_compliance_source', string='Audit')

    def _compute_compliance_source(self):
        for alert in self:
            alert.metal_check_id = self.env['qm.metal.check'].search([('alert_id', '=', alert.id)], limit=1)
            alert.third_party_id = self.env['qm.third.party'].search([('alert_id', '=', alert.id)], limit=1)
            alert.audit_id = self.env['qm.audit'].search([('alert_id', '=', alert.id)], limit=1)
