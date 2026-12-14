from odoo import fields, models
from odoo.exceptions import UserError


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    qm_check_ids = fields.One2many('qm.check', 'production_id', string='Quality Checks')
    qm_check_todo = fields.Boolean(compute='_compute_qm_counts')
    qm_check_count = fields.Integer(compute='_compute_qm_counts')
    qm_alert_count = fields.Integer(compute='_compute_qm_counts')
    qm_inspection_count = fields.Integer(compute='_compute_qm_counts')

    def _compute_qm_counts(self):
        alerts = dict(self.env['qm.alert']._read_group(
            [('production_id', 'in', self.ids)], ['production_id'], ['__count']))
        inspections = dict(self.env['qm.inspection']._read_group(
            [('production_id', 'in', self.ids)], ['production_id'], ['__count']))
        for production in self:
            production.qm_check_count = len(production.qm_check_ids)
            production.qm_check_todo = any(c.quality_state == 'none' for c in production.qm_check_ids)
            production.qm_alert_count = alerts.get(production, 0)
            production.qm_inspection_count = inspections.get(production, 0)

    def _qm_create_checks(self):
        vals_list = []
        for production in self.filtered(lambda p: p.picking_type_id and p.state not in ('done', 'cancel')):
            points = self.env['qm.point'].sudo()._for_operation(production.picking_type_id, production.company_id)
            existing = set(production.qm_check_ids.point_id.ids)
            for point in points:
                if point.id in existing or not point._applies_to(production.product_id) or not point._should_check():
                    continue
                vals_list.append({
                    'point_id': point.id,
                    'production_id': production.id,
                    'product_id': production.product_id.id,
                    'company_id': production.company_id.id,
                })
        if vals_list:
            self.env['qm.check'].sudo().create(vals_list)

    def action_confirm(self):
        res = super().action_confirm()
        self._qm_create_checks()
        return res

    def button_mark_done(self):
        blocking = self.qm_check_ids.filtered(
            lambda c: c.point_id.block_validation and c.quality_state != 'pass')
        if blocking:
            raise UserError(self.env._(
                'Quality checks still to pass before closing:\n%s',
                '\n'.join('• %s (%s)' % (check.display_name, check.production_id.name) for check in blocking)))
        return super().button_mark_done()

    def action_qm_checks(self):
        self.ensure_one()
        self._qm_create_checks()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_check_window')
        action['domain'] = [('production_id', '=', self.id)]
        action['context'] = {'default_production_id': self.id, 'default_product_id': self.product_id.id}
        return action

    def action_qm_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('production_id', '=', self.id)]
        action['context'] = {'default_production_id': self.id, 'default_product_id': self.product_id.id}
        return action

    def action_qm_inspections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_inspection_window')
        action['domain'] = [('production_id', '=', self.id)]
        action['context'] = {
            'default_production_id': self.id,
            'default_product_id': self.product_id.id,
            'default_lot_size': int(self.product_qty),
            'default_inspection_type': 'inline',
        }
        return action
