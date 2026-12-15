"""Tech pack → the rest of Odoo: the style product with colour × size variants, the material
products of the BOM, Odoo's bill of materials (with the operations and their SMV)."""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .constants import BOM_ITEM_TYPE

PER_COLOURWAY = ('as per colourway', 'as per colorway', 'per colourway', 'per colorway', 'body colour', 'body color')
FINISHING_SECTIONS = ('finishing',)


# the BOM is made for 100 pieces: fabric per piece (e.g. 0.252 kg) keeps its precision with
# Odoo's 2-decimal quantities (25.20 kg / 100 pcs)
BOM_BATCH = 100.0


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    mrp_bom_id = fields.Many2one('mrp.bom', string='Bill of Materials', copy=False, readonly=True)
    variant_count = fields.Integer('Variants', related='product_tmpl_id.product_variant_count')

    # ------------------------------------------------------------------ attributes
    @api.model
    def _tp_attribute(self, name, display_type='radio'):
        attribute = self.env['product.attribute'].search([('name', '=ilike', name)], limit=1)
        if not attribute:
            attribute = self.env['product.attribute'].create({
                'name': name, 'create_variant': 'always', 'display_type': display_type})
        return attribute

    @api.model
    def _tp_attribute_value(self, attribute, name, html_color=False, sequence=10):
        value = attribute.value_ids.filtered(lambda v: v.name.strip().lower() == name.strip().lower())[:1]
        if not value:
            value = self.env['product.attribute.value'].create({
                'attribute_id': attribute.id, 'name': name.strip(), 'html_color': html_color or False,
                'sequence': sequence})
        elif html_color and not value.html_color:
            value.html_color = html_color
        return value

    def _tp_color_values(self):
        self.ensure_one()
        color = self._tp_attribute('Color', 'color')
        return {cw: self._tp_attribute_value(color, cw.name, cw.hex_color, cw.sequence) for cw in self.colorway_ids}

    def _tp_size_values(self):
        self.ensure_one()
        size = self._tp_attribute('Size', 'pills')
        return {s: self._tp_attribute_value(size, s.name, sequence=s.sequence) for s in self.size_ids}

    @staticmethod
    def _tp_set_attribute_line(template, attribute, values):
        """Make sure the template has this attribute with (at least) these values."""
        line = template.attribute_line_ids.filtered(lambda l: l.attribute_id == attribute)
        if line:
            missing = values - line.value_ids
            if missing:
                line.value_ids = [Command.link(v.id) for v in missing]
        elif values:
            template.attribute_line_ids = [Command.create({
                'attribute_id': attribute.id, 'value_ids': [Command.set(values.ids)]})]

    # ------------------------------------------------------------------ style product
    def _tp_product_vals(self):
        self.ensure_one()
        vals = {
            'name': ' '.join(filter(None, [self.style_no, self.style_name])),
            'default_code': self.style_no,
            'sale_ok': True,
            'purchase_ok': False,
            'type': 'consu',
            'is_storable': True,
            'description_sale': self.description,
            'company_id': self.company_id.id,
            'tp_item_type': 'finished',
            'tp_techpack_id': self.id,
            'tp_buyer_id': self.partner_id.id,
            'tp_season_id': self.season_id.id,
            'tp_brand': self.brand,
            'tp_composition': self.composition,
            'tp_fabric_kind': self.fabric_kind,
            'list_price': self.fob_pc or 0.0,
        }
        if self.image_front:
            vals['image_1920'] = self.image_front
        manufacture = self.env.ref('mrp.route_warehouse0_manufacture', raise_if_not_found=False)
        if manufacture:
            vals['route_ids'] = [Command.link(manufacture.id)]
        return vals

    def _tp_sync_product(self):
        """Create the style product, or bring its colours and sizes up to date: one variant per
        colourway × size of the tech pack."""
        for tp in self:
            if not tp.product_tmpl_id:
                tp.product_tmpl_id = self.env['product.template'].create(tp._tp_product_vals())
            template = tp.product_tmpl_id
            if not template.tp_techpack_id:
                template.tp_techpack_id = tp
            colors = tp._tp_color_values()
            sizes = tp._tp_size_values()
            if colors:
                tp._tp_set_attribute_line(template, self._tp_attribute('Color', 'color'),
                                          self.env['product.attribute.value'].union(*colors.values()))
            if sizes:
                tp._tp_set_attribute_line(template, self._tp_attribute('Size', 'pills'),
                                          self.env['product.attribute.value'].union(*sizes.values()))
            tp._tp_variant_codes()
        return True

    def _tp_variant_codes(self):
        """Internal reference of each variant: style-colour-size, e.g. ST-1001-NAVY-M."""
        self.ensure_one()
        codes = {cw.name.strip().lower(): (cw.code or cw.name).strip().upper().replace(' ', '') for cw in self.colorway_ids}
        for variant in self.product_tmpl_id.product_variant_ids.filtered(lambda v: not v.default_code):
            parts = [self.style_no]
            for ptav in variant.product_template_attribute_value_ids.sorted(lambda v: v.attribute_id.name != 'Color'):
                name = ptav.name.strip()
                parts.append(codes.get(name.lower(), name.upper().replace(' ', '')))
            variant.default_code = '-'.join(parts)

    def action_create_product(self):
        self.ensure_one()
        self._tp_sync_product()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'product.template',
            'res_id': self.product_tmpl_id.id,
            'views': [[False, 'form']],
        }

    def _tp_variant_key(self, product):
        """(colourway, size) of a style variant, from its Color / Size attribute values."""
        self.ensure_one()
        names = {v.attribute_id.name.lower(): v.name.strip().lower()
                 for v in product.product_template_attribute_value_ids.product_attribute_value_id}
        colour = self.colorway_ids.filtered(lambda c: c.name.strip().lower() == names.get('color'))[:1]
        size = self.size_ids.filtered(lambda s: s.name.strip().lower() == names.get('size'))[:1]
        return colour, size

    def _tp_variant(self, colorway=None, size=None):
        """The style product variant of this colourway and size."""
        self.ensure_one()
        for variant in self.product_tmpl_id.product_variant_ids:
            names = {v.attribute_id.name.lower(): v.name.strip().lower()
                     for v in variant.product_template_attribute_value_ids.product_attribute_value_id}
            if colorway and names.get('color') != colorway.name.strip().lower():
                continue
            if size and names.get('size') != size.name.strip().lower():
                continue
            return variant
        return self.env['product.product']

    # ------------------------------------------------------------------ material products
    def _tp_material_products(self):
        """A product for every BOM line that has none (with the line's fabric / trim details).
        A fabric "as per colourway" becomes one product with a Color variant per colourway."""
        Template = self.env['product.template']
        for tp in self:
            for line in tp.bom_ids:
                per_colour = line._tp_per_colourway()
                if line.product_id and not per_colour:
                    continue
                template = line.product_id.product_tmpl_id
                if not template:
                    template = Template.create(line._tp_material_vals())
                    line.product_id = template.product_variant_id
                if per_colour:
                    colors = tp._tp_color_values()
                    tp._tp_set_attribute_line(template, self._tp_attribute('Color', 'color'),
                                              self.env['product.attribute.value'].union(*colors.values()))
                    line.product_id = template.product_variant_ids[:1]
        return True

    def _tp_garment_qty(self):
        """{colourway: pieces} of the order (no colourways: {None: order qty})."""
        self.ensure_one()
        if self.colorway_ids and any(self.colorway_ids.mapped('qty')):
            return {cw: cw.qty for cw in self.colorway_ids if cw.qty}
        return {None: self.order_qty}

    # ------------------------------------------------------------------ Odoo bill of materials
    @api.model
    def _tp_workcenter(self, name):
        workcenter = self.env['mrp.workcenter'].search([('name', '=', name)], limit=1)
        return workcenter or self.env['mrp.workcenter'].create({'name': name, 'time_efficiency': 100})

    def action_create_bom(self):
        """Odoo bill of materials of the style from the tech pack: materials per piece (with
        wastage), the colour fabric on its colour variants, the operations with their SMV."""
        self.ensure_one()
        if not self.bom_ids:
            raise UserError(self.env._('Add the fabric & trims of %s first.', self.display_name))
        self._tp_sync_product()
        self._tp_material_products()
        template = self.product_tmpl_id
        colour_values = {cw: template.attribute_line_ids.product_template_value_ids.filtered(
            lambda v, cw=cw: v.attribute_id.name.lower() == 'color'
            and v.name.strip().lower() == cw.name.strip().lower()) for cw in self.colorway_ids}
        lines = []
        for line in self.bom_ids.filtered(lambda l: l.qty_per_pc > 0):
            uom = line.uom_id or line.product_id.uom_id
            if line._tp_per_colourway() and self.colorway_ids:
                for cw in self.colorway_ids:
                    material = line._tp_material_variant(cw)
                    lines.append(Command.create({
                        'product_id': material.id, 'product_qty': line.qty_per_pc * BOM_BATCH, 'product_uom_id': uom.id,
                        'bom_product_template_attribute_value_ids': [Command.set(colour_values[cw].ids)],
                    }))
            else:
                lines.append(Command.create({
                    'product_id': line.product_id.id, 'product_qty': line.qty_per_pc * BOM_BATCH,
                    'product_uom_id': uom.id}))
        operations = []
        for op in self.operation_ids.filtered(lambda o: o.smv > 0):
            center = self._tp_workcenter('Finishing' if op.section in FINISHING_SECTIONS else 'Sewing Line')
            operations.append(Command.create({
                'name': op.name, 'workcenter_id': center.id, 'sequence': op.sequence,
                'time_mode': 'manual', 'time_cycle_manual': op.smv * BOM_BATCH,
            }))
        vals = {
            'product_tmpl_id': template.id,
            'product_qty': BOM_BATCH,
            'product_uom_id': self.env.ref('uom.product_uom_unit').id,
            'type': 'normal',
            'code': ' '.join(filter(None, [self.style_no, f'Rev {self.revision}' if self.revision else ''])),
            'company_id': self.company_id.id,
        }
        if self.mrp_bom_id:
            self.mrp_bom_id.bom_line_ids.unlink()
            self.mrp_bom_id.operation_ids.unlink()
            self.mrp_bom_id.write(dict(vals, bom_line_ids=lines, operation_ids=operations))
        else:
            self.mrp_bom_id = self.env['mrp.bom'].create(dict(vals, bom_line_ids=lines, operation_ids=operations))
        self.message_post(body=self.env._('Bill of materials %s updated from the tech pack.', self.mrp_bom_id.display_name))
        return self.action_view_bom()

    def action_view_bom(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'mrp.bom', 'res_id': self.mrp_bom_id.id,
                'views': [[False, 'form']]}

    def action_view_variants(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._('Variants · %s', self.style_no),
            'res_model': 'product.product', 'views': [[False, 'list'], [False, 'form']],
            'domain': [('product_tmpl_id', '=', self.product_tmpl_id.id)],
        }


