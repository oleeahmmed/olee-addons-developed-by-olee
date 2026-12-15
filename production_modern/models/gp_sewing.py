"""Sewing: lines, line plan (loading), the daily line board with hourly output, bundle scan.

Hourly output comes two ways and both count: bundle cards scanned at the end of the line
(`gp.sewing.output`, kind "output") and numbers the supervisor writes per hour (`qty_manual` on
`gp.sewing.hour`, for lines without a scanner, a broken scanner or corrections). Each line says
which way it works (`qm.line.gp_output_mode`)."""
import math
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import UserError

from .constants import DEFAULT_START_HOUR, DEFAULT_WORK_HOURS, OUTPUT_MODES, PLAN_STATES, SCAN_KINDS


def _hour_label(start, index):
    begin = start + index - 1
    return '%02d:%02d–%02d:%02d' % (int(begin) % 24, round((begin % 1) * 60),
                                    int(begin + 1) % 24, round(((begin + 1) % 1) * 60))


class QmLine(models.Model):
    """A sewing line of Modern Quality (its inspections give the DHU) with its manpower."""
    _inherit = 'qm.line'

    gp_operators = fields.Integer('Operators', default=30)
    gp_helpers = fields.Integer('Helpers', default=6)
    gp_output_mode = fields.Selection(OUTPUT_MODES, string='Hourly Output', default='both', required=True)
    gp_work_hours = fields.Integer('Working Hours / Day', default=DEFAULT_WORK_HOURS)
    gp_start_hour = fields.Float('Day Starts At', default=DEFAULT_START_HOUR)
    gp_plan_ids = fields.One2many('gp.line.plan', 'line_id', string='Line Plan')
    gp_running_plan_id = fields.Many2one('gp.line.plan', compute='_compute_gp_running_plan', string='Running Style')
    gp_wip_qty = fields.Integer('WIP (pcs)', compute='_compute_gp_wip',
                                help="Pieces of bundles given to the line and not out yet.")

    def _compute_gp_running_plan(self):
        for line in self:
            plans = line.gp_plan_ids.filtered(lambda p: p.state == 'running').sorted('date_start')
            line.gp_running_plan_id = plans[:1]

    def _compute_gp_wip(self):
        data = dict(self.env['gp.bundle']._read_group(
            [('gp_line_id', 'in', self.ids), ('state', '=', 'sewing')], ['gp_line_id'], ['qty:sum']))
        for line in self:
            line.gp_wip_qty = data.get(line, 0)


