import re
from datetime import timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .bk_profile import SLUG, to_slug
from .bk_schedule import local_to_utc, utc_to_local

SEARCH_AHEAD_DAYS = 60
TAKEN = ('pending', 'confirmed')


class BkEventType(models.Model):
    _name = 'bk.event.type'
    _description = 'Meeting type'
    _order = 'sequence, id'

    name = fields.Char('Title', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    profile_id = fields.Many2one(
        'bk.profile', 'Booking page', required=True, index=True, ondelete='cascade',
        default=lambda self: self.env['bk.profile'].search([('user_id', '=', self.env.uid)], limit=1))
    user_id = fields.Many2one(related='profile_id.user_id', store=True, index=True)
    slug = fields.Char('Link', required=True, copy=False,
                       compute='_compute_slug', store=True, readonly=False, precompute=True)
    description = fields.Text()
    hidden = fields.Boolean('Secret link', help="Not listed on the booking page; people with the link can book.")
    duration = fields.Integer('Length (minutes)', required=True, default=30)
    extra_durations = fields.Char('Other lengths', help="Let guests choose: minutes separated by commas, e.g. 15, 45, 60.")
    location_type = fields.Selection([
        ('discuss', 'Odoo video call'), ('link', 'Video link'), ('in_person', 'In person'),
        ('host_phone', 'Guest calls the host'), ('guest_phone', 'Host calls the guest'),
    ], 'Place', required=True, default='discuss')
    location = fields.Char('Link, address or number')
    schedule_id = fields.Many2one('bk.schedule', 'Availability', ondelete='restrict',
                                  domain="[('user_id', '=', user_id)]", help="Empty: the page's default availability.")

    slot_step = fields.Integer('Start every (minutes)', help="0: as long as the meeting.")
    buffer_before = fields.Integer('Free time before (minutes)')
    buffer_after = fields.Integer('Free time after (minutes)')
    min_notice = fields.Integer('Minimum notice (minutes)', default=120)
    window_type = fields.Selection([('rolling', 'Days from today'), ('range', 'Between two dates'),
                                    ('unlimited', 'No limit')], 'Bookable', required=True, default='rolling')
    window_days = fields.Integer('Days ahead', default=60)
    window_from = fields.Date('First date')
    window_to = fields.Date('Last date')
    limit_day = fields.Integer('Meetings per day', help="0: no limit")
    limit_week = fields.Integer('Meetings per week', help="0: no limit")
    limit_month = fields.Integer('Meetings per month', help="0: no limit")
    limit_guest = fields.Integer('Open bookings per guest', default=5,
                                 help="Upcoming bookings one email address can hold. 0: no limit")
    seats = fields.Integer(default=1, required=True, help="More than 1: several guests share the same time.")
    show_seats = fields.Boolean('Show seats left', default=True)

    requires_confirmation = fields.Boolean('I confirm each booking')
    allow_cancel = fields.Boolean('Guest can cancel', default=True)
    allow_reschedule = fields.Boolean('Guest can reschedule', default=True)
    redirect_url = fields.Char('Go to after booking', help="Page opened after booking, e.g. https://example.com/thanks")
    alarm_ids = fields.Many2many('calendar.alarm', string='Reminders')
    question_ids = fields.One2many('bk.question', 'event_type_id', 'Questions', copy=True)
    booking_ids = fields.One2many('bk.booking', 'event_type_id', 'Bookings')
    booking_count = fields.Integer(compute='_compute_booking_count')
    url = fields.Char('Public link', compute='_compute_url')
    embed_code = fields.Text(compute='_compute_url')

    _slug_uniq = models.Constraint('unique(profile_id, slug)', "This page already has a meeting type with this link.")
    _numbers = models.Constraint(
        'CHECK(duration BETWEEN 5 AND 1440 AND seats >= 1 AND slot_step >= 0'
        ' AND buffer_before BETWEEN 0 AND 1440 AND buffer_after BETWEEN 0 AND 1440'
        ' AND min_notice >= 0 AND window_days >= 0 AND limit_day >= 0 AND limit_week >= 0'
        ' AND limit_month >= 0 AND limit_guest >= 0)',
        "A meeting lasts 5 minutes to 24 hours, free time is at most 24 hours, and numbers cannot be negative.")

    @api.depends('name', 'profile_id')
    def _compute_slug(self):
        Kind = self.env['bk.event.type'].with_context(active_test=False)
        for kind in self:
            if kind.slug or not kind.name:
                continue
            base = to_slug(self.env, kind.name, 'meeting')
            slug, n = base, 1
            while Kind.search_count([('profile_id', '=', kind.profile_id.id), ('slug', '=', slug)]):
                n += 1
                slug = f'{base}-{n}'
            kind.slug = slug

    @api.depends('slug', 'profile_id.slug')
    def _compute_url(self):
        for kind in self:
            root = kind.get_base_url()
            path = f'{kind.profile_id.slug}/{kind.slug}'
            kind.url = f'{root}/book/{path}' if kind.slug else False
            kind.embed_code = (
                f'<div data-booking="{path}"></div>\n'
                f'<!-- or a pop-up: <button data-booking-popup="{path}">Book</button> -->\n'
                f'<script src="{root}/booking_modern/static/embed/embed.js" async></script>')

    def _compute_booking_count(self):
        counts = dict(self.env['bk.booking']._read_group(
            [('event_type_id', 'in', self.ids), ('state', 'in', TAKEN)], ['event_type_id'], ['__count']))
        for kind in self:
            kind.booking_count = counts.get(kind, 0)

    @api.constrains('slug')
    def _check_slug(self):
        for kind in self:
            if not SLUG.match(kind.slug):
                raise ValidationError(self.env._("Use small letters, numbers and dashes in the link."))

    @api.constrains('seats', 'extra_durations', 'duration')
    def _check_durations(self):
        for kind in self:
            parts = [p.strip() for p in (kind.extra_durations or '').split(',') if p.strip()]
            if any(not p.isdecimal() or not 5 <= int(p) <= 1440 for p in parts):
                raise ValidationError(self.env._("Other lengths: minutes separated by commas, e.g. 15, 45, 60."))
            if kind.seats > 1 and len(kind._durations()) > 1:
                raise ValidationError(self.env._("A meeting with several seats has one length only."))

    @api.constrains('window_type', 'window_from', 'window_to')
    def _check_window(self):
        for kind in self:
            if kind.window_type == 'range' and not (
                    kind.window_from and kind.window_to and kind.window_from <= kind.window_to):
                raise ValidationError(self.env._("Set a first and a last date."))

    @api.constrains('redirect_url', 'location_type', 'location')
    def _check_place(self):
        for kind in self:
            for url in (kind.redirect_url, kind.location if kind.location_type == 'link' else False):
                if url and not re.match(r'https?://', url):
                    raise ValidationError(self.env._("Links must start with https:// or http://"))
            if kind.location_type in ('link', 'in_person', 'host_phone') and not kind.location:
                raise ValidationError(self.env._("Fill in the link, address or phone number of the meeting."))

    @api.constrains('schedule_id', 'profile_id')
    def _check_schedule(self):
        for kind in self:
            if kind.schedule_id and kind.schedule_id.user_id != kind.user_id:
                raise ValidationError(self.env._("Choose an availability plan of the same host."))

    def action_preview(self):
        return {'type': 'ir.actions.act_url', 'url': f'/book/{self.profile_id.slug}/{self.slug}', 'target': 'new'}

    def action_bookings(self):
        return {
            'type': 'ir.actions.act_window', 'name': self.name, 'res_model': 'bk.booking',
            'views': [(False, 'list'), (False, 'calendar'), (False, 'form')],
            'domain': [('event_type_id', '=', self.id)],
        }

    # ------------------------------------------------------------------ free times
    def _durations(self):
        self.ensure_one()
        extra = [int(p) for p in (self.extra_durations or '').split(',') if p.strip().isdecimal()]
        return sorted({self.duration, *extra})

    def _plan(self):
        return self.schedule_id or self.profile_id.schedule_id

    def _busy_intervals(self, start, stop, ignore):
        """Times the host is taken, as (start, stop, shared key), and seats taken per shared key."""
        self.ensure_one()
        margin = timedelta(days=1)  # the longest free time around a meeting
        bookings = self.env['bk.booking'].search([
            ('user_id', '=', self.user_id.id), ('state', 'in', TAKEN),
            ('start', '<', stop + margin), ('stop', '>', start - margin), ('id', 'not in', ignore.ids)])
        busy, seats = [], {}
        for booking in bookings:
            kind = booking.event_type_id
            key = (booking.start, booking.stop) if kind == self else None
            if key:
                seats[key] = seats.get(key, 0) + 1
            busy.append((booking.start - timedelta(minutes=kind.buffer_before),
                         booking.stop + timedelta(minutes=kind.buffer_after), key))
        partner = self.user_id.partner_id
        tz = pytz.timezone(self._plan().tz)
        # a shared time keeps its calendar meeting while a guest of it is being rescheduled
        events = self.env['calendar.event'].search([
            ('partner_ids', 'in', partner.ids), ('show_as', '=', 'busy'),
            ('start', '<', stop + margin), ('stop', '>', start - margin),
            ('id', 'not in', (bookings | ignore).calendar_event_id.ids)])
        for event in events:
            if event.attendee_ids.filtered(lambda a: a.partner_id == partner and a.state == 'declined'):
                continue
            if event.allday:
                busy.append((local_to_utc(tz, event.start_date, 0), local_to_utc(tz, event.stop_date, 24), None))
            else:
                busy.append((event.start, event.stop, None))
        return busy, seats

    def _limit_checker(self, start, stop, tz, ignore):
        """Function telling whether a meeting limit is reached on a time's day, week or month (host's timezone)."""
        limits = {'day': self.limit_day, 'week': self.limit_week, 'month': self.limit_month}
        if not any(limits.values()):
            return lambda when: False
        margin = timedelta(days=32)
        bookings = self.env['bk.booking'].search([
            ('event_type_id', '=', self.id), ('state', 'in', TAKEN),
            ('start', '>=', start - margin), ('start', '<=', stop + margin), ('id', 'not in', ignore.ids)])

        def keys(when):
            local = utc_to_local(tz, when).date()
            return {'day': local, 'week': local - timedelta(days=local.weekday()), 'month': (local.year, local.month)}

        taken = {}
        for when in set(bookings.mapped('start')):  # guests sharing a time are one meeting
            for period_key in keys(when).items():
                taken[period_key] = taken.get(period_key, 0) + 1
        return lambda when: any(
            limits[period] and taken.get((period, key), 0) >= limits[period] for period, key in keys(when).items())

    def _free_slots(self, start, stop, duration=None, ignore=None):
        """Free times starting in [start, stop[ (naive UTC): [(start, seats left)]. `ignore`: bookings being moved."""
        self = self.sudo()
        self.ensure_one()
        ignore = self.env['bk.booking'] if ignore is None else ignore.sudo()
        duration = duration or self.duration
        tz = pytz.timezone(self._plan().tz)
        now = fields.Datetime.now()
        today = utc_to_local(tz, now).date()
        start = max(start, now + timedelta(minutes=self.min_notice))
        first_day, last_day = today, None
        if self.window_type == 'range':
            first_day, last_day = self.window_from, self.window_to
        elif self.window_type == 'rolling':
            last_day = today + timedelta(days=self.window_days)
        if start >= stop or not self.active or not self.profile_id.active:
            return []

        length = timedelta(minutes=duration)
        step = timedelta(minutes=self.slot_step or duration)
        before, after = timedelta(minutes=self.buffer_before), timedelta(minutes=self.buffer_after)
        busy, seats = self._busy_intervals(start, stop + length, ignore)
        limit_reached = self._limit_checker(start, stop, tz, ignore)
        slots = []
        for open_from, open_to in self._plan()._open_intervals(
                start.date() - timedelta(days=2), stop.date() + timedelta(days=2)):
            current = open_from
            while current + length <= open_to and current < stop:
                begin, end = current, current + length
                current += step
                local_day = utc_to_local(tz, begin).date()
                if begin < start or local_day < first_day or (last_day and local_day > last_day):
                    continue
                taken = seats.get((begin, end), 0)
                if taken >= self.seats:
                    continue
                if any(busy_from < end + after and busy_to > begin - before and not (key and key == (begin, end))
                       for busy_from, busy_to, key in busy):
                    continue
                if not taken and limit_reached(begin):
                    continue
                slots.append((begin, self.seats - taken))
        return slots

    def _next_free_slot(self, start, duration=None, ignore=None):
        """First free time in the coming weeks, for the "next free day" button."""
        for days in range(0, SEARCH_AHEAD_DAYS, 15):
            begin = start + timedelta(days=days)
            slots = self._free_slots(begin, begin + timedelta(days=15), duration, ignore)
            if slots:
                return slots[0][0]
        return False


class BkQuestion(models.Model):
    _name = 'bk.question'
    _description = 'Booking question'
    _order = 'sequence, id'

    event_type_id = fields.Many2one('bk.event.type', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char('Question', required=True)
    kind = fields.Selection([('text', 'Short text'), ('long', 'Long text'), ('phone', 'Phone'), ('number', 'Number'),
                             ('choice', 'Choice'), ('check', 'Checkbox')], 'Answer', required=True, default='text')
    options = fields.Char('Choices', help="Separated by commas")
    required = fields.Boolean()

    @api.constrains('kind', 'options')
    def _check_options(self):
        for question in self:
            if question.kind == 'choice' and not question._options():
                raise ValidationError(self.env._("Give the choices of “%s”, separated by commas.", question.name))

    def _options(self):
        return [o.strip() for o in (self.options or '').split(',') if o.strip()]
