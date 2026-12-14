from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    qm_alert_count = fields.Integer(compute='_compute_qm_alert_count', string='Quality Alerts')

    def _compute_qm_alert_count(self):
        counts = dict(self.env['qm.alert']._read_group(
            [('product_id.product_tmpl_id', 'in', self.ids), ('done', '=', False)],
            ['product_id'], ['__count']))
        for template in self:
            template.qm_alert_count = sum(n for product, n in counts.items() if product.product_tmpl_id == template)

    def action_qm_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('product_id.product_tmpl_id', '=', self.id)]
        action['context'] = {'default_product_id': self.product_variant_id.id}
        return action
