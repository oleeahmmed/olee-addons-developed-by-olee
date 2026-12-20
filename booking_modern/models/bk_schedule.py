from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import ValidationError

WEEKDAYS = [('0', 'Monday'), ('1', 'Tuesday'), ('2', 'Wednesday'), ('3', 'Thursday'),
            ('4', 'Friday'), ('5', 'Saturday'), ('6', 'Sunday')]


def local_to_utc(tz, day, hour):
    """Naive UTC datetime of `hour` (float, 24.0 = next midnight) on `day` in `tz`."""
    naive = datetime.combine(day, time.min) + timedelta(minutes=round(hour * 60))
    return tz.localize(naive).astimezone(pytz.utc).replace(tzinfo=None)


def utc_to_local(tz, when):
    return pytz.utc.localize(when).astimezone(tz)


class BkSchedule(models.Model):
    _name = 'bk.schedule'
    _description = 'Availability plan'
    _order = 'name, id'

    name = fields.Char(required=True, default='Working hours')
    user_id = fields.Many2one('res.users', 'Owner', required=True, index=True, ondelete='cascade',
                              default=lambda self: self.env.user)
    tz = fields.Selection(_tz_get, 'Timezone', required=True, default=lambda self: self.env.user.tz or 'UTC')
    line_ids = fields.One2many('bk.schedule.line', 'schedule_id', 'Weekly hours', copy=True,
                               default=lambda self: self._default_line_ids())
    override_ids = fields.One2many('bk.schedule.override', 'schedule_id', 'Date overrides', copy=True)
    summary = fields.Char('Days', compute='_compute_summary')

    @api.model
    def _default_line_ids(self):
        """The company's working hours, or Monday to Friday 9:00 - 17:00."""
        company = self.env.company.sudo()
        # the field comes with Odoo's `resource` module (HR, projects, manufacturing…)
        attendances = company.resource_calendar_id.attendance_ids if 'resource_calendar_id' in company._fields else []
        hours = sorted({
            (a.dayofweek, a.hour_from, a.hour_to) for a in attendances
            if a.day_period != 'lunch' and 0 <= a.hour_from < a.hour_to <= 24
        })
        # two-week calendars list both weeks: keep hours that do not overlap
        kept = []
        for day, start, stop in hours:
            if not any(k[0] == day and start < k[2] and stop > k[1] for k in kept):
                kept.append((day, start, stop))
        kept = kept or [(str(d), 9.0, 17.0) for d in range(5)]
        return [(0, 0, {'dayofweek': d, 'hour_from': f, 'hour_to': t}) for d, f, t in kept]

    @api.depends('line_ids.dayofweek')
    def _compute_summary(self):
        names = dict(self.env['bk.schedule.line']._fields['dayofweek']._description_selection(self.env))
        for plan in self:
            days = sorted({d for d in plan.line_ids.mapped('dayofweek') if d})
            plan.summary = ', '.join(names[d][:3] for d in days)

    def _open_intervals(self, date_from, date_to):
        """Open hours between two local dates (included): sorted, merged naive UTC (start, stop)."""
        self.ensure_one()
        tz = pytz.timezone(self.tz)
        weekly, special = {}, {}
        for line in self.line_ids:
            weekly.setdefault(int(line.dayofweek), []).append((line.hour_from, line.hour_to))
        for line in self.override_ids:
            hours = special.setdefault(line.date, [])
            if not line.closed:
                hours.append((line.hour_from, line.hour_to))
        intervals = []
        day = date_from
        while day <= date_to:
            for hour_from, hour_to in special.get(day, weekly.get(day.weekday(), [])):
                intervals.append((local_to_utc(tz, day, hour_from), local_to_utc(tz, day, hour_to)))
            day += timedelta(days=1)
        merged = []
        for start, stop in sorted(intervals):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(stop, merged[-1][1]))
            elif stop > start:
                merged.append((start, stop))
        return merged


class BkScheduleLine(models.Model):
    _name = 'bk.schedule.line'
    _description = 'Availability: weekly hours'
    _order = 'dayofweek, hour_from'

    schedule_id = fields.Many2one('bk.schedule', required=True, ondelete='cascade', index=True)
    dayofweek = fields.Selection(WEEKDAYS, 'Day', required=True, default='0')
    hour_from = fields.Float('From', default=9.0)
    hour_to = fields.Float('To', default=17.0)

    @api.constrains('hour_from', 'hour_to')
    def _check_hours(self):
        for line in self:
            if not 0 <= line.hour_from < line.hour_to <= 24:
                raise ValidationError(self.env._("The end hour must be after the start hour, between 0:00 and 24:00."))


class BkScheduleOverride(models.Model):
    _name = 'bk.schedule.override'
    _description = 'Availability: date override'
    _order = 'date, hour_from'

    schedule_id = fields.Many2one('bk.schedule', required=True, ondelete='cascade', index=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    closed = fields.Boolean('Day off')
    hour_from = fields.Float('From', default=9.0)
    hour_to = fields.Float('To', default=17.0)
    note = fields.Char()

    @api.constrains('hour_from', 'hour_to', 'closed')
    def _check_hours(self):
        for line in self:
            if not line.closed and not 0 <= line.hour_from < line.hour_to <= 24:
                raise ValidationError(self.env._("The end hour must be after the start hour, between 0:00 and 24:00."))
