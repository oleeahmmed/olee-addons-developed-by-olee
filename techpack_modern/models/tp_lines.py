from odoo import api, fields, models

from .constants import APPROVAL_STATES, ARTWORK_KINDS, BOM_CATEGORIES, CONS_BASIS, SECTIONS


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
    consumption = fields.Float(digits=(16, 3))
    cons_basis = fields.Selection(CONS_BASIS, default='pcs', string='Basis', required=True)
    wastage = fields.Float('Wastage %', digits=(16, 1))
    qty_per_pc = fields.Float('Qty / pc', compute='_compute_cost', store=True, digits=(16, 4),
                              help='Consumption of one garment, wastage included')
    currency_id = fields.Many2one(related='techpack_id.currency_id')
    unit_price = fields.Monetary('Unit Price', currency_field='currency_id')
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

    @api.onchange('category')
    def _onchange_category(self):
        if self.category == 'fabric' and self.cons_basis != 'dozen' and not self.consumption:
            self.cons_basis = 'dozen'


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
