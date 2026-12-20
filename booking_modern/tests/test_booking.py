import hashlib
import hmac
from datetime import date, datetime, timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

NOW = '2026-05-03 00:00:00'  # a Sunday
MONDAY = date(2026, 5, 4)


class BookingCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.host = new_test_user(cls.env, 'bk_host', groups='booking_modern.group_booking_user',
                                 email='host@example.com', tz='Asia/Dhaka')
        cls.other = new_test_user(cls.env, 'bk_other', groups='booking_modern.group_booking_user', email='o@example.com')
        # Monday to Friday 9:00 - 12:00 in Dhaka = 3:00 - 6:00 UTC
        cls.plan = cls.env['bk.schedule'].create({
            'user_id': cls.host.id, 'tz': 'Asia/Dhaka', 'line_ids': [(5, 0, 0)] + [
                (0, 0, {'dayofweek': str(d), 'hour_from': 9, 'hour_to': 12}) for d in range(5)]})
        cls.page = cls.env['bk.profile'].create({
            'user_id': cls.host.id, 'name': 'Test Host', 'slug': 'bk-test-host', 'schedule_id': cls.plan.id})
        cls.kind = cls.env['bk.event.type'].create({
            'profile_id': cls.page.id, 'name': 'Test Call', 'duration': 60, 'min_notice': 0})
        cls.Booking = cls.env['bk.booking']

    def hours(self, day=MONDAY, **kw):
        start = datetime.combine(day, datetime.min.time())
        return [when.hour + when.minute / 60 for when, _seats in self.kind._free_slots(start, start + timedelta(days=1), **kw)]

    def book(self, hour=3, email='guest@example.com', day=MONDAY, **data):
        when = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour)
        return self.Booking._book(self.kind, when, self.kind.duration, {'name': 'Guest', 'email': email, **data})


