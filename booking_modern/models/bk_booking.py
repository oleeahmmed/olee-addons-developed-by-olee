import base64
import uuid
from datetime import timedelta

import pytz

from odoo import api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import UserError
from odoo.tools import email_normalize, format_datetime

from .bk_event_type import TAKEN


def _ics_text(value):
    value = (value or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
    return value.replace('\r\n', '\\n').replace('\n', '\\n').replace('\r', '')


def _ics_fold(line):
    """RFC 5545: lines of 75 bytes at most, continued with a space."""
    parts, current = [], ''
    for char in line:
        if len((current + char).encode()) > 73:
            parts.append(current)
            current = ''
        current += char
    return '\r\n '.join([*parts, current])


class BkBooking(models.Model):
    _name = 'bk.booking'
    _description = 'Booking'
    _inherit = ['mail.thread']
    _order = 'start desc, id desc'

    name = fields.Char('Booking', compute='_compute_name', store=True)
    event_type_id = fields.Many2one('bk.event.type', 'Meeting type', required=True, readonly=True,
                                    index=True, ondelete='restrict')
    user_id = fields.Many2one(related='event_type_id.user_id', string='Host', store=True, index=True)
    state = fields.Selection([('pending', 'To confirm'), ('confirmed', 'Confirmed'),
                              ('rejected', 'Declined'), ('cancelled', 'Cancelled')],
                             'Status', required=True, readonly=True, default='pending', index=True, tracking=True)
    start = fields.Datetime(required=True, readonly=True, index=True, tracking=True)
    stop = fields.Datetime('End', required=True, readonly=True)
    duration = fields.Integer('Minutes', compute='_compute_duration', store=True)

    partner_id = fields.Many2one('res.partner', 'Contact', readonly=True, index=True, ondelete='restrict')
    guest_name = fields.Char('Guest', required=True, readonly=True)
    guest_email = fields.Char('Email', required=True, readonly=True, index=True)
    guest_phone = fields.Char('Phone', readonly=True)
    guest_tz = fields.Selection(_tz_get, "Guest's timezone", readonly=True, default='UTC')
    guest_note = fields.Text('Note from the guest', readonly=True)
    answers = fields.Json('Answers (data)', readonly=True)
    answers_text = fields.Text('Answers', compute='_compute_answers_text')

    location = fields.Char('Place', compute='_compute_location')
    calendar_event_id = fields.Many2one('calendar.event', 'Calendar meeting', readonly=True, copy=False,
                                        index='btree_not_null', ondelete='set null')
    access_token = fields.Char(required=True, readonly=True, copy=False, index=True, groups='base.group_system',
                               default=lambda self: uuid.uuid4().hex)
    reason = fields.Text('Reason', help="Told to the guest when you decline or cancel.")
    reschedule_count = fields.Integer('Times moved', readonly=True)
    no_show = fields.Boolean('No-show', readonly=True, tracking=True)

    _token_uniq = models.Constraint('unique(access_token)', "The booking link must be unique.")

    @api.depends('event_type_id.name', 'guest_name')
    def _compute_name(self):
        for booking in self:
            booking.name = f"{booking.event_type_id.name or ''} – {booking.guest_name or ''}"

    @api.depends('start', 'stop')
    def _compute_duration(self):
        for booking in self:
            booking.duration = (booking.stop - booking.start).total_seconds() // 60 if booking.start and booking.stop else 0

    @api.depends('answers')
    def _compute_answers_text(self):
        for booking in self:
            booking.answers_text = '\n'.join(f"{a['question']}: {a['answer']}" for a in booking.answers or [])

    @api.depends('event_type_id.location', 'event_type_id.location_type', 'guest_phone',
                 'calendar_event_id.videocall_location')
    def _compute_location(self):
        for booking in self.sudo():
            kind = booking.event_type_id
            if kind.location_type == 'discuss':
                booking.location = booking.calendar_event_id.videocall_location
            elif kind.location_type == 'guest_phone':
                booking.location = booking.guest_phone
            else:
                booking.location = kind.location

    # ------------------------------------------------------------------ guest side (called with sudo)
    @api.model
    def _clean_guest(self, kind, data):
        """Booking values from what the public form sent; UserError when something is missing."""
        _ = self.env._

        def text(value, size):
            return str(value or '').strip()[:size]

        name = ' '.join(text(data.get('name'), 100).split())
        email = email_normalize(text(data.get('email'), 200))
        phone = text(data.get('phone'), 40)
        if not name:
            raise UserError(_("Please enter your name."))
        if not email:
            raise UserError(_("Please enter a valid email address."))
        if kind.location_type == 'guest_phone' and not phone:
            raise UserError(_("Please enter the phone number to call."))
        sent = data.get('answers') if isinstance(data.get('answers'), dict) else {}
        answers = []
        for question in kind.question_ids:
            value = sent.get(str(question.id))
            if question.kind == 'check':
                value = _("Yes") if value else ''
            else:
                value = text(value, 2000)
            if question.required and not value:
                raise UserError(_("Please answer “%s”.", question.name))
            if value and question.kind == 'choice' and value not in question._options():
                raise UserError(_("Please choose one of the answers of “%s”.", question.name))
            if value:
                answers.append({'question': question.name, 'answer': value})
        return {
            'guest_name': name, 'guest_email': email, 'guest_phone': phone,
            'guest_note': text(data.get('note'), 2000), 'answers': answers,
            'guest_tz': data.get('tz') if data.get('tz') in pytz.all_timezones_set else 'UTC',
        }

    @api.model
    def _reserve(self, kind, start, duration, ignore=None):
        """Check that the time is still free. Writing the host's row first makes two simultaneous
        bookings collide in PostgreSQL: Odoo replays the second one, which then sees the first."""
        page = kind.profile_id
        page.booking_stamp += 1
        page.flush_recordset(['booking_stamp'])
        if duration not in kind._durations():
            raise UserError(self.env._("This length is not offered."))
        free = kind._free_slots(start, start + timedelta(minutes=1), duration, ignore)
        if start not in [slot for slot, _seats in free]:
            raise UserError(self.env._("Sorry, this time has just been taken. Please choose another one."))

    @api.model
    def _book(self, kind, start, duration, data):
        values = self._clean_guest(kind, data)
        self._reserve(kind, start, duration)
        same_guest = [('event_type_id', '=', kind.id), ('guest_email', '=', values['guest_email']),
                      ('state', 'in', TAKEN), ('start', '>', fields.Datetime.now())]
        if self.search_count([*same_guest, ('start', '=', start)]):
            raise UserError(self.env._("You already booked this time."))
        if kind.limit_guest and self.search_count(same_guest) >= kind.limit_guest:
            raise UserError(self.env._("You already have several upcoming bookings. Cancel one of them first."))
        Partner = self.env['res.partner']
        partner = Partner.search([('email_normalized', '=', values['guest_email'])], limit=1) or Partner.create({
            'name': values['guest_name'], 'email': values['guest_email'], 'phone': values['guest_phone'],
            'tz': values['guest_tz'],
        })
        booking = self.create({
            **values, 'event_type_id': kind.id, 'partner_id': partner.id,
            'start': start, 'stop': start + timedelta(minutes=duration),
        })
        if kind.requires_confirmation:
            booking._announce('requested')
        else:
            booking._confirm()
        return booking

    def _guest_can(self, what):
        self.ensure_one()
        return (self.state in TAKEN and self.start > fields.Datetime.now()
                and self.event_type_id[f'allow_{what}'])

    def _move(self, start):
        """The guest takes another time."""
        self.ensure_one()
        kind = self.event_type_id
        if not self._guest_can('reschedule'):
            raise UserError(self.env._("This booking can no longer be moved."))
        duration = self.duration
        if start == self.start:
            raise UserError(self.env._("This is already the time of your booking."))
        self._reserve(kind, start, duration, ignore=self)
        self._leave_calendar()
        self.write({
            'start': start, 'stop': start + timedelta(minutes=duration),
            'reschedule_count': self.reschedule_count + 1,
            'state': 'pending' if kind.requires_confirmation else 'confirmed',
        })
        if self.state == 'confirmed':
            self._join_calendar()
        self._announce('rescheduled')

    # ------------------------------------------------------------------ host side
    def action_confirm(self):
        for booking in self:
            if booking.state != 'pending':
                raise UserError(self.env._("Only bookings to confirm can be confirmed."))
        self._confirm()

    def action_reject(self):
        for booking in self:
            if booking.state != 'pending':
                raise UserError(self.env._("Only bookings to confirm can be declined."))
        self.write({'state': 'rejected'})
        for booking in self:
            booking._announce('rejected')

    def action_cancel(self):
        self._cancel(by_host=True)

    def action_no_show(self):
        for booking in self:
            if booking.state != 'confirmed' or booking.start > fields.Datetime.now():
                raise UserError(self.env._("Mark a no-show on a confirmed booking that has started."))
            booking.no_show = not booking.no_show
            if booking.no_show:
                self.env['bk.webhook']._queue(booking, 'no_show')

    def action_open_meeting(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'calendar.event',
                'res_id': self.calendar_event_id.id, 'views': [(False, 'form')]}

    def _confirm(self):
        for booking in self:
            booking.state = 'confirmed'
            booking._join_calendar()
            booking._announce('confirmed')

    def _cancel(self, by_host=False, reason=None):
        for booking in self.filtered(lambda b: b.state in TAKEN):
            booking.write({'state': 'cancelled', **({'reason': reason} if reason else {})})
            booking._leave_calendar()
            booking._announce('cancelled', by_host=by_host)

    def _follow_calendar(self):
        """The host moved the meeting in the calendar."""
        for booking in self:
            event = booking.calendar_event_id
            if (event.start, event.stop) != (booking.start, booking.stop):
                booking.write({'start': event.start, 'stop': event.stop,
                               'reschedule_count': booking.reschedule_count + 1})
                booking._announce('rescheduled', by_host=True)

    # ------------------------------------------------------------------ Odoo calendar
    def _calendar(self):
        """The calendar as the host, without Odoo's own invitations: bookings send their own emails."""
        return self.env['calendar.event'].with_user(self.user_id).sudo().with_context(
            bk_sync=True, no_mail_to_attendees=True, mail_create_nolog=True, mail_notify_author=False,
            default_res_model=False, default_res_id=False, lang=self.user_id.lang)

    def _join_calendar(self):
        self.ensure_one()
        booking = self.sudo()
        kind = booking.event_type_id
        Event = booking._calendar()
        if kind.seats > 1:
            shared = booking.search([
                ('event_type_id', '=', kind.id), ('state', '=', 'confirmed'), ('start', '=', booking.start),
                ('stop', '=', booking.stop), ('calendar_event_id', '!=', False), ('id', '!=', booking.id)], limit=1)
            if shared:
                event = Event.browse(shared.calendar_event_id.id)
                event.write({'partner_ids': [(4, booking.partner_id.id)]})
                booking.calendar_event_id = event.id
                booking._accept_attendees()
                return
        event = Event.create({
            'name': kind.name if kind.seats > 1 else booking.name,
            'start': booking.start, 'stop': booking.stop, 'user_id': booking.user_id.id,
            'partner_ids': [(6, 0, (booking.user_id.partner_id | booking.partner_id).ids)],
            'alarm_ids': [(6, 0, kind.alarm_ids.ids)],
            'location': kind.location if kind.location_type in ('in_person', 'host_phone') else booking.guest_phone
            if kind.location_type == 'guest_phone' else False,
            'videocall_location': kind.location if kind.location_type == 'link' else False,
        })
        if kind.location_type == 'discuss':
            event._set_discuss_videocall_location()
        booking.calendar_event_id = event.id
        booking._accept_attendees()

    def _accept_attendees(self):
        partners = self.user_id.partner_id | self.partner_id
        self.calendar_event_id.attendee_ids.filtered(lambda a: a.partner_id in partners).state = 'accepted'

    def _leave_calendar(self):
        for booking in self.sudo():
            event = booking._calendar().browse(booking.calendar_event_id.id).exists()
            booking.calendar_event_id = False
            if not event or not event.active:  # deleted or archived by the host: nothing to clean
                continue
            others = booking.search([('calendar_event_id', '=', event.id), ('state', '=', 'confirmed'),
                                     ('id', '!=', booking.id)])
            if not others:
                event.unlink()
            elif booking.partner_id not in others.partner_id | booking.user_id.partner_id:
                event.write({'partner_ids': [(3, booking.partner_id.id)]})

    # ------------------------------------------------------------------ messages
    def _manage_url(self):
        self.ensure_one()
        return f'{self.get_base_url()}/book/my/{self.sudo().access_token}'

    def _when(self, tz=None, lang=None):
        """Start in the reader's timezone, e.g. "Monday 4 May 2026, 10:30 (Asia/Dhaka)"."""
        self.ensure_one()
        tz = tz or self.guest_tz or 'UTC'
        env = self.with_context(lang=lang).env if lang else self.env
        return f"{format_datetime(env, self.start, tz=tz, dt_format='EEEE d MMMM y, HH:mm')} ({tz.replace('_', ' ')})"

    def _ics(self):
        self.ensure_one()
        booking = self.sudo()
        stamp = '%Y%m%dT%H%M%SZ'
        cancelled = booking.state in ('cancelled', 'rejected')
        lines = [
            'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Modern Booking//Odoo//EN',
            'METHOD:%s' % ('CANCEL' if cancelled else 'PUBLISH'), 'BEGIN:VEVENT',
            f'UID:{booking.id}-{booking.create_date:%Y%m%d%H%M%S}@modern-booking',
            f'SEQUENCE:{booking.reschedule_count + (1 if cancelled else 0)}',
            f'DTSTAMP:{fields.Datetime.now().strftime(stamp)}',
            f'DTSTART:{booking.start.strftime(stamp)}', f'DTEND:{booking.stop.strftime(stamp)}',
            f'SUMMARY:{_ics_text(booking.name)}', f'LOCATION:{_ics_text(booking.location)}',
            f'DESCRIPTION:{_ics_text(booking.event_type_id.description)}',
            'STATUS:%s' % ('CANCELLED' if cancelled else 'CONFIRMED' if booking.state == 'confirmed' else 'TENTATIVE'),
            'END:VEVENT', 'END:VCALENDAR',
        ]
        return ('\r\n'.join(_ics_fold(line) for line in lines) + '\r\n').encode()

    def _announce(self, topic, by_host=False):
        """Email the guest and the host, and call the webhooks."""
        self.ensure_one()
        booking = self.sudo().with_context(bk_topic=topic, bk_by_host=by_host)
        guest_mail = {}
        if booking.state in ('confirmed', 'cancelled'):
            guest_mail['attachment_ids'] = [(0, 0, {
                'name': 'booking.ics', 'mimetype': 'text/calendar', 'datas': base64.b64encode(booking._ics()),
            })]
        booking.env.ref('booking_modern.mail_template_guest').send_mail(booking.id, email_values=guest_mail)
        if booking.user_id.email and not by_host and not (topic == 'rejected'):
            booking.env.ref('booking_modern.mail_template_host').send_mail(booking.id)
        booking.env.ref('mail.ir_cron_mail_scheduler_action')._trigger()
        booking.env['bk.webhook']._queue(booking, topic)

    def _mail_title(self, for_host=False):
        """Subject and heading of the emails, by what just happened."""
        _ = self.env._
        self.ensure_one()
        topic = self.env.context.get('bk_topic') or ('confirmed' if self.state == 'confirmed' else 'requested')
        if topic == 'rescheduled' and self.state == 'pending':
            return _("New time to confirm") if for_host else _("New time asked, waiting for confirmation")
        return {
            'requested': _("New booking to confirm") if for_host else _("Request received, waiting for confirmation"),
            'confirmed': _("New booking") if for_host else _("Your booking is confirmed"),
            'rescheduled': _("Booking moved") if for_host else _("Your booking has a new time"),
            'cancelled': _("Booking cancelled") if for_host else _("Your booking is cancelled"),
            'rejected': _("Booking declined") if for_host else _("Your booking could not be accepted"),
        }[topic]

    def _webhook_values(self):
        self.ensure_one()
        return {
            'id': self.id, 'status': self.state, 'meeting_type': self.event_type_id.slug,
            'title': self.event_type_id.name, 'start': self.start.isoformat() + 'Z', 'end': self.stop.isoformat() + 'Z',
            'host': {'name': self.user_id.name, 'email': self.user_id.email or ''},
            'guest': {'name': self.guest_name, 'email': self.guest_email, 'phone': self.guest_phone or '',
                      'timezone': self.guest_tz},
            'place': self.location or '', 'note': self.guest_note or '', 'answers': self.answers or [],
            'reason': self.reason or '', 'times_moved': self.reschedule_count, 'no_show': self.no_show,
        }
