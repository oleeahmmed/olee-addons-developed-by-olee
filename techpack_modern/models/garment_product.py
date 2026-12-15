"""Garment fields on Odoo's product: what the material or the garment is (tech pack layer).

The generic Modern Inventory / Sales / Purchase addons do not know these fields: they come
with the Tech Pack app only, so the same addons still work for any other business.
"""
from odoo import api, fields, models

from .constants import FABRIC_KINDS, ITEM_TYPES, TRIM_TYPES, YARN_TYPES


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    tp_item_type = fields.Selection(ITEM_TYPES, string='Garment Item Type', index=True,
                                    help='What this product is for the garment factory: it shows the matching fields.')
    tp_techpack_id = fields.Many2one('tp.techpack', string='Style (Tech Pack)', index='btree_not_null', copy=False)
    tp_buyer_id = fields.Many2one('res.partner', string='Buyer', index='btree_not_null')
    tp_season_id = fields.Many2one('tp.season', string='Season')
    tp_brand = fields.Char('Brand')
    hs_code = fields.Char('HS Code', help='Harmonized System code for customs, e.g. 6109.10.00 (cotton T-shirts)')
    tp_smv = fields.Float('SMV', related='tp_techpack_id.total_smv', digits=(16, 2))
    tp_fob_pc = fields.Monetary('FOB / pc', related='tp_techpack_id.fob_pc', currency_field='tp_currency_id')
    tp_currency_id = fields.Many2one(related='tp_techpack_id.currency_id', string='Tech Pack Currency')
    tp_care_code = fields.Char('Care Label Code', help='e.g. GINETEX symbols or the buyer care code')
    tp_origin_country_id = fields.Many2one('res.country', string='Country of Origin',
                                           default=lambda self: self.env.ref('base.bd', raise_if_not_found=False))
    # fabric
    tp_fabric_kind = fields.Selection(FABRIC_KINDS, string='Fabric Type')
    tp_composition = fields.Char('Composition', help='e.g. 100% Cotton, 95% Cotton 5% Elastane')
    tp_construction = fields.Char('Construction', help='e.g. Single Jersey 30/1, 2x2 Rib, 3x1 Twill 10 oz')
    tp_gsm = fields.Float('GSM', digits=(16, 1))
    tp_width = fields.Char('Cuttable Width', help='e.g. 72" open, 36" tubular')
    tp_color = fields.Char('Colour')
    tp_shrinkage_length = fields.Float('Shrinkage Length %', digits=(16, 1))
    tp_shrinkage_width = fields.Float('Shrinkage Width %', digits=(16, 1))
    # yarn
    tp_yarn_count = fields.Char('Yarn Count', help='e.g. 30/1 Ne, 40/2, 150D')
    tp_yarn_type = fields.Selection(YARN_TYPES, string='Yarn Type')
    # trims
    tp_trim_type = fields.Selection(TRIM_TYPES, string='Trim Type')
    tp_trim_size = fields.Char('Trim Size / Spec', help='e.g. 18L 4-hole, #5 YKK metal, 1.5 cm wide')
    tp_nominated_supplier_id = fields.Many2one('res.partner', string='Nominated Supplier',
                                               help="Supplier the buyer chose for this item")

    @api.onchange('tp_techpack_id')
    def _onchange_tp_techpack_id(self):
        tp = self.tp_techpack_id
        if tp:
            self.tp_item_type = 'finished'
            self.tp_buyer_id = tp.partner_id
            self.tp_season_id = tp.season_id
            self.tp_brand = tp.brand
            self.tp_composition = self.tp_composition or tp.composition
