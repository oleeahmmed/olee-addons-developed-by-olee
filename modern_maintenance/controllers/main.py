from odoo import http
from odoo.http import request


class ModernMaintenanceScan(http.Controller):

    @http.route('/mx/m/<int:machine_id>', type='http', auth='user')
    def scan_machine(self, machine_id, **kw):
        """The QR sticker on a machine: open the Machine Desk with that machine's sheet."""
        return request.redirect('/odoo/maintenance-desk?machine=%d' % machine_id)
