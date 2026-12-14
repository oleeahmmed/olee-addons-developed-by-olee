from datetime import datetime, time
from urllib.parse import urlencode

from odoo import api, fields, models


class MaintenanceRequest(models.Model):
    _inherit = 'maintenance.request'

    mx_problem_id = fields.Many2one('mx.problem', string='Problem', index='btree_not_null')
    mx_stopped_at = fields.Datetime('Machine Stopped', copy=False,
                                    help="When the machine stopped (a breakdown is stamped when reported).")
    mx_running_at = fields.Datetime('Running Again', copy=False,
                                    help="Set when the request reaches a done stage.")
    mx_downtime = fields.Float('Downtime (min)', compute='_compute_mx_downtime', store=True,
                               help="Minutes from machine stopped to running again.")
    mx_location = fields.Char(related='equipment_id.mx_line', string='Line / Location', store=True)

    @api.depends('mx_stopped_at', 'mx_running_at')
    def _compute_mx_downtime(self):
        for request in self:
            if request.mx_stopped_at and request.mx_running_at:
                seconds = (request.mx_running_at - request.mx_stopped_at).total_seconds()
                request.mx_downtime = round(max(seconds, 0) / 60, 1)
            else:
                request.mx_downtime = 0

    @api.model_create_multi
    def create(self, vals_list):
        now = fields.Datetime.now()
        for vals in vals_list:
            if vals.get('maintenance_type', 'corrective') == 'corrective' and not vals.get('mx_stopped_at'):
                vals['mx_stopped_at'] = now
        requests = super().create(vals_list)
        requests._mx_sync_running()
        return requests

    def write(self, vals):
        res = super().write(vals)
        if 'stage_id' in vals:
            self._mx_sync_running()
        return res

    def _mx_sync_running(self):
        """Running again = the moment the request is done; reopened = running again cleared."""
        now = fields.Datetime.now()
        done = self.filtered(lambda r: r.stage_id.done and not r.mx_running_at)
        if done:
            super(MaintenanceRequest, done).write({'mx_running_at': now})
        reopened = self.filtered(lambda r: not r.stage_id.done and r.mx_running_at)
        if reopened:
            super(MaintenanceRequest, reopened).write({'mx_running_at': False})

    def _mx_notify_breakdown(self):
        """Machine stopped: the team, the machine's technician and the assigned mechanic get it in
        their Odoo inbox (and phone notification) at once."""
        for request in self:
            users = (request.maintenance_team_id.member_ids | request.user_id
                     | request.equipment_id.technician_user_id) - self.env.user
            partners = users.partner_id
            if not partners:
                continue
            request.message_subscribe(partner_ids=partners.ids)
            request.message_post(
                body=self.env._("Machine stopped: %(machine)s%(line)s. Please come.",
                                machine=request.equipment_id.display_name or request.name,
                                line=(' · %s' % request.mx_location) if request.mx_location else ''),
                partner_ids=partners.ids, message_type='comment', subtype_xmlid='mail.mt_comment')

    @api.model
    def _mx_done_stage(self):
        return self.env['maintenance.stage'].search([('done', '=', True)], order='sequence, id', limit=1)

    @api.model
    def _mx_repair_stage(self):
        """The first open stage after 'New' (Odoo's 'In Progress'), if there is one."""
        first = self._default_stage()
        return self.env['maintenance.stage'].search(
            [('done', '=', False), ('id', '!=', first.id), ('sequence', '>=', first.sequence)],
            order='sequence, id', limit=1)


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    mx_line = fields.Char('Line / Floor', help="Where the machine works, e.g. Line 3 · Floor 2.")

    mx_status = fields.Selection([('running', 'Running'), ('down', 'Down')], string='Status',
                                 compute='_compute_mx_status', store=True, default='running',
                                 help="Down while a breakdown (corrective request) is open.")
    mx_down_since = fields.Datetime('Down Since', compute='_compute_mx_status', store=True)

    @api.depends('maintenance_ids.stage_id.done', 'maintenance_ids.maintenance_type',
                 'maintenance_ids.archive', 'maintenance_ids.mx_stopped_at')
    def _compute_mx_status(self):
        for machine in self:
            open_breakdowns = machine.maintenance_ids.filtered(
                lambda r: r.maintenance_type == 'corrective' and not r.archive and not r.stage_id.done)
            stops = [d for d in open_breakdowns.mapped('mx_stopped_at') if d]
            machine.mx_status = 'down' if open_breakdowns else 'running'
            machine.mx_down_since = min(stops) if stops else False

    # reliability, from the breakdowns' own downtime (Odoo's MTBF / MTTR count whole days)
    mx_breakdown_count = fields.Integer('Breakdowns', compute='_compute_mx_reliability')
    mx_downtime_total = fields.Float('Total Downtime (min)', compute='_compute_mx_reliability')
    mx_mttr = fields.Float('MTTR (min)', compute='_compute_mx_reliability',
                           help="Mean Time To Repair: average minutes from machine stopped to running again.")
    mx_mtbf = fields.Float('MTBF (h)', compute='_compute_mx_reliability',
                           help="Mean Time Between Failures: hours the machine ran per breakdown, "
                                "counted from its effective date.")

    @api.depends('maintenance_ids.mx_downtime', 'maintenance_ids.maintenance_type', 'effective_date')
    def _compute_mx_reliability(self):
        now = fields.Datetime.now()
        for machine in self:
            breakdowns = machine.maintenance_ids.filtered(
                lambda r: r.maintenance_type == 'corrective' and r.mx_stopped_at)
            fixed = breakdowns.filtered('mx_running_at')
            down = sum(fixed.mapped('mx_downtime'))
            machine.mx_breakdown_count = len(breakdowns)
            machine.mx_downtime_total = down
            machine.mx_mttr = round(down / len(fixed), 1) if fixed else 0
            start = datetime.combine(machine.effective_date, time.min) if machine.effective_date else machine.create_date
            if breakdowns and start:
                hours = (now - start).total_seconds() / 3600 - down / 60
                machine.mx_mtbf = round(max(hours, 0) / len(breakdowns), 1)
            else:
                machine.mx_mtbf = 0

    def _mx_scan_url(self):
        """What the QR sticker holds: opens this machine on the Machine Desk."""
        self.ensure_one()
        return '%s/mx/m/%s' % (self.get_base_url(), self.id)

    def _mx_qr_src(self):
        self.ensure_one()
        return '/report/barcode/?' + urlencode({'barcode_type': 'QR', 'value': self._mx_scan_url(),
                                                'width': 240, 'height': 240})