class GpLinePlan(models.Model):
    """Line loading: which style runs on which line, how many pieces, from when to when."""
    _name = 'gp.line.plan'
    _description = 'Sewing Line Plan'
    _inherit = ['mail.thread']
    _order = 'date_start, line_id, id'
    _check_company_auto = True

    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    line_id = fields.Many2one('qm.line', string='Line', required=True, tracking=True, index=True,
                              domain="[('line_type', '=', 'sewing')]")
    techpack_id = fields.Many2one('tp.techpack', string='Style', required=True, tracking=True, index=True,
                                  check_company=True)
    style_no = fields.Char(related='techpack_id.style_no', store=True)
    buyer_id = fields.Many2one(related='techpack_id.partner_id', store=True, string='Buyer')
    sale_order_id = fields.Many2one('sale.order', string='Order', check_company=True,
                                    domain="[('techpack_ids', 'in', techpack_id)]")
    plan_qty = fields.Integer('Plan Qty (pcs)', required=True, tracking=True)
    smv = fields.Float('SMV', compute='_compute_from_style', store=True, readonly=False, digits=(16, 2))
    efficiency = fields.Float('Planned Efficiency %', compute='_compute_from_style', store=True, readonly=False,
                              digits=(16, 1))
    manpower = fields.Integer('Manpower', compute='_compute_from_line', store=True, readonly=False,
                              help="Operators + helpers on the line.")
    work_hours = fields.Integer('Hours / Day', compute='_compute_from_line', store=True, readonly=False)
    target_hour = fields.Integer('Target / Hour', compute='_compute_targets', store=True)
    target_day = fields.Integer('Target / Day', compute='_compute_targets', store=True)
    days = fields.Integer('Days Needed', compute='_compute_targets', store=True)
    date_start = fields.Date('Start', required=True, default=fields.Date.context_today, tracking=True)
    date_end = fields.Date('End (planned)', compute='_compute_date_end', store=True,
                           help="Working days of the company calendar from the start date.")
    state = fields.Selection(PLAN_STATES, default='draft', required=True, tracking=True, index=True, copy=False)
    board_ids = fields.One2many('gp.sewing.board', 'plan_id', string='Line Boards')
    sewn_qty = fields.Integer('Sewn', compute='_compute_sewn', store=True)
    balance_qty = fields.Integer('Balance', compute='_compute_sewn', store=True)
    progress = fields.Float('Progress %', compute='_compute_sewn', store=True, digits=(16, 1))

    @api.depends('line_id', 'style_no')
    def _compute_name(self):
        for plan in self:
            plan.name = ' · '.join(filter(None, [plan.line_id.name, plan.style_no]))

    @api.depends('techpack_id')
    def _compute_from_style(self):
        for plan in self:
            plan.smv = plan.techpack_id.total_smv or plan.smv
            plan.efficiency = plan.techpack_id.efficiency or plan.efficiency or 60.0

    @api.depends('line_id')
    def _compute_from_line(self):
        for plan in self:
            if plan.line_id:
                plan.manpower = (plan.line_id.gp_operators + plan.line_id.gp_helpers) or plan.manpower
                plan.work_hours = plan.line_id.gp_work_hours or plan.work_hours or DEFAULT_WORK_HOURS

    @api.depends('smv', 'efficiency', 'manpower', 'work_hours', 'plan_qty')
    def _compute_targets(self):
        for plan in self:
            hourly = plan.manpower * 60 * plan.efficiency / 100 / plan.smv if plan.smv else 0
            plan.target_hour = int(hourly)
            plan.target_day = int(hourly * plan.work_hours)
            plan.days = math.ceil(plan.plan_qty / plan.target_day) if plan.target_day else 0

    @api.depends('date_start', 'days', 'company_id')
    def _compute_date_end(self):
        for plan in self:
            if not plan.date_start or not plan.days:
                plan.date_end = plan.date_start
                continue
            calendar = plan.company_id.resource_calendar_id
            if calendar:
                start = datetime.combine(plan.date_start, time(12, 0))
                end = calendar.plan_days(plan.days, start, compute_leaves=True)
                plan.date_end = end.date() if end else plan.date_start + timedelta(days=plan.days - 1)
            else:
                plan.date_end = plan.date_start + timedelta(days=plan.days - 1)

    @api.depends('board_ids.output_qty', 'plan_qty')
    def _compute_sewn(self):
        for plan in self:
            plan.sewn_qty = sum(plan.board_ids.mapped('output_qty'))
            plan.balance_qty = max(plan.plan_qty - plan.sewn_qty, 0)
            plan.progress = plan.plan_qty and min(plan.sewn_qty * 100 / plan.plan_qty, 100.0)

    def action_start(self):
        for plan in self.filtered(lambda p: p.state == 'draft'):
            plan.state = 'running'
            plan.techpack_id._tna_done('sewing', fields.Date.context_today(self))
        return True

    def action_done(self):
        self.write({'state': 'done'})
        for plan in self:
            others = plan.techpack_id.gp_line_plan_ids.filtered(lambda p: p.state in ('draft', 'running'))
            if not others:
                plan.techpack_id._tna_done('sewing_end', fields.Date.context_today(self))
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.write({'state': 'draft'})
        return True

    def action_view_boards(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': 'gp.sewing.board',
                'views': [[False, 'list'], [False, 'form']], 'domain': [('plan_id', '=', self.id)],
                'context': {'default_plan_id': self.id, 'default_line_id': self.line_id.id,
                            'default_techpack_id': self.techpack_id.id}}


