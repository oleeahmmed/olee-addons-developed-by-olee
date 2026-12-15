"""Production floor ↔ tech pack, bookings and buyer orders."""
from odoo import fields, models

from .constants import WIP_FLOORS


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    gp_cutting_ids = fields.One2many('gp.cutting', 'techpack_id', string='Cutting Orders')
    gp_cutting_count = fields.Integer(compute='_compute_gp_counts')
    gp_cut_qty = fields.Integer('Cut Qty', compute='_compute_gp_counts')
    gp_line_plan_ids = fields.One2many('gp.line.plan', 'techpack_id', string='Line Plan')
    gp_sewn_qty = fields.Integer('Sewn Qty', compute='_compute_gp_counts',
                                 help="Line output of the style: bundles scanned out plus written hourly output.")

    def _compute_gp_counts(self):
        sewn = dict(self.env['gp.sewing.board']._read_group(
            [('techpack_id', 'in', self.ids)], ['techpack_id'], ['output_qty:sum']))
        for tp in self:
            tp.gp_sewn_qty = sewn.get(tp, 0)
            cuttings = tp.gp_cutting_ids.filtered(lambda c: c.state != 'cancel')
            tp.gp_cutting_count = len(cuttings)
            tp.gp_cut_qty = sum(cuttings.filtered(lambda c: c.state in ('cut', 'bundled', 'done')).mapped('cut_qty'))

    def action_gp_view_cuttings(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Cutting · %s', self.style_no),
            'res_model': 'gp.cutting', 'views': [[False, 'list'], [False, 'form']],
            'domain': [('techpack_id', '=', self.id)], 'context': {'default_techpack_id': self.id},
        }

    def action_gp_view_boards(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Sewing · %s', self.style_no),
            'res_model': 'gp.sewing.board', 'views': [[False, 'list'], [False, 'form']],
            'domain': [('techpack_id', '=', self.id)], 'context': {'default_techpack_id': self.id},
        }


class TpBomLine(models.Model):
    _inherit = 'tp.bom.line'

    def _tp_material_vals(self):
        """Fabric is tracked by lot: one lot per roll."""
        vals = super()._tp_material_vals()
        if self.category == 'fabric':
            vals['tracking'] = 'lot'
        return vals


class TpBookingLine(models.Model):
    _inherit = 'tp.booking.line'

    def _issued_quantities(self):
        """Issued = sent by store requisition to a floor (net of returns) + consumed by the
        style's manufacturing orders straight from the store."""
        result = {}
        techpacks = self.techpack_id
        if not techpacks:
            return result
        Move = self.env['stock.move'].sudo()
        products = self.product_id.ids
        for move in Move.search([('gp_requisition_line_id.requisition_id.techpack_id', 'in', techpacks.ids),
                                 ('product_id', 'in', products), ('state', '=', 'done')]):
            key = (move.gp_requisition_line_id.requisition_id.techpack_id.id, move.product_id.id)
            result[key] = result.get(key, 0.0) + move.product_qty
        for move in Move.search([('origin_returned_move_id.gp_requisition_line_id.requisition_id.techpack_id', 'in',
                                  techpacks.ids), ('product_id', 'in', products), ('state', '=', 'done')]):
            key = (move.origin_returned_move_id.gp_requisition_line_id.requisition_id.techpack_id.id,
                   move.product_id.id)
            result[key] = result.get(key, 0.0) - move.product_qty
        styled = techpacks.filtered('product_tmpl_id')
        if styled:
            by_template = {tp.product_tmpl_id.id: tp.id for tp in styled}
            for move in Move.search([
                    ('raw_material_production_id.product_id.product_tmpl_id', 'in', styled.product_tmpl_id.ids),
                    ('product_id', 'in', products), ('state', '=', 'done'),
                    ('location_id.gp_floor', 'not in', list(WIP_FLOORS))]):
                tp_id = by_template.get(move.raw_material_production_id.product_id.product_tmpl_id.id)
                key = (tp_id, move.product_id.id)
                result[key] = result.get(key, 0.0) + move.product_qty
        return result


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    gp_cut_qty = fields.Integer('Cut', compute='_compute_gp_cut_qty')
    gp_sewn_qty = fields.Integer('Sewn', compute='_compute_gp_cut_qty')

    def _compute_gp_cut_qty(self):
        data = dict(self.env['gp.cutting']._read_group(
            [('sale_order_id', 'in', self.ids), ('state', 'in', ('cut', 'bundled', 'done'))],
            ['sale_order_id'], ['cut_qty:sum']))
        sewn = dict(self.env['gp.sewing.board']._read_group(
            [('sale_order_id', 'in', self.ids)], ['sale_order_id'], ['output_qty:sum']))
        for order in self:
            order.gp_cut_qty = data.get(order, 0)
            order.gp_sewn_qty = sewn.get(order, 0)
