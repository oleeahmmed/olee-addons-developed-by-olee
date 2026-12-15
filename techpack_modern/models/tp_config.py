from odoo import api, fields, models

from .constants import BOM_CATEGORIES, CONS_BASIS, DEPARTMENTS, FABRIC_KINDS, SECTIONS


class TpSeason(models.Model):
    _name = 'tp.season'
    _description = 'Season'
    _order = 'sequence, id desc'

    name = fields.Char(required=True, help='e.g. SS27, AW27, Holiday 26')
    sequence = fields.Integer(default=10)
    year = fields.Integer()
    active = fields.Boolean(default=True)


class TpSizeRange(models.Model):
    _name = 'tp.size.range'
    _description = 'Size Range'
    _order = 'sequence, id'

    name = fields.Char(required=True, help='e.g. Adult Alpha (XS-3XL), Kids Age (2-14Y), Waist 28-40')
    sequence = fields.Integer(default=10)
    size_ids = fields.One2many('tp.size', 'range_id', string='Sizes')
    base_size_id = fields.Many2one('tp.size', string='Base Size', domain="[('range_id', '=', id)]",
                                   help='The sample size: grading goes up and down from it.')
    active = fields.Boolean(default=True)


class TpSize(models.Model):
    _name = 'tp.size'
    _description = 'Size'
    _order = 'range_id, sequence, id'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    range_id = fields.Many2one('tp.size.range', string='Size Range', required=True, ondelete='cascade', index=True)

    @api.depends('name', 'range_id')
    def _compute_display_name(self):
        for size in self:
            size.display_name = size.name or ''


class TpMachineType(models.Model):
    _name = 'tp.machine.type'
    _description = 'Sewing Machine Type'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(help='Short name used on the floor, e.g. SNLS, O/L, F/L')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    @api.depends('name', 'code')
    def _compute_display_name(self):
        for machine in self:
            machine.display_name = f'{machine.code} · {machine.name}' if machine.code else machine.name


class TpGarmentType(models.Model):
    """A garment type and what a new tech pack of it starts with: points of measure,
    sewing operations (with SMV) and the bill of materials."""
    _name = 'tp.garment.type'
    _description = 'Garment Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    fabric_kind = fields.Selection(FABRIC_KINDS, default='knit')
    department = fields.Selection(DEPARTMENTS)
    size_range_id = fields.Many2one('tp.size.range', string='Default Size Range')
    pom_ids = fields.One2many('tp.pom.template', 'garment_type_id', string='Points of Measure', copy=True)
    operation_ids = fields.One2many('tp.operation.template', 'garment_type_id', string='Operations', copy=True)
    bom_ids = fields.One2many('tp.bom.template', 'garment_type_id', string='Materials', copy=True)
    total_smv = fields.Float(compute='_compute_total_smv', string='Total SMV', digits=(16, 2))
    note = fields.Text()
    active = fields.Boolean(default=True)

    @api.depends('operation_ids.smv')
    def _compute_total_smv(self):
        for garment in self:
            garment.total_smv = sum(garment.operation_ids.mapped('smv'))


class TpPomTemplate(models.Model):
    _name = 'tp.pom.template'
    _description = 'Point of Measure (template)'
    _order = 'sequence, id'

    garment_type_id = fields.Many2one('tp.garment.type', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    code = fields.Char(help='POM code, e.g. A, B, C or BL-01')
    name = fields.Char('Point of Measure', required=True, translate=True)
    method = fields.Char('How to Measure', translate=True)
    tol_minus = fields.Float('Tol. −', digits=(16, 2), default=1.0)
    tol_plus = fields.Float('Tol. +', digits=(16, 2), default=1.0)
    grade = fields.Float('Grade', digits=(16, 2), help='Increment from one size to the next')
    base_value = fields.Float('Base Size Value', digits=(16, 2), help='Typical value of the base size (cm)')
    critical = fields.Boolean('Key Measurement')


class TpOperationTemplate(models.Model):
    _name = 'tp.operation.template'
    _description = 'Sewing Operation (template)'
    _order = 'sequence, id'

    garment_type_id = fields.Many2one('tp.garment.type', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    section = fields.Selection(SECTIONS, default='assembly')
    name = fields.Char('Operation', required=True, translate=True)
    machine_id = fields.Many2one('tp.machine.type', string='Machine')
    seam = fields.Char('Seam / Stitch Type')
    spi = fields.Float('SPI', digits=(16, 1), help='Stitches per inch')
    smv = fields.Float('SMV', digits=(16, 2), help='Standard minute value')


class TpBomTemplate(models.Model):
    _name = 'tp.bom.template'
    _description = 'Material (template)'
    _order = 'sequence, id'

    garment_type_id = fields.Many2one('tp.garment.type', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    category = fields.Selection(BOM_CATEGORIES, required=True, default='trim')
    name = fields.Char('Material', required=True, translate=True)
    placement = fields.Char()
    composition = fields.Char()
    construction = fields.Char()
    gsm = fields.Float('GSM')
    uom_id = fields.Many2one('uom.uom', string='Unit')
    consumption = fields.Float(digits=(16, 3))
    cons_basis = fields.Selection(CONS_BASIS, default='pcs', string='Basis')
    wastage = fields.Float('Wastage %', digits=(16, 1))