class GpSewingBoard(models.Model):
    """One line, one day, one style: target per hour against the output (scanned + written)."""
    _name = 'gp.sewing.board'
    _description = 'Sewing Line Board'
    _inherit = ['mail.thread']
    _order = 'date desc, line_id, id desc'
    _check_company_auto = True

    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    line_id = fields.Many2one('qm.line', string='Line', required=True, index=True,
                              domain="[('line_type', '=', 'sewing')]")
    output_mode = fields.Selection(related='line_id.gp_output_mode')
    plan_id = fields.Many2one('gp.line.plan', string='Line Plan', index='btree_not_null', check_company=True,
                              domain="[('line_id', '=', line_id), ('state', 'in', ('draft', 'running'))]")
    techpack_id = fields.Many2one('tp.techpack', string='Style', required=True, index=True, check_company=True,
                                  compute='_compute_from_plan', store=True, readonly=False, precompute=True)
    style_no = fields.Char(related='techpack_id.style_no', store=True)
    buyer_id = fields.Many2one(related='techpack_id.partner_id', store=True, string='Buyer')
    sale_order_id = fields.Many2one('sale.order', string='Order', check_company=True, index='btree_not_null',
                                    compute='_compute_from_plan', store=True, readonly=False, precompute=True)
    smv = fields.Float('SMV', digits=(16, 2), compute='_compute_from_plan', store=True, readonly=False,
                       precompute=True)
    efficiency_plan = fields.Float('Planned Efficiency %', digits=(16, 1), compute='_compute_from_plan',
                                   store=True, readonly=False, precompute=True)
    operators = fields.Integer(compute='_compute_from_line', store=True, readonly=False, precompute=True)
    helpers = fields.Integer(compute='_compute_from_line', store=True, readonly=False, precompute=True)
    start_hour = fields.Float('Starts At', compute='_compute_from_line', store=True, readonly=False,
                              precompute=True)
    work_hours = fields.Integer('Hours', compute='_compute_from_line', store=True, readonly=False, precompute=True)
    target_hour = fields.Integer('Target / Hour', compute='_compute_target_hour', store=True)
    hour_ids = fields.One2many('gp.sewing.hour', 'board_id', string='Hour Rows')
    output_ids = fields.One2many('gp.sewing.output', 'board_id', string='Scans')
    target_qty = fields.Integer('Target', compute='_compute_totals', store=True)
    scan_qty = fields.Integer('Scanned', compute='_compute_totals', store=True)
    manual_qty = fields.Integer('Written', compute='_compute_totals', store=True)
    output_qty = fields.Integer('Output', compute='_compute_totals', store=True)
    variance_qty = fields.Integer('vs Target', compute='_compute_totals', store=True)
    worked_hours = fields.Integer('Hours Worked', compute='_compute_totals', store=True)
    produced_min = fields.Float('Produced Minutes', compute='_compute_totals', store=True, digits=(16, 0))
    available_min = fields.Float('Available Minutes', compute='_compute_totals', store=True, digits=(16, 0))
    efficiency = fields.Float('Efficiency %', compute='_compute_totals', store=True, digits=(16, 1),
                              aggregator='avg')
    checked_qty = fields.Integer('QC Checked', compute='_compute_dhu')
    defect_qty = fields.Integer('Defects', compute='_compute_dhu')
    dhu = fields.Float('DHU', compute='_compute_dhu', digits=(16, 2),
                       help="Defects per hundred units of the line's end-line inspections that day (Modern Quality).")
    state = fields.Selection([('open', 'Open'), ('closed', 'Closed')], default='open', required=True, index=True)
    note = fields.Text()

    _line_day_style_uniq = models.Constraint('unique(line_id, date, techpack_id)',
                                             'A line has one board per style and day.')

    @api.depends('line_id', 'date', 'style_no')
    def _compute_name(self):
        for board in self:
            board.name = ' · '.join(filter(None, [board.line_id.name, board.date and str(board.date), board.style_no]))

    @api.depends('plan_id')
    def _compute_from_plan(self):
        for board in self:
            plan = board.plan_id
            board.techpack_id = plan.techpack_id or board.techpack_id
            board.sale_order_id = plan.sale_order_id or board.sale_order_id
            board.smv = plan.smv or board.smv or board.techpack_id.total_smv
            board.efficiency_plan = plan.efficiency or board.efficiency_plan or board.techpack_id.efficiency or 60.0

    @api.depends('line_id')
    def _compute_from_line(self):
        for board in self:
            line = board.line_id
            board.operators = board.operators or line.gp_operators
            board.helpers = board.helpers or line.gp_helpers
            board.start_hour = board.start_hour or line.gp_start_hour or DEFAULT_START_HOUR
            board.work_hours = board.work_hours or line.gp_work_hours or DEFAULT_WORK_HOURS

    @api.depends('operators', 'helpers', 'smv', 'efficiency_plan')
    def _compute_target_hour(self):
        for board in self:
            manpower = board.operators + board.helpers
            board.target_hour = int(manpower * 60 * board.efficiency_plan / 100 / board.smv) if board.smv else 0

    @api.depends('hour_ids.target', 'hour_ids.qty_scan', 'hour_ids.qty_manual', 'smv', 'operators', 'helpers')
    def _compute_totals(self):
        for board in self:
            hours = board.hour_ids
            scan = sum(hours.mapped('qty_scan'))
            manual = sum(hours.mapped('qty_manual'))
            worked = max(hours.filtered(lambda h: h.qty_scan or h.qty_manual).mapped('hour_no'), default=0)
            output = scan + manual
            target = sum(hours.filtered(lambda h: h.hour_no <= worked).mapped('target'))
            produced = output * board.smv
            available = (board.operators + board.helpers) * 60 * worked
            board.update({
                'target_qty': sum(hours.mapped('target')),
                'scan_qty': scan,
                'manual_qty': manual,
                'output_qty': output,
                'variance_qty': output - target,
                'worked_hours': worked,
                'produced_min': produced,
                'available_min': available,
                'efficiency': available and produced * 100 / available,
            })

    def _day_range_utc(self):
        """The board's day in UTC (inspection dates are datetimes)."""
        self.ensure_one()
        tz = pytz.timezone(self.env.user.tz or 'UTC')
        start = tz.localize(datetime.combine(self.date, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        return start, start + timedelta(days=1)

    def _compute_dhu(self):
        Inspection = self.env['qm.inspection']
        for board in self:
            if not board.line_id or not board.date:
                board.update({'checked_qty': 0, 'defect_qty': 0, 'dhu': 0.0})
                continue
            start, end = board._day_range_utc()
            inspections = Inspection.search([('line_id', '=', board.line_id.id), ('stage', '=', 'endline'),
                                             ('state', '!=', 'cancel'), ('date', '>=', start), ('date', '<', end)])
            checked = sum(inspections.mapped('total_checked'))
            defects = sum(inspections.mapped('total_defects'))
            board.update({'checked_qty': checked, 'defect_qty': defects,
                          'dhu': checked and defects * 100 / checked})

    # ------------------------------------------------------------------ hours
    def _ensure_hours(self, upto=0):
        """Hour rows 1..work hours (and overtime rows up to `upto`)."""
        for board in self:
            have = set(board.hour_ids.mapped('hour_no'))
            last = max(board.work_hours, upto)
            missing = [n for n in range(1, last + 1) if n not in have]
            if missing:
                self.env['gp.sewing.hour'].create([{'board_id': board.id, 'hour_no': n,
                                                    'overtime': n > board.work_hours} for n in missing])

    @api.model_create_multi
    def create(self, vals_list):
        boards = super().create(vals_list)
        boards._ensure_hours()
        return boards

    def write(self, vals):
        result = super().write(vals)
        if 'work_hours' in vals:
            self._ensure_hours()
        return result

    def _current_hour_no(self, when=None):
        """Hour row of a moment (user time): 1 = first hour of the day."""
        self.ensure_one()
        when = when or fields.Datetime.now()
        local = fields.Datetime.context_timestamp(self, when)
        value = local.hour + local.minute / 60.0
        return max(1, int(math.floor(value - self.start_hour)) + 1)

    def action_close(self):
        self.write({'state': 'closed'})
        return True

    def action_reopen(self):
        self.write({'state': 'open'})
        return True

    def action_view_scans(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': 'gp.sewing.output',
                'views': [[False, 'list']], 'domain': [('board_id', '=', self.id)]}

    @api.model
    def _gp_board_for(self, line, techpack, day=None):
        """Today's board of the line for this style, made when missing (from the line plan)."""
        day = day or fields.Date.context_today(self)
        board = self.search([('line_id', '=', line.id), ('techpack_id', '=', techpack.id), ('date', '=', day)],
                            limit=1)
        if board:
            return board
        plan = self.env['gp.line.plan'].search([('line_id', '=', line.id), ('techpack_id', '=', techpack.id),
                                                ('state', 'in', ('draft', 'running'))],
                                               order='state desc, date_start', limit=1)
        plan.action_start()
        vals = {'line_id': line.id, 'techpack_id': techpack.id, 'date': day,
                'company_id': (line.company_id or self.env.company).id}
        if plan:
            vals['plan_id'] = plan.id
        return self.create(vals)


class GpSewingHour(models.Model):
    _name = 'gp.sewing.hour'
    _description = 'Sewing Line Hour'
    _order = 'board_id, hour_no'

    board_id = fields.Many2one('gp.sewing.board', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='board_id.company_id', store=True)
    date = fields.Date(related='board_id.date', store=True)
    line_id = fields.Many2one(related='board_id.line_id', store=True, string='Line')
    techpack_id = fields.Many2one(related='board_id.techpack_id', store=True, string='Style')
    hour_no = fields.Integer('Hour', required=True)
    label = fields.Char('Time', compute='_compute_label')
    overtime = fields.Boolean('Overtime')
    target = fields.Integer(compute='_compute_target', store=True, readonly=False)
    output_ids = fields.One2many('gp.sewing.output', 'hour_id', string='Scans')
    qty_scan = fields.Integer('Scanned', compute='_compute_qty_scan', store=True)
    qty_manual = fields.Integer('Written', help="Pieces the supervisor writes for this hour (no scanner, or a "
                                                "correction of the scans: may be negative).")
    qty = fields.Integer('Output', compute='_compute_qty', store=True)
    variance = fields.Integer('vs Target', compute='_compute_qty', store=True)
    efficiency = fields.Float('Efficiency %', compute='_compute_qty', store=True, digits=(16, 1), aggregator='avg')
    note = fields.Char('Reason / Note', help="Why the hour was low: machine down, input late, style change…")

    _board_hour_uniq = models.Constraint('unique(board_id, hour_no)', 'One row per hour.')

    @api.depends('board_id.start_hour', 'hour_no')
    def _compute_label(self):
        for hour in self:
            hour.label = _hour_label(hour.board_id.start_hour, hour.hour_no)

    @api.depends('board_id.target_hour', 'overtime')
    def _compute_target(self):
        for hour in self:
            hour.target = hour.board_id.target_hour

    @api.depends('output_ids.qty', 'output_ids.kind')
    def _compute_qty_scan(self):
        for hour in self:
            hour.qty_scan = sum(hour.output_ids.filtered(lambda o: o.kind == 'output').mapped('qty'))

    @api.depends('qty_scan', 'qty_manual', 'target', 'board_id.smv', 'board_id.operators', 'board_id.helpers')
    def _compute_qty(self):
        for hour in self:
            qty = hour.qty_scan + hour.qty_manual
            manpower = hour.board_id.operators + hour.board_id.helpers
            hour.qty = qty
            hour.variance = qty - hour.target
            hour.efficiency = manpower and qty * hour.board_id.smv * 100 / (manpower * 60)

    @api.constrains('qty_manual', 'qty_scan')
    def _check_manual(self):
        for hour in self:
            if hour.qty_manual and hour.board_id.output_mode == 'scan':
                raise UserError(self.env._("%s works with bundle scans only: no written output.",
                                           hour.board_id.line_id.name))
            if hour.qty_scan + hour.qty_manual < 0:
                raise UserError(self.env._("Hour %s: the output cannot go below zero.", hour.hour_no))


class GpSewingOutput(models.Model):
    """One bundle card scanned at the line: in (input) or out (output)."""
    _name = 'gp.sewing.output'
    _description = 'Sewing Bundle Scan'
    _order = 'scan_date desc, id desc'

    board_id = fields.Many2one('gp.sewing.board', required=True, ondelete='cascade', index=True)
    hour_id = fields.Many2one('gp.sewing.hour', ondelete='set null', index='btree_not_null')
    company_id = fields.Many2one(related='board_id.company_id', store=True)
    line_id = fields.Many2one(related='board_id.line_id', store=True, string='Line')
    date = fields.Date(related='board_id.date', store=True)
    kind = fields.Selection(SCAN_KINDS, required=True, default='output')
    bundle_id = fields.Many2one('gp.bundle', required=True, ondelete='cascade', index=True)
    techpack_id = fields.Many2one(related='bundle_id.techpack_id', store=True, string='Style')
    sale_order_id = fields.Many2one(related='bundle_id.sale_order_id', store=True, string='Order')
    colorway_id = fields.Many2one(related='bundle_id.colorway_id', store=True, string='Colour')
    size_id = fields.Many2one(related='bundle_id.size_id', store=True, string='Size')
    qty = fields.Integer('Pieces', required=True)
    scan_date = fields.Datetime('Scanned At', required=True, default=fields.Datetime.now)
    user_id = fields.Many2one('res.users', string='Scanned By', default=lambda self: self.env.user)

    @api.model
    def gp_scan(self, line_id, code, kind='output'):
        """Scan station: a bundle card in or out of the line. Returns what the screen shows."""
        line = self.env['qm.line'].browse(line_id).exists()
        code = (code or '').strip()
        try:
            if not line:
                raise UserError(self.env._("Pick the line first."))
            if line.gp_output_mode == 'manual':
                raise UserError(self.env._("%s works with written hourly output, not scans.", line.name))
            bundle = self.env['gp.bundle'].search([('name', '=', code)], limit=1)
            if not bundle:
                raise UserError(self.env._("No bundle %s.", code))
            scan = self._gp_scan_bundle(line, bundle, kind)
        except UserError as error:
            return {'ok': False, 'message': str(error.args[0]) if error.args else str(error)}
        board = scan.board_id
        return {
            'ok': True,
            'message': self.env._("%(bundle)s · %(size)s · %(qty)s pcs %(what)s",
                                  bundle=bundle.name, size=bundle.size_id.name or '', qty=scan.qty,
                                  what=self.env._("in") if kind == 'input' else self.env._("out")),
            'bundle': {'name': bundle.name, 'style': bundle.style_no or '', 'colour': bundle.colorway_id.name or '',
                       'size': bundle.size_id.name or '', 'qty': scan.qty},
            'board': self.gp_board_summary(board.id),
        }

    def _gp_scan_bundle(self, line, bundle, kind):
        if bundle.state == 'cut':
            raise UserError(self.env._("Bundle %s is still in cutting: send the cutting to sewing first.",
                                       bundle.name))
        if bundle.state == 'reject':
            raise UserError(self.env._("Bundle %s is rejected.", bundle.name))
        if kind == 'input':
            if bundle.gp_line_id:
                raise UserError(self.env._("Bundle %(bundle)s is already in %(line)s.",
                                           bundle=bundle.name, line=bundle.gp_line_id.name))
            if bundle.state != 'sewing':
                raise UserError(self.env._("Bundle %s is already sewn.", bundle.name))
        else:
            if bundle.state != 'sewing':
                raise UserError(self.env._("Bundle %s was already scanned out.", bundle.name))
            if bundle.gp_line_id and bundle.gp_line_id != line:
                raise UserError(self.env._("Bundle %(bundle)s was given to %(line)s, not this line.",
                                           bundle=bundle.name, line=bundle.gp_line_id.name))
        board = self.env['gp.sewing.board']._gp_board_for(line, bundle.techpack_id)
        if board.state == 'closed':
            raise UserError(self.env._("Today's board of %s is closed.", line.name))
        if not board.sale_order_id and bundle.sale_order_id:
            board.sale_order_id = bundle.sale_order_id
        now = fields.Datetime.now()
        qty = bundle.qty - bundle.reject_qty
        if kind == 'input':
            bundle.write({'gp_line_id': line.id, 'gp_input_date': now})
            hour = self.env['gp.sewing.hour']
        else:
            number = board._current_hour_no(now)
            board._ensure_hours(number)
            hour = board.hour_ids.filtered(lambda h: h.hour_no == number)
            bundle.write({'gp_line_id': line.id, 'gp_input_date': bundle.gp_input_date or now,
                          'gp_output_date': now, 'state': 'sewn'})
        bundle.techpack_id._tna_done('sewing', fields.Date.context_today(self))
        return self.create({'board_id': board.id, 'hour_id': hour.id, 'kind': kind, 'bundle_id': bundle.id,
                            'qty': qty, 'scan_date': now})

    @api.model
    def gp_board_summary(self, board_id):
        board = self.env['gp.sewing.board'].browse(board_id)
        return {
            'id': board.id,
            'name': board.name,
            'style': board.style_no or '',
            'target_hour': board.target_hour,
            'output': board.output_qty,
            'target': board.target_qty,
            'efficiency': round(board.efficiency, 1),
            'wip': board.line_id.gp_wip_qty,
            'current_hour': board._current_hour_no(),
            'hours': [{'no': h.hour_no, 'label': h.label, 'target': h.target, 'scan': h.qty_scan,
                       'manual': h.qty_manual, 'qty': h.qty, 'overtime': h.overtime} for h in board.hour_ids],
            'last': [{'bundle': o.bundle_id.name, 'size': o.size_id.name or '', 'qty': o.qty,
                      'kind': o.kind, 'time': fields.Datetime.context_timestamp(self, o.scan_date).strftime('%H:%M')}
                     for o in board.output_ids[:8]],
        }

    @api.model
    def gp_line_summary(self, line_id):
        """Scan station opened on a line: its latest board today, if any."""
        board = self.env['gp.sewing.board'].search([('line_id', '=', line_id),
                                                    ('date', '=', fields.Date.context_today(self))],
                                                   order='write_date desc', limit=1)
        return self.gp_board_summary(board.id) if board else False

    def action_undo(self):
        """Wrong scan: the bundle goes back where it was."""
        for scan in self:
            bundle = scan.bundle_id
            if scan.kind == 'output':
                bundle.write({'state': 'sewing', 'gp_output_date': False})
            else:
                if bundle.state != 'sewing' or self.search_count([('bundle_id', '=', bundle.id),
                                                                  ('kind', '=', 'output')]):
                    raise UserError(self.env._("Bundle %s is already out of the line: undo its output first.",
                                               bundle.name))
                bundle.write({'gp_line_id': False, 'gp_input_date': False})
        self.unlink()
        return True


class GpBundle(models.Model):
    _inherit = 'gp.bundle'

    gp_line_id = fields.Many2one('qm.line', string='Sewing Line', index='btree_not_null', copy=False)
    gp_input_date = fields.Datetime('Line Input', copy=False)
    gp_output_date = fields.Datetime('Line Output', copy=False)
