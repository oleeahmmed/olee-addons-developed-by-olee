from odoo import api, fields, models
from odoo.exceptions import UserError

HOURS = [(str(n), 'Hour %s' % n) for n in range(1, 13)] + [('ot%s' % n, 'OT %s' % n) for n in range(1, 5)]


class QmEndlineSheet(models.Model):
    """Hourly end-line QC sheet: one sewing line, one day (and style).

    Every hour the end-line checker records the pieces checked, the pieces with a defect (sent
    back to the line for rework), the defects found, the reworked pieces that passed, and the
    rejects. From these: DHU, defective %, first pass yield (FPY = pieces good the first time)
    and the line's result against its target DHU — the numbers buyers ask for on the floor.
    """
    _name = 'qm.endline.sheet'
    _description = 'Hourly End-line QC Sheet'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, line_id, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    state = fields.Selection([('draft', 'In Progress'), ('done', 'Done')], default='draft', required=True,
                             tracking=True, copy=False)
    date = fields.Date(default=fields.Date.context_today, required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    line_id = fields.Many2one('qm.line', string='Line', required=True, tracking=True)
    inspector_id = fields.Many2one('res.users', string='End-line Checker', default=lambda self: self.env.user,
                                   domain="[('share', '=', False)]")
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True)
    product_id = fields.Many2one('product.product', string='Style / Product', check_company=True)
    style_ref = fields.Char(string='Style No.')
    buyer_po = fields.Char(string='Buyer PO')
    color = fields.Char(string='Colour')
    working_hours = fields.Integer(string='Working Hours', default=10,
                                   help='Rows prepared for the day (Hour 1 … Hour n).')
    target_dhu = fields.Float(string='Target DHU', compute='_compute_target_dhu', store=True, readonly=False,
                              digits=(16, 2))
    hour_ids = fields.One2many('qm.endline.hour', 'sheet_id', string='Hours', copy=False)
    defect_ids = fields.One2many('qm.endline.defect', 'sheet_id', string='Defects by Type', copy=False)
    checked_qty = fields.Integer(compute='_compute_totals', store=True, string='Pcs Checked')
    ok_qty = fields.Integer(compute='_compute_totals', store=True, string='OK First Time')
    defective_qty = fields.Integer(compute='_compute_totals', store=True, string='Defective Pcs')
    defect_count = fields.Integer(compute='_compute_totals', store=True, string='Defects')
    rework_ok_qty = fields.Integer(compute='_compute_totals', store=True, string='Reworked OK')
    reject_qty = fields.Integer(compute='_compute_totals', store=True, string='Rejects')
    pending_rework_qty = fields.Integer(compute='_compute_totals', store=True, string='In Rework')
    dhu = fields.Float(string='DHU', compute='_compute_totals', store=True, digits=(16, 2))
    defect_rate = fields.Float(string='Defective %', compute='_compute_totals', store=True, digits=(16, 2))
    fpy = fields.Float(string='FPY %', compute='_compute_totals', store=True, digits=(16, 2),
                       help='First pass yield: pieces good the first time × 100 ÷ pieces checked.')
    reject_rate = fields.Float(string='Reject %', compute='_compute_totals', store=True, digits=(16, 2))
    logged_defects = fields.Integer(compute='_compute_totals', store=True, string='Defects by Type',
                                    help='Total of the "Defects by type" tab (for the Pareto).')
    result = fields.Selection([('pending', 'Pending'), ('pass', 'Within Target'), ('fail', 'Over Target')],
                              compute='_compute_totals', store=True, tracking=True)
    note = fields.Html(string='Remarks')
    alert_ids = fields.One2many('qm.alert', 'endline_sheet_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.endline.sheet') or 'New'
        sheets = super().create(vals_list)
        for sheet in sheets.filtered(lambda s: not s.hour_ids):
            sheet._prepare_hours()
        return sheets

    def _prepare_hours(self):
        self.ensure_one()
        hours = min(max(self.working_hours or 0, 0), 12)
        self.write({'hour_ids': [(0, 0, {'hour': str(n), 'sequence': n}) for n in range(1, hours + 1)]})

    @api.depends('line_id')
    def _compute_target_dhu(self):
        for sheet in self:
            sheet.target_dhu = sheet.line_id.target_dhu if sheet.line_id else 5.0

    @api.depends('hour_ids.checked_qty', 'hour_ids.defective_qty', 'hour_ids.defect_count',
                 'hour_ids.rework_ok_qty', 'hour_ids.reject_qty', 'defect_ids.qty', 'target_dhu')
    def _compute_totals(self):
        for sheet in self:
            hours = sheet.hour_ids
            checked = sum(hours.mapped('checked_qty'))
            defective = sum(hours.mapped('defective_qty'))
            sheet.checked_qty = checked
            sheet.defective_qty = defective
            sheet.ok_qty = checked - defective
            sheet.defect_count = sum(hours.mapped('defect_count'))
            sheet.rework_ok_qty = sum(hours.mapped('rework_ok_qty'))
            sheet.reject_qty = sum(hours.mapped('reject_qty'))
            sheet.pending_rework_qty = max(defective - sheet.rework_ok_qty - sheet.reject_qty, 0)
            sheet.dhu = sheet.defect_count * 100.0 / checked if checked else 0.0
            sheet.defect_rate = defective * 100.0 / checked if checked else 0.0
            sheet.fpy = (checked - defective) * 100.0 / checked if checked else 0.0
            sheet.reject_rate = sheet.reject_qty * 100.0 / checked if checked else 0.0
            sheet.logged_defects = sum(sheet.defect_ids.mapped('qty'))
            if not checked:
                sheet.result = 'pending'
            elif sheet.target_dhu and sheet.dhu > sheet.target_dhu:
                sheet.result = 'fail'
            else:
                sheet.result = 'pass'

    def _compute_alert_count(self):
        for sheet in self:
            sheet.alert_count = len(sheet.alert_ids)

    @api.onchange('production_id')
    def _onchange_production(self):
        if self.production_id:
            self.product_id = self.production_id.product_id

    @api.onchange('product_id')
    def _onchange_product(self):
        if self.product_id and not self.style_ref:
            self.style_ref = self.product_id.default_code

    def action_add_hour(self):
        """One more row (overtime) after the last one."""
        self.ensure_one()
        used = set(self.hour_ids.mapped('hour'))
        free = [key for key, _label in HOURS if key not in used]
        if not free:
            raise UserError(self.env._('Every hour of the day is already on the sheet.'))
        self.write({'hour_ids': [(0, 0, {'hour': free[0], 'sequence': len(self.hour_ids) + 1})]})
        return True

    def action_done(self):
        for sheet in self:
            if not sheet.checked_qty:
                raise UserError(self.env._('Enter the pieces checked in %s first.', sheet.name))
        self.write({'state': 'done'})
        return True

    def action_reset(self):
        self.write({'state': 'draft'})
        return True

    def action_create_alert(self):
        self.ensure_one()
        top = self.defect_ids.sorted('qty', reverse=True)[:1]
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.alert',
            'views': [[False, 'form']],
            'target': 'current',
            'context': {
                'default_endline_sheet_id': self.id,
                'default_title': self.env._('End-line DHU %(dhu).2f over target: %(line)s',
                                            dhu=self.dhu, line=self.line_id.name),
                'default_line_id': self.line_id.id,
                'default_product_id': self.product_id.id,
                'default_production_id': self.production_id.id,
                'default_defect_id': top.defect_id.id,
                'default_affected_qty': self.defective_qty,
                'default_priority': '2',
            },
        }

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('endline_sheet_id', '=', self.id)]
        action['context'] = {'default_endline_sheet_id': self.id}
        return action


