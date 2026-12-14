from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # Point of Sale settings ▸ Bills & Receipts: the Modern POS bill design of the shop
    pos_pm_receipt_design = fields.Selection(related='pos_config_id.pm_receipt_design', readonly=False)
    pos_pm_invoice_paper = fields.Selection(related='pos_config_id.pm_invoice_paper', readonly=False)
    pos_pm_receipt_width = fields.Selection(related='pos_config_id.pm_receipt_width', readonly=False)
    pos_pm_invoice_title = fields.Char(related='pos_config_id.pm_invoice_title', readonly=False)
    pos_pm_invoice_terms = fields.Text(related='pos_config_id.pm_invoice_terms', readonly=False)
    pos_pm_invoice_signature = fields.Boolean(related='pos_config_id.pm_invoice_signature', readonly=False)
    pos_pm_receipt_barcode = fields.Boolean(related='pos_config_id.pm_receipt_barcode', readonly=False)
    pos_pm_auto_invoice = fields.Boolean(related='pos_config_id.pm_auto_invoice', readonly=False)

    def action_pos_config_create_new(self):
        """Settings ▸ "+ New Shop": the modern drawer (name + restaurant switch) instead of
        Odoo's bare dialog. The settings page reloads when the drawer closes."""
        action = super().action_pos_config_create_new()
        return {
            'type': 'ir.actions.client',
            'tag': 'modern_theme.drawer',
            'params': {
                'model': 'pos.config',
                'res_id': False,
                'context': action.get('context') or {},
                'reload': True,
            },
        }
