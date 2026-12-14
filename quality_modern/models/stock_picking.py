from odoo import api, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    qm_check_ids = fields.One2many('qm.check', 'picking_id', string='Quality Checks')
    qm_check_todo = fields.Boolean(compute='_compute_qm_counts')
    qm_check_count = fields.Integer(compute='_compute_qm_counts')
    qm_alert_count = fields.Integer(compute='_compute_qm_counts')
    qm_inspection_count = fields.Integer(compute='_compute_qm_counts')

    def _compute_qm_counts(self):
        alerts = dict(self.env['qm.alert']._read_group([('picking_id', 'in', self.ids)], ['picking_id'], ['__count']))
        inspections = dict(self.env['qm.inspection']._read_group(
            [('picking_id', 'in', self.ids)], ['picking_id'], ['__count']))
        fabrics = dict(self.env['qm.fabric.inspection']._read_group(
            [('picking_id', 'in', self.ids)], ['picking_id'], ['__count']))
        for picking in self:
            picking.qm_check_count = len(picking.qm_check_ids)
            picking.qm_check_todo = any(check.quality_state == 'none' for check in picking.qm_check_ids)
            picking.qm_alert_count = alerts.get(picking, 0)
            picking.qm_inspection_count = inspections.get(picking, 0) + fabrics.get(picking, 0)

    def _qm_create_checks(self):
        """One check per applicable control point and product. Never blocks Odoo's flow."""
        vals_list = []
        for picking in self.filtered(lambda p: p.picking_type_id and p.state not in ('done', 'cancel')):
            points = self.env['qm.point'].sudo()._for_operation(picking.picking_type_id, picking.company_id)
            if not points:
                continue
            existing = {(check.point_id.id, check.product_id.id) for check in picking.qm_check_ids}
            for product in picking.move_ids.product_id:
                for point in points:
                    if (point.id, product.id) in existing or not point._applies_to(product):
                        continue
                    if not point._should_check():
                        continue
                    existing.add((point.id, product.id))
                    vals_list.append({
                        'point_id': point.id,
                        'picking_id': picking.id,
                        'product_id': product.id,
                        'company_id': picking.company_id.id,
                        'partner_id': picking.partner_id.id,
                    })
        if vals_list:
            self.env['qm.check'].sudo().create(vals_list)

    def button_validate(self):
        blocking = self.qm_check_ids.filtered(
            lambda c: c.point_id.block_validation and c.quality_state != 'pass')
        if blocking:
            raise UserError(self.env._(
                'Quality checks still to pass before validating:\n%s',
                '\n'.join('• %s (%s)' % (check.display_name, check.picking_id.name) for check in blocking)))
        return super().button_validate()

    def action_qm_checks(self):
        self.ensure_one()
        self._qm_create_checks()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_check_window')
        action['domain'] = [('picking_id', '=', self.id)]
        action['context'] = {'default_picking_id': self.id, 'default_partner_id': self.partner_id.id}
        return action

    def action_qm_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('picking_id', '=', self.id)]
        action['context'] = {'default_picking_id': self.id, 'default_partner_id': self.partner_id.id}
        return action

    def action_qm_inspections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_inspection_window')
        action['domain'] = [('picking_id', '=', self.id)]
        action['context'] = {
            'default_picking_id': self.id,
            'default_partner_id': self.partner_id.id,
            'default_inspection_type': 'incoming' if self.picking_type_code == 'incoming' else 'final',
        }
        return action


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_confirm(self, merge=True, merge_into=False, create_proc=True):
        moves = super()._action_confirm(merge=merge, merge_into=merge_into, create_proc=create_proc)
        moves.picking_id._qm_create_checks()
        return moves


class StockScrap(models.Model):
    _inherit = 'stock.scrap'

    qm_alert_id = fields.Many2one('qm.alert', string='Quality Alert', index='btree_not_null', copy=False)
