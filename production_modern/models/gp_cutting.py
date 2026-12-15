"""Cutting: one cutting order per style × colour: marker (length, width, efficiency), size ratio,
lay (roll by roll: shade, plies, fabric used, end bits), cut quantity per size, actual fabric
consumption against the tech pack, and the bundles (one shade, one size, numbered pieces)."""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .constants import BUNDLE_STATES, CUTTING_STATES, DEFAULT_BUNDLE_SIZE, LAY_END_ALLOWANCE, SECTIONS


class GpCutting(models.Model):
    _name = 'gp.cutting'
    _description = 'Cutting Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char('Cutting No.', required=True, copy=False, readonly=True, default='New', index=True)
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    state = fields.Selection(CUTTING_STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    techpack_id = fields.Many2one('tp.techpack', string='Style', required=True, index=True, tracking=True,
                                  domain="[('state', 'not in', ('superseded', 'cancel'))]")
    style_no = fields.Char(related='techpack_id.style_no', store=True, string='Style No.')
    buyer_id = fields.Many2one(related='techpack_id.partner_id', store=True, string='Buyer')
    company_id = fields.Many2one(related='techpack_id.company_id', store=True, index=True)
    colorway_id = fields.Many2one('tp.colorway', string='Colour', domain="[('techpack_id', '=', techpack_id)]",
                                  tracking=True)
    sale_order_id = fields.Many2one('sale.order', string='Buyer Order', index='btree_not_null',
                                    domain="[('techpack_ids', 'in', techpack_id)]")
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', index='btree_not_null')
    table_no = fields.Char('Table No.')
    master_id = fields.Many2one('hr.employee', string='Cutting Master')
    marker_no = fields.Char('Marker No.')
    marker_length = fields.Float('Marker Length (yd)', digits=(16, 3), tracking=True)
    marker_width = fields.Float('Marker Width (in)', digits=(16, 2))
    marker_efficiency = fields.Float('Marker Efficiency %', digits=(16, 1))
    ratio_ids = fields.One2many('gp.cutting.ratio', 'cutting_id', string='Size Ratio', copy=True)
    lay_ids = fields.One2many('gp.cutting.lay', 'cutting_id', string='Lay', copy=False)
    bundle_ids = fields.One2many('gp.bundle', 'cutting_id', string='Bundles', copy=False)
    bundle_size = fields.Integer('Pcs per Bundle', default=DEFAULT_BUNDLE_SIZE)
    pcs_per_ply = fields.Integer('Pcs / Ply', compute='_compute_quantities', store=True)
    total_plies = fields.Integer('Plies', compute='_compute_quantities', store=True)
    cut_qty = fields.Integer('Cut Qty (pcs)', compute='_compute_quantities', store=True)
    reject_qty = fields.Integer('Cutting Rejects')
    ok_qty = fields.Integer('Good Pieces', compute='_compute_quantities', store=True)
    fabric_used = fields.Float('Fabric Laid (yd)', compute='_compute_quantities', store=True, digits=(16, 2))
    fabric_used_kg = fields.Float('Fabric Laid (kg)', compute='_compute_quantities', store=True, digits=(16, 2))
    end_bits = fields.Float('End Bits (yd)', compute='_compute_quantities', store=True, digits=(16, 2))
    cons_dz_actual = fields.Float('Actual Cons. / dz (kg)', compute='_compute_quantities', store=True, digits=(16, 3))
    cons_dz_costed = fields.Float('Costed Cons. / dz (kg)', compute='_compute_cons_costed', digits=(16, 3),
                                  help='Body fabric of the tech pack, with wastage')
    cons_variance = fields.Float('Cons. Variance %', compute='_compute_cons_costed', digits=(16, 1))
    bundle_count = fields.Integer(compute='_compute_bundle_count')
    size_summary = fields.Char('Cut by Size', compute='_compute_quantities', store=True)
    note = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('gp.cutting') or 'New'
        return super().create(vals_list)

    @api.depends('ratio_ids.ratio', 'ratio_ids.size_id', 'lay_ids.plies', 'lay_ids.used_length', 'lay_ids.used_kg',
                 'lay_ids.end_bit', 'reject_qty')
    def _compute_quantities(self):
        for cut in self:
            cut.pcs_per_ply = sum(cut.ratio_ids.mapped('ratio'))
            cut.total_plies = sum(cut.lay_ids.mapped('plies'))
            cut.cut_qty = cut.pcs_per_ply * cut.total_plies
            cut.ok_qty = max(cut.cut_qty - cut.reject_qty, 0)
            cut.fabric_used = sum(cut.lay_ids.mapped('used_length'))
            cut.fabric_used_kg = sum(cut.lay_ids.mapped('used_kg'))
            cut.end_bits = sum(cut.lay_ids.mapped('end_bit'))
            cut.cons_dz_actual = cut.cut_qty and cut.fabric_used_kg * 12 / cut.cut_qty
            cut.size_summary = ', '.join(f'{r.size_id.name}: {r.ratio * cut.total_plies}'
                                         for r in cut.ratio_ids.sorted(lambda r: r.size_id.sequence) if r.ratio)

    def _body_fabric(self):
        self.ensure_one()
        fabrics = self.techpack_id.bom_ids.filtered(lambda l: l.category == 'fabric')
        return fabrics.filtered(lambda l: 'body' in (l.name or '').lower())[:1] or fabrics[:1]

    @api.depends('techpack_id', 'cons_dz_actual')
    def _compute_cons_costed(self):
        for cut in self:
            body = cut._body_fabric() if cut.techpack_id else False
            costed = body.qty_per_pc * 12 if body else 0.0
            cut.cons_dz_costed = costed
            cut.cons_variance = (cut.cons_dz_actual - costed) * 100 / costed if costed and cut.cons_dz_actual else 0.0

    def _compute_bundle_count(self):
        for cut in self:
            cut.bundle_count = len(cut.bundle_ids)

    @api.onchange('techpack_id')
    def _onchange_techpack_id(self):
        tp = self.techpack_id
        if tp:
            if len(tp.colorway_ids) == 1:
                self.colorway_id = tp.colorway_ids
            if len(tp.sale_order_ids) == 1:
                self.sale_order_id = tp.sale_order_ids
            if not self.ratio_ids:
                self.ratio_ids = self._ratio_commands(tp)

    @api.model
    def _ratio_commands(self, tp):
        """Size ratio from the tech pack breakdown ratio, else 1 of each size."""
        ratio = (tp.breakdown or {}).get('ratio') or {}
        commands = []
        for size in tp.size_ids.sorted('sequence'):
            parts = ratio.get(str(size.id), 0 if ratio else 1)
            if parts:
                commands.append(Command.create({'size_id': size.id, 'ratio': parts}))
        return commands

    def action_load_ratio(self):
        for cut in self:
            cut.ratio_ids = [Command.clear()] + self._ratio_commands(cut.techpack_id)
        return True

    # ------------------------------------------------------------------ workflow
    def action_start(self):
        for cut in self:
            if not cut.ratio_ids or not cut.pcs_per_ply:
                raise UserError(self.env._('Enter the size ratio of %s.', cut.name))
            if not cut.marker_length:
                raise UserError(self.env._('Enter the marker length of %s.', cut.name))
        self.state = 'laying'

    def action_cut(self):
        for cut in self:
            if not cut.total_plies:
                raise UserError(self.env._('Add the rolls laid for %s.', cut.name))
            short = cut.lay_ids.filtered(lambda l: l.roll_length and l.balance < -0.01)
            if short:
                raise UserError(self.env._('Roll %s is too short for its plies.', short[0].lot_id.name or short[0].roll_no))
        self.state = 'cut'
        for cut in self:
            cut.techpack_id._tna_done('cutting', cut.date)

    def action_make_bundles(self):
        """Bundles per lay roll (one shade) and size, of `bundle_size` pieces, numbered pieces
        per size (1-20, 21-40…)."""
        for cut in self:
            if cut.state not in ('cut', 'bundled'):
                raise UserError(self.env._('Cut %s first.', cut.name))
            if cut.bundle_ids.filtered(lambda b: b.state != 'cut'):
                raise UserError(self.env._('Bundles of %s are already in sewing.', cut.name))
            cut.bundle_ids.unlink()
            size = max(cut.bundle_size, 1)
            serial = {}
            number = 0
            commands = []
            for ratio in cut.ratio_ids.sorted(lambda r: r.size_id.sequence).filtered('ratio'):
                for lay in cut.lay_ids.sorted('sequence').filtered('plies'):
                    pieces = lay.plies * ratio.ratio
                    while pieces > 0:
                        qty = min(size, pieces)
                        start = serial.get(ratio.size_id.id, 0) + 1
                        serial[ratio.size_id.id] = start + qty - 1
                        number += 1
                        commands.append(Command.create({
                            'bundle_no': number, 'size_id': ratio.size_id.id, 'lot_id': lay.lot_id.id,
                            'shade': lay.shade, 'qty': qty, 'serial_from': start, 'serial_to': start + qty - 1,
                        }))
                        pieces -= qty
            cut.bundle_ids = commands
            cut.state = 'bundled'
        return True

    def action_send_sewing(self):
        for cut in self:
            if not cut.bundle_ids:
                raise UserError(self.env._('Make the bundles of %s first.', cut.name))
            cut.bundle_ids.filtered(lambda b: b.state == 'cut').write({'state': 'sewing', 'section': 'sewing'})
        self.state = 'done'

    def action_cancel(self):
        if self.bundle_ids.filtered(lambda b: b.state not in ('cut', 'reject')):
            raise UserError(self.env._('Bundles are already in sewing.'))
        self.bundle_ids.unlink()
        self.state = 'cancel'

    def action_draft(self):
        self.filtered(lambda c: c.state == 'cancel').state = 'draft'

    def action_view_bundles(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Bundles · %s', self.name), 'res_model': 'gp.bundle',
            'views': [[False, 'list'], [False, 'form']], 'domain': [('cutting_id', '=', self.id)],
        }

    def action_print_bundles(self):
        return self.env.ref('production_modern.action_report_bundle_cards').report_action(self.bundle_ids)

    def action_print_lay(self):
        return self.env.ref('production_modern.action_report_lay_sheet').report_action(self)


class GpCuttingRatio(models.Model):
    _name = 'gp.cutting.ratio'
    _description = 'Cutting Size Ratio'
    _order = 'cutting_id, id'

    cutting_id = fields.Many2one('gp.cutting', required=True, ondelete='cascade', index=True)
    size_id = fields.Many2one('tp.size', string='Size', required=True)
    ratio = fields.Integer(default=1, help='Pieces of this size in one ply of the marker')
    qty = fields.Integer('Cut Qty', compute='_compute_qty')

    @api.depends('ratio', 'cutting_id.total_plies')
    def _compute_qty(self):
        for line in self:
            line.qty = line.ratio * line.cutting_id.total_plies


class GpCuttingLay(models.Model):
    """One fabric roll on the lay: plies cut from it, fabric used and what is left."""
    _name = 'gp.cutting.lay'
    _description = 'Cutting Lay (Roll)'
    _order = 'cutting_id, sequence, id'

    cutting_id = fields.Many2one('gp.cutting', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    lot_id = fields.Many2one('stock.lot', string='Roll', index='btree_not_null', domain="[('gp_is_roll', '=', True)]")
    roll_no = fields.Char('Roll No.', compute='_compute_from_lot', store=True, readonly=False)
    shade = fields.Char(compute='_compute_from_lot', store=True, readonly=False)
    roll_length = fields.Float('Roll Length (yd)', compute='_compute_from_lot', store=True, readonly=False,
                               digits=(16, 2))
    roll_weight = fields.Float('Roll Weight (kg)', compute='_compute_from_lot', store=True, readonly=False,
                               digits=(16, 2))
    plies = fields.Integer()
    used_length = fields.Float('Used (yd)', compute='_compute_usage', store=True, digits=(16, 2))
    used_kg = fields.Float('Used (kg)', compute='_compute_usage', store=True, digits=(16, 2))
    end_bit = fields.Float('End Bit (yd)', digits=(16, 2), help='Short piece left at the end of the roll')
    balance = fields.Float('Balance (yd)', compute='_compute_usage', store=True, digits=(16, 2))
    pieces = fields.Integer(compute='_compute_pieces')

    @api.depends('lot_id')
    def _compute_from_lot(self):
        for lay in self:
            lot = lay.lot_id
            if lot:
                lay.roll_no = lot.name
                lay.shade = lot.gp_shade or lay.shade
                lay.roll_length = (lot.gp_inspected_length or lot.gp_length) or lay.roll_length
                lay.roll_weight = lot.gp_weight or lay.roll_weight
            else:
                lay.roll_no = lay.roll_no
                lay.shade = lay.shade
                lay.roll_length = lay.roll_length
                lay.roll_weight = lay.roll_weight

    @api.depends('plies', 'cutting_id.pcs_per_ply')
    def _compute_pieces(self):
        for lay in self:
            lay.pieces = lay.plies * lay.cutting_id.pcs_per_ply

    @api.depends('plies', 'cutting_id.marker_length', 'end_bit', 'roll_length', 'roll_weight')
    def _compute_usage(self):
        for lay in self:
            used = lay.plies * (lay.cutting_id.marker_length + 2 * LAY_END_ALLOWANCE) if lay.plies else 0.0
            lay.used_length = used
            per_yd = lay.roll_weight / lay.roll_length if lay.roll_length else 0.0
            lay.used_kg = used * per_yd
            lay.balance = lay.roll_length - used - lay.end_bit if lay.roll_length else 0.0


class GpBundle(models.Model):
    _name = 'gp.bundle'
    _description = 'Cut Bundle'
    _order = 'cutting_id, bundle_no'

    name = fields.Char('Bundle Code', required=True, copy=False, readonly=True, default='New', index=True)
    cutting_id = fields.Many2one('gp.cutting', required=True, ondelete='cascade', index=True)
    bundle_no = fields.Integer('Bundle No.')
    techpack_id = fields.Many2one(related='cutting_id.techpack_id', store=True, index=True)
    style_no = fields.Char(related='cutting_id.style_no', store=True)
    buyer_id = fields.Many2one(related='cutting_id.buyer_id', store=True)
    colorway_id = fields.Many2one(related='cutting_id.colorway_id', store=True, string='Colour')
    sale_order_id = fields.Many2one(related='cutting_id.sale_order_id', store=True)
    company_id = fields.Many2one(related='cutting_id.company_id', store=True, index=True)
    size_id = fields.Many2one('tp.size', string='Size', required=True)
    lot_id = fields.Many2one('stock.lot', string='Roll')
    shade = fields.Char()
    qty = fields.Integer('Pieces', required=True)
    serial_from = fields.Integer('From')
    serial_to = fields.Integer('To')
    reject_qty = fields.Integer('Rejected')
    state = fields.Selection(BUNDLE_STATES, default='cut', required=True, index=True)
    section = fields.Selection(SECTIONS, default='cutting', required=True, index=True)

    _name_uniq = models.Constraint('unique(name, company_id)', 'Bundle codes must be unique.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('gp.bundle') or 'New'
        return super().create(vals_list)

    @api.depends('name', 'size_id', 'qty')
    def _compute_display_name(self):
        for bundle in self:
            bundle.display_name = f'{bundle.name} · {bundle.size_id.name or ""} · {bundle.qty} pcs'
