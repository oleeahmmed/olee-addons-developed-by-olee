from odoo import models


class CalendarEvent(models.Model):
    """A meeting made by a booking: move or delete it in the calendar and the booking follows."""
    _inherit = 'calendar.event'

    def _bk_bookings(self):
        if self.env.context.get('bk_sync') or not self.ids:
            return self.env['bk.booking'].sudo()
        return self.env['bk.booking'].sudo().search(
            [('calendar_event_id', 'in', self.ids), ('state', '=', 'confirmed')])

    def write(self, vals):
        res = super().write(vals)
        if {'start', 'stop', 'duration', 'start_date', 'stop_date', 'active'} & vals.keys():
            bookings = self._bk_bookings()
            gone = bookings.filtered(lambda b: not b.calendar_event_id.active)
            gone._cancel(by_host=True)
            (bookings - gone)._follow_calendar()
        return res

    def unlink(self):
        bookings = self._bk_bookings()
        res = super().unlink()
        bookings._cancel(by_host=True)
        return res
