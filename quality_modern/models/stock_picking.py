from odoo import fields, models
from odoo.exceptions import UserError

from .constants import STAGE_LABELS


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    qm_inspection_ids = fields.One2many('qm.inspection', 'picking_id', string='Quality Inspections')
    qm_inspection_count = fields.Integer(compute='_compute_qm_counts')
    qm_alert_count = fields.Integer(compute='_compute_qm_counts')
    qm_result = fields.Selection(
        [('pending', 'To Inspect'), ('pass', 'Passed'), ('fail', 'Failed')], compute='_compute_qm_counts',
        string='Quality')

    def _compute_qm_counts(self):
        alerts = dict(self.env['qm.alert']._read_group([('picking_id', 'in', self.ids)], ['picking_id'], ['__count']))
        for picking in self:
            inspections = picking.qm_inspection_ids.filtered(lambda i: i.state != 'cancel')
            picking.qm_inspection_count = len(inspections)
            picking.qm_alert_count = alerts.get(picking, 0)
            done = inspections.filtered(lambda i: i.state == 'done')
            if not inspections:
                picking.qm_result = False
            elif any(i.result == 'fail' for i in done):
                picking.qm_result = 'fail'
            elif done and len(done) == len(inspections):
                picking.qm_result = 'pass'
            else:
                picking.qm_result = 'pending'

    def _qm_plan(self):
        """The quality plan of the goods moved: the sales order's plan (deliveries), or the plan
        of a manufacturing order the transfer belongs to."""
        self.ensure_one()
        plans = self.env['qm.plan']
        if 'sale_id' in self._fields and self.sale_id:
            plans = self.sale_id.qm_plan_ids
        return plans.filtered(lambda p: p.state not in ('done', 'cancel'))[:1] or plans[:1]

    def button_validate(self):
        self._qm_check_shipment()
        return super().button_validate()

    def _qm_check_shipment(self):
        """Hold a delivery until its plan's final inspection (AQL) and packing check have passed."""
        problems = []
        for picking in self.filtered(lambda p: p.picking_type_code == 'outgoing'):
            for plan in picking._qm_held_plans():
                summary = plan._stage_summary()
                missing = [STAGE_LABELS[stage] for stage in ('final', 'packing') if summary[stage]['status'] != 'pass']
                problems.append(self.env._('%(picking)s: %(plan)s still needs %(missing)s',
                                           picking=picking.name, plan=plan.display_name, missing=', '.join(missing)))
        if problems:
            raise UserError(self.env._(
                'Quality has not cleared this shipment yet:\n%s\n\nPass the inspections (or switch off '
                '"Hold Shipment Until Passed" on the quality plan).', '\n'.join('• %s' % p for p in problems)))

    def _qm_held_plans(self):
        self.ensure_one()
        if 'sale_id' not in self._fields or not self.sale_id:
            return self.env['qm.plan']
        return self.sale_id.qm_plan_ids.filtered(
            lambda p: p.block_shipment and p.state not in ('done', 'cancel') and p.shipment_status != 'cleared')

    def _action_done(self):
        result = super()._action_done()
        # a sales order fully delivered: its quality plans are shipped
        if 'sale_id' in self._fields:
            for order in self.filtered(lambda p: p.picking_type_code == 'outgoing').sale_id:
                outgoing = order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing')
                if outgoing and all(p.state in ('done', 'cancel') for p in outgoing):
                    order.qm_plan_ids.filtered(lambda p: p.state in ('approved', 'running')).write({'state': 'done'})
        return result

    def action_qm_new_inspection(self):
        """Header buttons: inspect this transfer at the stage given in the context."""
        self.ensure_one()
        stage = self.env.context.get('qm_stage') or ('incoming' if self.picking_type_code == 'incoming' else 'final')
        plan = self._qm_plan()
        context = {
            'default_stage': stage,
            'default_picking_id': self.id,
            'default_plan_id': plan.id,
        }
        return {
            'type': 'ir.actions.act_window',
            'name': STAGE_LABELS[stage],
            'res_model': 'qm.inspection',
            'views': [(False, 'form')],
            'target': 'current',
            'context': context,
        }

    def action_qm_inspections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_inspection_window')
        action['domain'] = [('picking_id', '=', self.id)]
        action['context'] = {'default_picking_id': self.id, 'default_plan_id': self._qm_plan().id}
        return action

    def action_qm_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('picking_id', '=', self.id)]
        action['context'] = {'default_picking_id': self.id, 'default_partner_id': self.partner_id.id}
        return action


class StockScrap(models.Model):
    _inherit = 'stock.scrap'

    qm_alert_id = fields.Many2one('qm.alert', string='Quality Alert', index='btree_not_null', copy=False)