class QmEndlineHour(models.Model):
    """One hour of the end-line sheet."""
    _name = 'qm.endline.hour'
    _description = 'End-line QC Hour'
    _order = 'sheet_id, sequence, id'

    sheet_id = fields.Many2one('qm.endline.sheet', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    hour = fields.Selection(HOURS, required=True)
    checked_qty = fields.Integer(string='Checked')
    defective_qty = fields.Integer(string='Defective Pcs', help='Pieces with at least one defect, sent to rework.')
    defect_count = fields.Integer(string='Defects', help='Defects found (a piece can have several).')
    rework_ok_qty = fields.Integer(string='Reworked OK', help='Reworked pieces checked again and passed.')
    reject_qty = fields.Integer(string='Rejects', help='Pieces that cannot be repaired (spot, hole, shade…).')
    ok_qty = fields.Integer(string='OK First Time', compute='_compute_rates', store=True)
    dhu = fields.Float(string='DHU', compute='_compute_rates', store=True, digits=(16, 2))
    fpy = fields.Float(string='FPY %', compute='_compute_rates', store=True, digits=(16, 2))
    over_target = fields.Boolean(compute='_compute_rates', store=True)
    note = fields.Char()

    _defective_le_checked = models.Constraint(
        'CHECK(defective_qty <= checked_qty)', 'Defective pieces cannot be more than the pieces checked.')

    @api.depends('checked_qty', 'defective_qty', 'defect_count', 'sheet_id.target_dhu')
    def _compute_rates(self):
        for row in self:
            checked = row.checked_qty
            row.ok_qty = checked - row.defective_qty
            row.dhu = row.defect_count * 100.0 / checked if checked else 0.0
            row.fpy = row.ok_qty * 100.0 / checked if checked else 0.0
            target = row.sheet_id.target_dhu
            row.over_target = bool(checked and target and row.dhu > target)


class QmEndlineDefect(models.Model):
    """Defects of the sheet by type (and operator): what to fix first."""
    _name = 'qm.endline.defect'
    _description = 'End-line Defect'
    _order = 'sheet_id, qty desc, id'

    sheet_id = fields.Many2one('qm.endline.sheet', required=True, ondelete='cascade', index=True)
    date = fields.Date(related='sheet_id.date', store=True)
    line_id = fields.Many2one(related='sheet_id.line_id', store=True)
    hour = fields.Selection(HOURS)
    defect_id = fields.Many2one('qm.defect', string='Defect', required=True)
    area = fields.Selection(related='defect_id.area', store=True)
    qty = fields.Integer(default=1, required=True)
    employee_id = fields.Many2one('hr.employee', string='Operator')
    operation = fields.Char()
