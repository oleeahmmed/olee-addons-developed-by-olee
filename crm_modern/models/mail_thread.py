from odoo import models
from odoo.exceptions import UserError
from odoo.tools import plaintext2html


class MailThread(models.AbstractModel):
    _inherit = 'mail.thread'

    def crm_modern_post(self, body, kind='note'):
        """Post a plain-text message or internal note on a CRM thread."""
        self.ensure_one()
        body = (body or '').strip()
        if not body:
            raise UserError(self.env._("Write something first."))
        message = self.message_post(
            body=plaintext2html(body),
            message_type='comment',
            subtype_xmlid='mail.mt_comment' if kind == 'message' else 'mail.mt_note',
        )
        return message.id