@tagged('post_install', '-at_install')
@freeze_time(NOW)
class TestBooking(BookingCommon):

    # ---------------------------------------------------------------- free times
    def test_weekly_hours_and_overrides(self):
        self.assertEqual(self.hours(), [3, 4, 5])
        self.assertEqual(self.hours(date(2026, 5, 9)), [])  # Saturday
        self.plan.override_ids = [(0, 0, {'date': MONDAY, 'closed': True}),
                                  (0, 0, {'date': date(2026, 5, 9), 'hour_from': 14, 'hour_to': 15})]
        self.assertEqual(self.hours(), [])
        self.assertEqual(self.hours(date(2026, 5, 9)), [8])

    def test_daylight_saving(self):
        self.plan.tz = 'Europe/Paris'
        self.assertEqual(self.hours(date(2026, 10, 23)), [])          # beyond the 60 days
        self.kind.window_type = 'unlimited'
        self.assertEqual(self.hours(date(2026, 10, 23)), [7, 8, 9])   # summer time
        self.assertEqual(self.hours(date(2026, 10, 26)), [8, 9, 10])  # winter time

    def test_calendar_blocks(self):
        Event = self.env['calendar.event'].with_context(no_mail_to_attendees=True)
        partners = [(6, 0, self.host.partner_id.ids)]
        event = Event.create({'name': 'Busy', 'start': '2026-05-04 04:15:00', 'stop': '2026-05-04 04:45:00',
                              'user_id': self.host.id, 'partner_ids': partners})
        self.assertEqual(self.hours(), [3, 5])
        event.show_as = 'free'
        self.assertEqual(self.hours(), [3, 4, 5])
        Event.create({'name': 'Holiday', 'allday': True, 'start_date': MONDAY, 'stop_date': MONDAY,
                      'user_id': self.host.id, 'partner_ids': partners})
        self.assertEqual(self.hours(), [])
        self.assertEqual(self.hours(date(2026, 5, 5)), [3, 4, 5])

    def test_notice_window_step(self):
        self.kind.min_notice = 28 * 60  # until Monday 4:00
        self.assertEqual(self.hours(), [4, 5])
        self.kind.write({'min_notice': 0, 'slot_step': 30})
        self.assertEqual(self.hours(), [3, 3.5, 4, 4.5, 5])
        self.kind.write({'window_type': 'range', 'window_from': '2026-05-05', 'window_to': '2026-05-05'})
        self.assertEqual(self.hours(), [])
        self.assertTrue(self.hours(date(2026, 5, 5)))

    def test_buffers(self):
        self.kind.buffer_after = 15
        self.book(4)
        self.assertEqual(self.hours(), [])  # 3:00 needs free time until 4:15, 5:00 starts in the buffer
        self.kind.buffer_after = 0
        self.assertEqual(self.hours(), [3, 5])

    def test_limits(self):
        self.kind.limit_day = 1
        self.book(3)
        self.assertEqual(self.hours(), [])
        self.assertEqual(self.hours(date(2026, 5, 5)), [3, 4, 5])
        self.kind.write({'limit_day': 0, 'limit_week': 1})
        self.assertEqual(self.hours(date(2026, 5, 8)), [])
        self.assertEqual(self.hours(date(2026, 5, 11)), [3, 4, 5])

    def test_next_free(self):
        self.assertEqual(self.kind._next_free_slot(datetime(2026, 5, 9)), datetime(2026, 5, 11, 3))

    # ---------------------------------------------------------------- life of a booking
    def test_book_makes_meeting_and_mails(self):
        booking = self.book(3, tz='Asia/Dhaka')
        self.assertEqual(booking.state, 'confirmed')
        event = booking.calendar_event_id
        self.assertEqual((event.start, event.user_id), (booking.start, self.host))
        self.assertEqual(event.partner_ids, self.host.partner_id | booking.partner_id)
        self.assertTrue(booking.location)
        mails = self.env['mail.mail'].search([('model', '=', 'bk.booking'), ('res_id', '=', booking.id)])
        self.assertEqual(len(mails), 2)
        guest_mail = mails.filtered(lambda m: m.email_to == 'guest@example.com')
        host_mail = mails - guest_mail
        self.assertEqual(len(guest_mail), 1)
        self.assertIn('host@example.com', host_mail.email_to)
        self.assertNotIn('guest@example.com', host_mail.email_to)
        self.assertFalse(mails.recipient_ids)
        self.assertIn('/book/my/', guest_mail.body_html)
        self.assertNotIn('/book/my/', host_mail.body_html)
        self.assertIn('09:00 (Asia/Dhaka)', guest_mail.body_html)
        self.assertEqual(guest_mail.attachment_ids.name, 'booking.ics')
        with self.assertRaises(UserError):
            self.book(3, email='second@example.com')

    def test_not_offered_times_are_refused(self):
        for hour in (2, 3.5, 12):
            with self.assertRaises(UserError):
                self.book(hour)
        with self.assertRaises(UserError):
            self.Booking._book(self.kind, datetime(2026, 5, 4, 3), 15, {'name': 'G', 'email': 'g@example.com'})

    def test_confirmation(self):
        self.kind.requires_confirmation = True
        booking = self.book(3)
        self.assertEqual(booking.state, 'pending')
        self.assertFalse(booking.calendar_event_id)
        self.assertEqual(self.hours(), [4, 5])  # kept while waiting
        booking.with_user(self.host).action_confirm()
        self.assertTrue(booking.calendar_event_id)
        second = self.book(4)
        second.with_user(self.host).action_reject()
        self.assertEqual(second.state, 'rejected')
        self.assertEqual(self.hours(), [4, 5])

    def test_move_and_cancel(self):
        booking = self.book(3)
        booking._move(datetime(2026, 5, 4, 5))
        self.assertEqual(booking.calendar_event_id.start, datetime(2026, 5, 4, 5))
        self.assertEqual(self.hours(), [3, 4])
        event = booking.calendar_event_id
        booking._cancel(reason='Ill')
        self.assertFalse(event.exists())
        self.assertEqual(self.hours(), [3, 4, 5])
        with self.assertRaises(UserError):
            booking._move(datetime(2026, 5, 4, 4))

    def test_calendar_drives_booking(self):
        booking = self.book(3)
        booking.calendar_event_id.with_user(self.host).write(
            {'start': datetime(2026, 5, 4, 10), 'stop': datetime(2026, 5, 4, 11)})
        self.assertEqual(booking.start, datetime(2026, 5, 4, 10))
        booking.calendar_event_id.with_user(self.host).unlink()
        self.assertEqual(booking.state, 'cancelled')
        archived = self.book(4)
        archived.calendar_event_id.with_user(self.host).active = False
        self.assertEqual(archived.state, 'cancelled')

    def test_seats(self):
        self.kind.seats = 2
        first, second = self.book(3), self.book(3, email='second@example.com')
        self.assertEqual(first.calendar_event_id, second.calendar_event_id)
        self.assertEqual(len(first.calendar_event_id.partner_ids), 3)
        with self.assertRaises(UserError):
            self.book(3, email='third@example.com')
        first._cancel()
        self.assertTrue(second.calendar_event_id.exists())
        self.assertNotIn(first.partner_id, second.calendar_event_id.partner_ids)
        self.assertEqual(self.hours(), [3, 4, 5])
        with self.assertRaises(UserError):  # same guest twice on one time
            self.book(3, email='second@example.com')

    def test_questions_and_guest_limit(self):
        self.kind.question_ids = [(0, 0, {'name': 'Size', 'kind': 'choice', 'options': 'S, M', 'required': True})]
        key = str(self.kind.question_ids.id)
        for answers in ({}, {key: 'XL'}):
            with self.assertRaises(UserError):
                self.book(3, answers=answers)
        booking = self.book(3, answers={key: 'M'})
        self.assertEqual(booking.answers_text, 'Size: M')
        self.kind.limit_guest = 1
        with self.assertRaises(UserError):
            self.book(4, answers={key: 'M'})
        with self.assertRaises(UserError):
            self.book(4, email='not an email', answers={key: 'M'})

    def test_no_show(self):
        booking = self.book(3)
        with self.assertRaises(UserError):
            booking.action_no_show()
        with freeze_time('2026-05-04 03:30:00'):
            booking.action_no_show()
        self.assertTrue(booking.no_show)

    # ---------------------------------------------------------------- settings, rights, webhooks
    def test_first_page(self):
        action = self.env['bk.profile'].with_user(self.other).action_open_mine()
        page = self.env['bk.profile'].browse(action['res_id'])
        self.assertEqual(page.user_id, self.other)
        self.assertTrue(page.schedule_id.line_ids)
        self.assertEqual(page.event_type_ids.slug, '30-minute-meeting')

    def test_hosts_are_separate(self):
        booking = self.book(3)
        with self.assertRaises(AccessError):
            booking.with_user(self.other).read(['guest_email'])
        with self.assertRaises(AccessError):
            self.kind.with_user(self.other).write({'name': 'X'})
        with self.assertRaises(AccessError):
            self.env['bk.webhook'].with_user(self.host).create({'name': 'x', 'url': 'https://example.com'})

    def test_checks(self):
        with self.assertRaises(ValidationError):
            self.page.slug = 'No Spaces'
        with self.assertRaises(ValidationError):
            self.kind.redirect_url = 'javascript:alert(1)'
        with self.assertRaises(ValidationError):
            self.kind.write({'seats': 2, 'extra_durations': '15'})

    def test_webhook(self):
        hook = self.env['bk.webhook'].create({'name': 'T', 'url': 'https://example.com/hook', 'secret': 's3'})
        self.book(3)
        call = hook.call_ids
        self.assertEqual(call.topic, 'confirmed')
        with patch('odoo.addons.booking_modern.models.bk_webhook.requests.post') as post:
            post.return_value.status_code = 500
            call._send()
            self.assertEqual((call.state, call.tries), ('waiting', 1))
            post.return_value.status_code = 204
            call._send()
        self.assertEqual(call.state, 'done')
        sent = post.call_args.kwargs
        self.assertEqual(sent['headers']['X-Booking-Signature'], hmac.new(b's3', sent['data'], hashlib.sha256).hexdigest())
