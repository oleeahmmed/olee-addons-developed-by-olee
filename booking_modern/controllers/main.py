import json
from datetime import datetime, timedelta

import pytz
from werkzeug.exceptions import NotFound

from odoo import fields, http
from odoo.exceptions import UserError
from odoo.http import request

from ..models.bk_schedule import local_to_utc, utc_to_local

MAX_DAYS = 42


def iso(when):
    return when.isoformat() + 'Z'


class BookingPage(http.Controller):
    """Public pages. Everything runs in sudo, so each route only returns what a guest may see:
    the host's shown name, the meeting types and free times, and one booking by its private token."""

    # ------------------------------------------------------------------ lookups
    def _page(self, host):
        page = request.env['bk.profile'].sudo().search([('slug', '=', host)], limit=1)
        if not page:
            raise NotFound()
        return page

    def _kind(self, host, slug):
        kind = request.env['bk.event.type'].sudo().search(
            [('profile_id', '=', self._page(host).id), ('slug', '=', slug)], limit=1)
        if not kind:
            raise NotFound()
        return kind

    def _booking(self, token):
        booking = request.env['bk.booking'].sudo().search([('access_token', '=', token)], limit=1) if token else None
        if not booking:
            raise NotFound()
        return booking

    def _render(self, template, page, **values):
        return request.render(f'booking_modern.{template}', {
            'page': page, 'embed': request.params.get('embed') == '1', **values,
        }, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'same-origin'})

    def _labels(self):
        """Texts used by booker.js, translated on the server."""
        _ = request.env._
        return {
            'morning': _("Morning"), 'afternoon': _("Afternoon"), 'evening': _("Evening"),
            'none_day': _("Nothing free on this day."), 'none_week': _("Nothing free this week."),
            'next_free': _("Go to the next free day"), 'none_ahead': _("No free time in the coming weeks."),
            'seats': _("%s left"), 'free': _("%s free"), 'minutes': _("min"), 'error': _("Something went wrong. Please try again."),
        }

    def _booker(self, kind, booking=None):
        return self._render(
            'public_booker', kind.profile_id, kind=kind, moving=booking,
            config=json.dumps({
                'host': kind.profile_id.slug, 'type': kind.slug,
                'duration': booking.duration if booking else kind.duration,
                'showSeats': kind.seats > 1 and kind.show_seats,
                'token': booking.sudo().access_token if booking else False,
                'lang': (request.env.lang or 'en_US').replace('_', '-').split('@')[0],
                'labels': self._labels(),
            }))

    # ------------------------------------------------------------------ pages
    @http.route('/book/<string:host>', type='http', auth='public', sitemap=False)
    def host_page(self, host, **kw):
        page = self._page(host)
        return self._render('public_host', page, kinds=page.event_type_ids.filtered(lambda k: not k.hidden))

    @http.route('/book/<string:host>/<string:slug>', type='http', auth='public', sitemap=False)
    def booker_page(self, host, slug, **kw):
        return self._booker(self._kind(host, slug))

    @http.route('/book/my/<string:token>', type='http', auth='public', sitemap=False)
    def my_booking(self, token, **kw):
        booking = self._booking(token)
        return self._render('public_booking', booking.event_type_id.profile_id, booking=booking,
                            kind=booking.event_type_id, when=booking._when(), error=kw.get('error'))

    @http.route('/book/my/<string:token>/move', type='http', auth='public', sitemap=False)
    def move_booking(self, token, **kw):
        booking = self._booking(token)
        if not booking._guest_can('reschedule'):
            return request.redirect(f'/book/my/{token}')
        return self._booker(booking.event_type_id, booking)

    @http.route('/book/my/<string:token>/ics', type='http', auth='public', sitemap=False)
    def booking_ics(self, token, **kw):
        return request.make_response(self._booking(token)._ics(), [
            ('Content-Type', 'text/calendar; charset=utf-8'),
            ('Content-Disposition', 'attachment; filename="booking.ics"')])

    # ------------------------------------------------------------------ data
    # JSON routes: no session is used, so they also work inside an iframe of another website.
    @http.route('/book/slots', type='jsonrpc', auth='public')
    def slots(self, host, type, day, tz, duration=None, days=7, token=None):
        """Free times of `days` days from `day` (YYYY-MM-DD) as seen in the guest's timezone."""
        kind = self._kind(host, type)
        moving = self._booking(token) if token else None
        zone = pytz.timezone(tz) if tz in pytz.all_timezones_set else pytz.utc
        try:
            first = datetime.strptime(str(day), '%Y-%m-%d').date()
            days = min(max(int(days), 1), MAX_DAYS)
            duration = moving.duration if moving else int(duration or kind.duration)
            start, stop = local_to_utc(zone, first, 0), local_to_utc(zone, first + timedelta(days=days), 0)
        except (ValueError, OverflowError):
            raise NotFound()
        if not moving and duration not in kind._durations():
            raise NotFound()
        slots = kind._free_slots(start, stop, duration, moving)
        result = {'slots': [{'start': iso(when), 'seats': seats} for when, seats in slots], 'next': False}
        if not slots:
            following = kind._next_free_slot(max(stop, fields.Datetime.now()), duration, moving)
            if following:
                result['next'] = utc_to_local(zone, following).date().isoformat()
        return result

    @http.route('/book/submit', type='jsonrpc', auth='public')
    def submit(self, host, type, start, duration=None, token=None, guest=None):
        kind = self._kind(host, type)
        guest = guest if isinstance(guest, dict) else {}
        if guest.get('website'):  # a field people do not see: only robots fill it
            return {'error': request.env._("Something went wrong. Please try again.")}
        Booking = request.env['bk.booking'].sudo()
        try:
            when = datetime.strptime(str(start), '%Y-%m-%dT%H:%M:%SZ')
            duration = int(duration or kind.duration)
        except ValueError:
            return {'error': request.env._("Please choose a time.")}
        try:
            with request.env.cr.savepoint():
                if token:
                    booking = self._booking(token)
                    booking._move(when)
                else:
                    booking = Booking._book(kind, when, duration, guest)
        except UserError as error:
            return {'error': str(error)}
        return {'url': (not token and kind.redirect_url) or f'/book/my/{booking.access_token}',
                'external': bool(not token and kind.redirect_url)}

    @http.route('/book/my/cancel', type='jsonrpc', auth='public')
    def cancel(self, token, reason=None):
        booking = self._booking(token)
        if not booking._guest_can('cancel'):
            return {'error': request.env._("This booking can no longer be cancelled.")}
        booking._cancel(reason=str(reason or '').strip()[:1000])
        return {'url': f'/book/my/{token}'}
