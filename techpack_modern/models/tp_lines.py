from odoo import api, fields, models
from odoo.exceptions import UserError

from .constants import (
    APPROVAL_STATES, ARTWORK_KINDS, BOM_CATEGORIES, CONS_BASIS, FABRIC_ALLOW_LENGTH, FABRIC_ALLOW_WIDTH, SECTIONS,
)

INCH = 2.54


class TpBomLine(models.Model):
    """One material of the style: fabric, trims, thread, labels, packing. Consumption as
    the factory books it (per dozen for fabric, per piece for trims) plus wastage."""
    _name = 'tp.bom.line'
    _description = 'Tech Pack Material'
    _order = 'techpack_id, sequence, id'

    techpack_id = fields.Many2one('tp.techpack', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    category = fields.Selection(BOM_CATEGORIES, required=True, default='trim')
    product_id = fields.Many2one('product.product', string='Item', help='The material as a product, to buy it')
    name = fields.Char('Material', required=True)
    placement = fields.Char(help='Where it goes: body, collar, pocket bag, inside back neck…')
    composition = fields.Char(help='e.g. 100% Cotton, 95% Cotton 5% Elastane')
    construction = fields.Char(help='e.g. Single Jersey 30/1, Pique, 2x2 Rib, 3x1 Twill 10 oz')
    gsm = fields.Float('GSM / Weight', digits=(16, 1))
    width = fields.Char('Cuttable Width', help='e.g. 72" open, 36" tubular')
    color = fields.Char('Colour', default='As per colourway')
    size_spec = fields.Char('Size / Spec', help='e.g. 18L 4-hole, #5 YKK metal, 1.5 cm wide')
    supplier_id = fields.Many2one('res.partner', string='Supplier')
    nominated = fields.Boolean('Buyer Nominated', help='The buyer chose the supplier')
    uom_id = fields.Many2one('uom.uom', string='Unit')
    consumption = fields.Float(digits=(16, 3), compute='_compute_fabric_consumption', store=True, readonly=False)
    cons_basis = fields.Selection(CONS_BASIS, string='Basis', required=True,
                                  compute='_compute_fabric_consumption', store=True, readonly=False)
    # knit fabric calculator: kg / dz = length × width × 2 × GSM × 12 ÷ 10,000,000
    cons_length = fields.Float('Length (cm)', digits=(16, 1),
                               help='Body length + sleeve length + allowance for hems and seams')
    cons_width = fields.Float('Width (cm)', digits=(16, 1), help='Half chest + allowance for side seams')
    # fabric price per kg, the way a composite mill quotes it
    yarn_price = fields.Monetary('Yarn / kg', currency_field='currency_id')
    knit_charge = fields.Monetary('Knitting / kg', currency_field='currency_id')
    dye_charge = fields.Monetary('Dyeing / kg', currency_field='currency_id')
    finish_charge = fields.Monetary('Finishing, AOP / kg', currency_field='currency_id')
    wastage = fields.Float('Wastage %', digits=(16, 1))
    qty_per_pc = fields.Float('Qty / pc', compute='_compute_cost', store=True, digits=(16, 4),
                              help='Consumption of one garment, wastage included')
    currency_id = fields.Many2one(related='techpack_id.currency_id')
    unit_price = fields.Monetary('Unit Price', currency_field='currency_id',
                                 compute='_compute_fabric_price', store=True, readonly=False)
    cost_dozen = fields.Monetary('Cost / dz', compute='_compute_cost', store=True, currency_field='currency_id')
    approval_state = fields.Selection(APPROVAL_STATES, default='pending', string='Approval')
    note = fields.Char()

    @api.depends('consumption', 'cons_basis', 'wastage', 'unit_price')
    def _compute_cost(self):
        for line in self:
            per_pc = line.consumption / 12 if line.cons_basis == 'dozen' else line.consumption
            per_pc *= 1 + (line.wastage or 0.0) / 100
            line.qty_per_pc = per_pc
            line.cost_dozen = per_pc * 12 * line.unit_price

    @api.depends('cons_length', 'cons_width', 'gsm', 'category')
    def _compute_fabric_consumption(self):
        for line in self:
            if line.cons_length > 0 and line.cons_width > 0 and line.gsm > 0:
                line.consumption = round(line.cons_length * line.cons_width * 2 * line.gsm * 12 / 10_000_000, 3)
                line.cons_basis = 'dozen'
            else:
                line.consumption = line.consumption
                line.cons_basis = line.cons_basis or ('dozen' if line.category == 'fabric' else 'pcs')

    @api.depends('yarn_price', 'knit_charge', 'dye_charge', 'finish_charge')
    def _compute_fabric_price(self):
        for line in self:
            built = line.yarn_price + line.knit_charge + line.dye_charge + line.finish_charge
            line.unit_price = built if built > 0 else line.unit_price

    def action_open_fabric_calc(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Fabric · %s', self.name),
            'res_model': 'tp.bom.line',
            'res_id': self.id,
            'views': [[self.env.ref('techpack_modern.tp_bom_line_view_form_fabric').id, 'form']],
            'target': 'new',
        }

    def action_fabric_from_spec(self):
        """Length and width from the spec sheet: body length + sleeve length and half chest of the
        order's average size (by the colour / size breakdown, else the base size), plus allowances."""
        for line in self:
            tp = line.techpack_id
            body = tp._spec_average(('body length', 'front length', 'length from hps', 'total length'))
            chest = tp._spec_average(('chest', 'body width'))
            if not body or not chest:
                raise UserError(self.env._('The spec sheet needs a body length and a chest width to calculate fabric.'))
            sleeve = tp._spec_average(('sleeve length',)) or 0.0
            factor = INCH if tp.spec_unit == 'inch' else 1.0
            line.write({
                'cons_length': round((body + sleeve) * factor + FABRIC_ALLOW_LENGTH, 1),
                'cons_width': round(chest * factor + FABRIC_ALLOW_WIDTH, 1),
            })
        return self.action_open_fabric_calc() if len(self) == 1 else True

    @api.onchange('product_id')
    def _onchange_product_id(self):
        product = self.product_id
        if product:
            self.name = product.display_name
            self.uom_id = product.uom_id
            if product.standard_price and not self.unit_price:
                self.unit_price = product.standard_price
            if product.seller_ids and not self.supplier_id:
                self.supplier_id = product.seller_ids[:1].partner_id


class TpOperation(models.Model):
    """One sewing operation: machine, seam, SPI and its SMV (the CM cost comes from the total)."""
    _name = 'tp.operation'
    _description = 'Tech Pack Operation'
    _order = 'techpack_id, sequence, id'

    techpack_id = fields.Many2one('tp.techpack', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    section = fields.Selection(SECTIONS, default='assembly')
    name = fields.Char('Operation', required=True)
    machine_id = fields.Many2one('tp.machine.type', string='Machine')
    seam = fields.Char('Seam / Stitch')
    spi = fields.Float('SPI', digits=(16, 1))
    thread = fields.Char('Thread', help='e.g. 40/2 spun polyester, Tex 27, matching colour')
    smv = fields.Float('SMV', digits=(16, 2))
    note = fields.Char('Remarks')


class TpColorway(models.Model):
    """A colour of the style and its lab dip approval."""
    _name = 'tp.colorway'
    _description = 'Colourway'
    _order = 'techpack_id, sequence, id'

    techpack_id = fields.Many2one('tp.techpack', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char('Colour', required=True)
    code = fields.Char('Buyer Colour Code')
    pantone = fields.Char('Pantone / TCX', help='e.g. 19-4052 TCX')
    hex_color = fields.Char('Swatch', help='Screen colour for the swatch, e.g. #1f3a93')
    qty = fields.Integer('Order Qty')
    lab_dip_state = fields.Selection(APPROVAL_STATES, default='pending', string='Lab Dip', required=True)
    lab_dip_option = fields.Char('Approved Option', help='e.g. B (of A / B / C)')
    lab_dip_sent = fields.Date('Lab Dip Sent')
    lab_dip_date = fields.Date('Lab Dip Decided')
    trim_colors = fields.Char('Trim Colours', help='Thread, rib, zipper and button colours for this colourway')
    note = fields.Char()

    def write(self, vals):
        if vals.get('lab_dip_state') == 'submitted' and 'lab_dip_sent' not in vals:
            vals['lab_dip_sent'] = fields.Date.context_today(self)
        if vals.get('lab_dip_state') in ('approved', 'rejected') and 'lab_dip_date' not in vals:
            vals['lab_dip_date'] = fields.Date.context_today(self)
        return super().write(vals)


class TpArtwork(models.Model):
    """Print, embroidery, wash effect, label or hangtag: where, how big, which colours, and the
    strike-off approval."""
    _name = 'tp.artwork'
    _description = 'Artwork & Embellishment'
    _order = 'techpack_id, sequence, id'

    techpack_id = fields.Many2one('tp.techpack', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    kind = fields.Selection(ARTWORK_KINDS, required=True, default='print', string='Type')
    name = fields.Char('Artwork', required=True)
    placement = fields.Char(help='e.g. Centre front, 8 cm below HPS')
    size = fields.Char('Size (W×H)', help='e.g. 25 x 30 cm')
    colors = fields.Char('Colours / Technique', help='e.g. 3 colours plastisol, 12,000 stitches')
    image = fields.Image(max_width=1024, max_height=1024)
    supplier_id = fields.Many2one('res.partner', string='Supplier')
    currency_id = fields.Many2one(related='techpack_id.currency_id')
    cost_pc = fields.Monetary('Cost / pc', currency_field='currency_id')
    approval_state = fields.Selection(APPROVAL_STATES, default='pending', string='Strike-off', required=True)
    note = fields.Char()
