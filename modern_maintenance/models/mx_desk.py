from datetime import datetime, time

import pytz

from odoo import api, fields, models
from odoo.exceptions import UserError


class MxDesk(models.AbstractModel):
    """Machine Desk: the floor's one screen. Every method works with the user's own rights on
    Odoo's maintenance.request / maintenance.equipment and returns the fresh desk."""

    _name = 'mx.desk'
    _description = 'Machine Desk'

    # ------------------------------------------------------------------ helpers
    @api.model
    def _day_start(self):
        """Today's 00:00 in the user's time zone, as naive UTC (how Odoo stores datetimes)."""
        tz = pytz.timezone(self.env.user.tz or 'UTC')
        local = datetime.now(tz).date()
        return tz.localize(datetime.combine(local, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)

    @api.model
    def _open_domain(self, kind):
        return [('maintenance_type', '=', kind), ('archive', '=', False), ('stage_id.done', '=', False)]

    @api.model
    def _when(self, value):
        return fields.Datetime.to_string(value) if value else False

    # ------------------------------------------------------------------ read
    @api.model
    def load(self):
        Request = self.env['maintenance.request']
        Machine = self.env['maintenance.equipment']
        now = fields.Datetime.now()
        start = self._day_start()
        new_stage = Request._default_stage()

        down = Request.search(self._open_domain('corrective'), order='mx_stopped_at, id')
        due = Request.search(self._open_domain('preventive') + [
            '|', ('schedule_date', '=', False), ('schedule_date', '<', fields.Datetime.add(start, days=1)),
        ], order='schedule_date, id', limit=30)
        today = Request.search([('maintenance_type', '=', 'corrective'), ('archive', '=', False),
                                '|', ('mx_stopped_at', '>=', start), ('mx_running_at', '>=', start)])
        downtime = sum(
            ((r.mx_running_at or now) - max(r.mx_stopped_at, start)).total_seconds() / 60
            for r in today if r.mx_stopped_at
        )
        machines = Machine.search([], order='mx_line, name, id')
        open_by_machine = {r.equipment_id.id: r.id for r in down if r.equipment_id}
        due_machines = set(due.equipment_id.ids)
        return {
            'machines': [{
                'id': m.id,
                'name': m.name,
                'line': m.mx_line or '',
                'category': m.category_id.name or '',
                'down': m.id in open_by_machine,
                'request_id': open_by_machine.get(m.id, False),
                'due': m.id in due_machines,
            } for m in machines],
            'stats': {
                'down': len(down),
                'machines': len(machines),
                'today': len(today.filtered(lambda r: r.mx_stopped_at and r.mx_stopped_at >= start)),
                'downtime': round(max(downtime, 0)),
                'due': len(due),
            },
            'down': [{
                'id': r.id,
                'machine_id': r.equipment_id.id,
                'machine': r.equipment_id.display_name or r.name,
                'location': r.equipment_id.mx_line or '',
                'problem': r.mx_problem_id.name or '',
                'since': self._when(r.mx_stopped_at or r.create_date),
                'technician': r.user_id.name or '',
                'in_repair': bool(new_stage) and r.stage_id != new_stage,
            } for r in down],
            'due': [{
                'id': r.id,
                'name': r.name,
                'machine': r.equipment_id.display_name or '',
                'when': self._when(r.schedule_date),
                'late': bool(r.schedule_date and r.schedule_date < start),
            } for r in due],
            'problems': [{'id': p.id, 'name': p.name} for p in self.env['mx.problem'].search([])],
        }

    # ------------------------------------------------------------------ actions
    @api.model
    def report(self, equipment_id, problem_id=False, note=''):
        """Machine stopped: one breakdown request per machine (a second tap never duplicates)."""
        machine = self.env['maintenance.equipment'].browse(int(equipment_id)).exists()
        if not machine:
            raise UserError(self.env._("This machine no longer exists."))
        Request = self.env['maintenance.request']
        result = {'duplicate': False}
        existing = Request.search(self._open_domain('corrective') + [('equipment_id', '=', machine.id)], limit=1)
        if existing:
            result['duplicate'] = True
        else:
            problem = self.env['mx.problem'].browse(int(problem_id)).exists() if problem_id else False
            request = Request.create({
                'name': '%s — %s' % (machine.name, problem.name if problem else self.env._("Breakdown")),
                'equipment_id': machine.id,
                'maintenance_type': 'corrective',
                'priority': '3',
                'mx_problem_id': problem.id if problem else False,
                'description': note or False,
            })
            request._mx_notify_breakdown()
        result.update(self.load())
        return result

    @api.model
    def start(self, request_id):
        """The mechanic takes it: In Progress stage (if Odoo has one) and him as technician."""
        request = self.env['maintenance.request'].browse(int(request_id)).exists()
        if request and not request.stage_id.done:
            vals = {}
            stage = request._mx_repair_stage()
            if stage:
                vals['stage_id'] = stage.id
            if not request.user_id:
                vals['user_id'] = self.env.uid
            if vals:
                request.write(vals)
        return self.load()

    @api.model
    def finish(self, request_id, note=''):
        """Running again (breakdown) / done (preventive): Odoo's first done stage."""
        request = self.env['maintenance.request'].browse(int(request_id)).exists()
        if request and not request.stage_id.done:
            stage = request._mx_done_stage()
            if not stage:
                raise UserError(self.env._(
                    "No maintenance stage is marked 'Request Done'. Add one in Maintenance ▸ Configuration ▸ Stages."))
            request.write({'stage_id': stage.id})
            if note:
                request.message_post(body=note)
        return self.load()
