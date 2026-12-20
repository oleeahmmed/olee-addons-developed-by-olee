from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, tagged

from .test_booking import BookingCommon


@tagged('post_install', '-at_install')
class TestPublicPages(BookingCommon, HttpCase):

    def rpc(self, route, **params):
        answer = self.url_open(route, json={'jsonrpc': '2.0', 'method': 'call', 'params': params}).json()
        self.assertNotIn('error', answer, answer.get('error'))
        return answer['result']

    def test_guest_books_moves_cancels(self):
        base = {'host': self.page.slug, 'type': self.kind.slug}
        self.assertIn('Test Call', self.url_open('/book/bk-test-host').text)
        self.assertEqual(self.url_open('/book/bk-test-host/test-call').status_code, 200)
        self.assertEqual(self.url_open('/book/bk-test-host/nothing').status_code, 404)
        self.assertEqual(self.url_open('/book/my/wrong').status_code, 404)

        day = fields.Date.to_string(fields.Date.today() + timedelta(days=1))
        slots = self.rpc('/book/slots', **base, day=day, tz='Asia/Dhaka', days=14)['slots']
        guest = {'name': 'Web <b>Guest</b>', 'email': 'web@example.com', 'tz': 'Asia/Dhaka', 'answers': {}}
        self.assertTrue(self.rpc('/book/submit', **base, start=slots[0]['start'], guest={**guest, 'website': 'x'})['error'])
        url = self.rpc('/book/submit', **base, start=slots[0]['start'], guest=guest)['url']
        self.assertTrue(self.rpc('/book/submit', **base, start=slots[0]['start'], guest=guest)['error'])

        page = self.url_open(url).text
        self.assertIn('Web &lt;b&gt;Guest', page)
        self.assertIn('BEGIN:VCALENDAR', self.url_open(url + '/ics').text)
        self.assertEqual(self.url_open(url + '/move').status_code, 200)
        token = url.rsplit('/', 1)[1]
        moved = self.rpc('/book/submit', **base, start=slots[1]['start'], token=token)
        self.assertEqual(moved['url'], url)
        self.rpc('/book/my/cancel', token=token, reason='Changed plans')
        booking = self.Booking.search([('guest_email', '=', 'web@example.com')])
        self.assertEqual((booking.state, booking.reason, booking.reschedule_count), ('cancelled', 'Changed plans', 1))

    def test_hidden_type_is_not_listed(self):
        self.kind.hidden = True
        self.assertNotIn('Test Call', self.url_open('/book/bk-test-host').text)
        self.assertEqual(self.url_open('/book/bk-test-host/test-call').status_code, 200)
        self.page.active = False
        self.assertEqual(self.url_open('/book/bk-test-host/test-call').status_code, 404)