class TpBomLine(models.Model):
    _inherit = 'tp.bom.line'

    def _tp_per_colourway(self):
        """Fabric (or trim) in the body colour: one material per colourway."""
        self.ensure_one()
        return bool(self.techpack_id.colorway_ids) and (self.color or '').strip().lower() in PER_COLOURWAY

    def _tp_material_vals(self):
        self.ensure_one()
        tp = self.techpack_id
        item_type = BOM_ITEM_TYPE.get(self.category, 'accessories')
        uom = self.uom_id or (self.env.ref('uom.product_uom_kgm') if self.category == 'fabric'
                              else self.env.ref('uom.product_uom_unit'))
        name = ' '.join(filter(None, [self.name, self.construction if self.category == 'fabric' else '',
                                      f'{self.gsm:g} GSM' if self.gsm else '']))
        vals = {
            'name': name,
            'type': 'consu',
            'is_storable': True,
            'sale_ok': False,
            'purchase_ok': True,
            'uom_id': uom.id,
            'standard_price': self.unit_price or 0.0,
            'company_id': tp.company_id.id,
            'tp_item_type': item_type,
            'tp_buyer_id': tp.partner_id.id,
            'tp_composition': self.composition,
            'tp_construction': self.construction,
            'tp_gsm': self.gsm,
            'tp_width': self.width,
            'tp_fabric_kind': tp.fabric_kind if self.category == 'fabric' else False,
            'tp_trim_size': self.size_spec,
            'tp_trim_type': {'thread': 'thread', 'label': 'label'}.get(self.category, False),
            'tp_color': False if self._tp_per_colourway() else self.color,
        }
        if self.supplier_id:
            vals['seller_ids'] = [Command.create({'partner_id': self.supplier_id.id, 'price': self.unit_price or 0.0})]
            if self.nominated:
                vals['tp_nominated_supplier_id'] = self.supplier_id.id
        return vals

    def _tp_material_variant(self, colorway=None):
        """The material product of this line (for a colourway: its Color variant)."""
        self.ensure_one()
        template = self.product_id.product_tmpl_id
        if not colorway or not self._tp_per_colourway():
            return self.product_id
        for variant in template.product_variant_ids:
            colours = variant.product_template_attribute_value_ids.filtered(
                lambda v: v.attribute_id.name.lower() == 'color')
            if colours and colours[0].name.strip().lower() == colorway.name.strip().lower():
                return variant
        return self.product_id
