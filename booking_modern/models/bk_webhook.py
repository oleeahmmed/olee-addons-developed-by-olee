import hashlib
import hmac
import json
import logging
from datetime import timedelta

import requests

from odoo import api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

TOPICS = [('requested', 'Requested'), ('confirmed', 'Confirmed'), ('rescheduled', 'Rescheduled'),
          ('cancelled', 'Cancelled'), ('rejected', 'Declined'), ('no_show', 'No-show')]
MAX_TRIES = 5


class BkWebhook(models.Model):
    """Managers only: the server calls these addresses."""
    _name = 'bk.webhook'
    _description = 'Booking webhook'

    name = fields.Char(required=True)
    url = fields.Char('Address', required=True)
    secret = fields.Char(help="Each call carries X-Booking-Signature: the SHA-256 HMAC of the body with this secret.")
    active = fields.Boolean(default=True)
    event_type_id = fields.Many2one('bk.event.type', 'Only for', ondelete='cascade', help="Empty: every meeting type.")
    on_requested = fields.Boolean('Requested', default=True)
    on_confirmed = fields.Boolean('Confirmed', default=True)
    on_rescheduled = fields.Boolean('Rescheduled', default=True)
    on_cancelled = fields.Boolean('Cancelled', default=True)
    on_rejected = fields.Boolean('Declined', default=True)
    on_no_show = fields.Boolean('No-show')
    call_ids = fields.One2many('bk.webhook.call', 'webhook_id', 'Calls')

    @api.constrains('url')
    def _check_url(self):
        for hook in self:
            if not hook.url.startswith(('https://', 'http://')):
                raise ValidationError(self.env._("The address must start with https:// or http://"))

    @api.model
    def _queue(self, booking, topic):
        hooks = self.sudo().search([(f'on_{topic}', '=', True), '|', ('event_type_id', '=', False),
                                    ('event_type_id', '=', booking.event_type_id.id)])
        if hooks:
            body = json.dumps({
                'event': f'booking.{topic}',
                'sent_at': fields.Datetime.now().isoformat() + 'Z',
                'booking': booking._webhook_values(),
            }, ensure_ascii=False)
            self.env['bk.webhook.call'].sudo().create([
                {'webhook_id': hook.id, 'booking_id': booking.id, 'topic': topic, 'body': body} for hook in hooks])
            self.env.ref('booking_modern.cron_webhook_calls').sudo()._trigger()


class BkWebhookCall(models.Model):
    _name = 'bk.webhook.call'
    _description = 'Booking webhook call'
    _order = 'id desc'

    webhook_id = fields.Many2one('bk.webhook', required=True, ondelete='cascade', index=True)
    booking_id = fields.Many2one('bk.booking', ondelete='cascade', index=True)
    topic = fields.Selection(TOPICS, required=True)
    body = fields.Text(required=True)
    state = fields.Selection([('waiting', 'Waiting'), ('done', 'Delivered'), ('failed', 'Failed')],
                             default='waiting', required=True, index=True)
    tries = fields.Integer()
    next_try = fields.Datetime(default=fields.Datetime.now)
    result = fields.Char()

    def _send(self):
        self.ensure_one()
        body = self.body.encode()
        headers = {'Content-Type': 'application/json', 'X-Booking-Event': f'booking.{self.topic}'}
        if self.webhook_id.secret:
            headers['X-Booking-Signature'] = hmac.new(
                self.webhook_id.secret.encode(), body, hashlib.sha256).hexdigest()
        try:
            answer = requests.post(self.webhook_id.url, data=body, headers=headers, timeout=10, allow_redirects=False)
            ok, result = 200 <= answer.status_code < 300, f'HTTP {answer.status_code}'
        except requests.RequestException as error:
            ok, result = False, type(error).__name__
        tries = self.tries + 1
        self.write({
            'tries': tries, 'result': result,
            'state': 'done' if ok else 'failed' if tries >= MAX_TRIES else 'waiting',
            'next_try': fields.Datetime.now() + timedelta(minutes=5 * 3 ** (tries - 1)),
        })

    def action_retry(self):
        self.write({'state': 'waiting', 'tries': 0, 'next_try': fields.Datetime.now()})
        self.env.ref('booking_modern.cron_webhook_calls').sudo()._trigger()

    @api.model
    def _cron_send(self):
        calls = self.search([('state', '=', 'waiting'), ('next_try', '<=', fields.Datetime.now()),
                             ('webhook_id.active', '=', True)], order='id', limit=50)
        self.env['ir.cron']._commit_progress(remaining=len(calls))
        for call in calls:
            call._send()
            self.env['ir.cron']._commit_progress(1)

    @api.autovacuum
    def _gc_calls(self):
        self.search([('state', '!=', 'waiting'), ('create_date', '<', fields.Datetime.now() - timedelta(days=30))],
                    limit=10000).unlink()
