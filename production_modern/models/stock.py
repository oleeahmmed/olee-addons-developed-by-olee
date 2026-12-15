"""Garment store on Odoo's inventory: floors (fabric / trims store, cutting, sewing, finishing,
finished goods), fabric rolls as lots (shade, width, GSM, length, weight, 4-point result), roll
details entered on the receipt lines."""
from odoo import api, fields, models

from .constants import FLOORS, ROLL_RESULTS


class StockLocation(models.Model):
    _inherit = 'stock.location'

    gp_floor = fields.Selection(FLOORS, string='Garment Floor', index='btree_not_null',
                                help='What this location is in the garment factory')

    @api.model
    def _gp_ensure_floors(self, warehouse=None):
        """Fabric / trims stores and finished goods inside WH/Stock (store stock); cutting, sewing
        and finishing beside it (work in progress, never reserved for deliveries)."""
        warehouses = warehouse or self.env['stock.warehouse'].search([])
        result = {}
        for wh in warehouses:
            found = {}
            for code, label in FLOORS:
                location = self.search([('gp_floor', '=', code), ('warehouse_id', '=', wh.id)], limit=1)
                if not location:
                    in_stock = code in ('fabric_store', 'trims_store', 'finished')
                    location = self.create({
                        'name': label, 'gp_floor': code, 'usage': 'internal',
                        'location_id': (wh.lot_stock_id if in_stock else wh.view_location_id).id,
                        'company_id': wh.company_id.id,
                    })
                found[code] = location
            result[wh.id] = found
        return result

    @api.model
    def _gp_floor_location(self, code, company=None):
        company = company or self.env.company
        location = self.search([('gp_floor', '=', code), ('company_id', '=', company.id)], limit=1)
        if not location:
            warehouse = self.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
            if warehouse:
                location = self._gp_ensure_floors(warehouse)[warehouse.id][code]
        return location


class StockLot(models.Model):
    _inherit = 'stock.lot'

    gp_is_roll = fields.Boolean('Fabric Roll', compute='_compute_gp_is_roll', store=True)
    gp_shade = fields.Char('Shade', index='btree_not_null', help='Shade group of the roll, e.g. A, B, C')
    gp_dye_lot = fields.Char('Dye Lot / Batch')
    gp_width = fields.Float('Width (in)', digits=(16, 2))
    gp_gsm = fields.Float('Actual GSM', digits=(16, 1))
    gp_length = fields.Float('Length (yd)', digits=(16, 2), help='Ticket length of the roll')
    gp_weight = fields.Float('Weight (kg)', digits=(16, 2))
    gp_techpack_id = fields.Many2one('tp.techpack', string='For Style', index='btree_not_null')
    gp_inspection_roll_ids = fields.One2many('qm.inspection.roll', 'gp_lot_id', string='4-Point Inspections')
    gp_points_per_100 = fields.Float('Pts / 100 yd²', compute='_compute_gp_inspection', store=True, digits=(16, 2))
    gp_inspected_length = fields.Float('Inspected (yd)', compute='_compute_gp_inspection', store=True, digits=(16, 2))
    gp_result = fields.Selection(ROLL_RESULTS, string='4-Point Result', compute='_compute_gp_inspection', store=True)
    gp_used_length = fields.Float('Laid (yd)', compute='_compute_gp_used', digits=(16, 2),
                                  help='Length laid on the cutting tables')
    gp_balance_length = fields.Float('Balance (yd)', compute='_compute_gp_used', digits=(16, 2))

    @api.depends('product_id.tp_item_type')
    def _compute_gp_is_roll(self):
        for lot in self:
            lot.gp_is_roll = lot.product_id.product_tmpl_id.tp_item_type == 'fabric'

    @api.depends('gp_inspection_roll_ids.points_per_100', 'gp_inspection_roll_ids.result',
                 'gp_inspection_roll_ids.actual_length')
    def _compute_gp_inspection(self):
        for lot in self:
            roll = lot.gp_inspection_roll_ids.sorted('id')[-1:]
            lot.gp_points_per_100 = roll.points_per_100
            lot.gp_inspected_length = roll.actual_length
            lot.gp_result = roll.result or 'pending'

    def _compute_gp_used(self):
        lays = self.env['gp.cutting.lay'].search([('lot_id', 'in', self.ids), ('cutting_id.state', '!=', 'cancel')])
        used = {}
        for lay in lays:
            used[lay.lot_id.id] = used.get(lay.lot_id.id, 0.0) + lay.used_length + lay.end_bit
        for lot in self:
            lot.gp_used_length = used.get(lot.id, 0.0)
            lot.gp_balance_length = (lot.gp_inspected_length or lot.gp_length) - lot.gp_used_length


class StockMove(models.Model):
    _inherit = 'stock.move'

    gp_is_fabric = fields.Boolean('Fabric', compute='_compute_gp_is_fabric')

    @api.depends('product_id')
    def _compute_gp_is_fabric(self):
        for move in self:
            move.gp_is_fabric = move.product_id.product_tmpl_id.tp_item_type == 'fabric'


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    gp_shade = fields.Char('Shade')
    gp_dye_lot = fields.Char('Dye Lot')
    gp_width = fields.Float('Width (in)', digits=(16, 2))
    gp_gsm = fields.Float('GSM', digits=(16, 1))
    gp_length = fields.Float('Length (yd)', digits=(16, 2))
    gp_weight = fields.Float('Weight (kg)', digits=(16, 2))
    gp_is_fabric = fields.Boolean(compute='_compute_gp_is_fabric')

    @api.depends('product_id')
    def _compute_gp_is_fabric(self):
        for line in self:
            line.gp_is_fabric = line.product_id.product_tmpl_id.tp_item_type == 'fabric'

    def _gp_roll_values(self):
        self.ensure_one()
        vals = {key: self[f'gp_{key}'] for key in ('shade', 'dye_lot', 'width', 'gsm', 'length', 'weight')
                if self[f'gp_{key}']}
        vals = {f'gp_{key}': value for key, value in vals.items()}
        style = self.move_id.purchase_line_id.order_id.tp_techpack_ids[:1] if self.move_id.purchase_line_id else False
        if style:
            vals['gp_techpack_id'] = style.id
        return vals

    def _action_done(self):
        result = super()._action_done()
        for line in self.exists().filtered(lambda l: l.lot_id and l.gp_is_fabric):
            vals = line._gp_roll_values()
            if vals:
                line.lot_id.write(vals)
        return result


class QmInspectionRoll(models.Model):
    _inherit = 'qm.inspection.roll'

    gp_lot_id = fields.Many2one('stock.lot', string='Roll (Lot)', index='btree_not_null',
                                compute='_compute_gp_lot_id', store=True, readonly=False)

    @api.depends('roll_no', 'inspection_id.picking_id')
    def _compute_gp_lot_id(self):
        for roll in self:
            if roll.gp_lot_id or not roll.roll_no:
                continue
            picking = roll.inspection_id.picking_id
            lots = picking.move_line_ids.lot_id if picking else self.env['stock.lot']
            lot = lots.filtered(lambda l: l.name == roll.roll_no)[:1]
            if not lot:
                lot = self.env['stock.lot'].search([('name', '=', roll.roll_no), ('gp_is_roll', '=', True)], limit=1)
            roll.gp_lot_id = lot
