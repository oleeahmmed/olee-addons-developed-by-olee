"""Garment fields on contacts: buyers, buying houses, suppliers, subcontractors (tech pack layer)."""
from odoo import fields, models

from .constants import PARTNER_ROLES, PAYMENT_MODES, SUPPLY_CATEGORIES


class ResPartner(models.Model):
    _inherit = 'res.partner'

    tp_partner_role = fields.Selection(PARTNER_ROLES, string='Garment Role', index=True)
    # buyer
    tp_buyer_code = fields.Char('Buyer Code', index=True)
    tp_brands = fields.Char('Brands', help='Brands of this buyer, e.g. "Brand A, Brand B Kids"')
    tp_agent_id = fields.Many2one('res.partner', string='Agent / Buying House')
    tp_commission_pct = fields.Float('Commission %', digits=(16, 2))
    tp_consignee_ids = fields.Many2many('res.partner', 'tp_partner_consignee_rel', 'partner_id', 'consignee_id',
                                        string='Consignees')
    tp_notify_party_ids = fields.Many2many('res.partner', 'tp_partner_notify_rel', 'partner_id', 'notify_id',
                                           string='Notify Parties')
    tp_aql_standard_id = fields.Many2one('qm.standard', string='Quality Standard (AQL)',
                                         help='The buyer standard new quality plans start from')
    tp_payment_mode = fields.Selection(PAYMENT_MODES, string='Payment Mode')
    tp_payment_days = fields.Integer('Payment Days', help='Usance / DA / TT days')
    # supplier / subcontractor
    tp_supply_category = fields.Selection(SUPPLY_CATEGORIES, string='Supplies')
    tp_nominated_by_ids = fields.Many2many('res.partner', 'tp_partner_nominated_rel', 'supplier_id', 'buyer_id',
                                           string='Nominated by Buyers')
    tp_bin = fields.Char('BIN', help='VAT Business Identification Number')
    tp_tin = fields.Char('TIN', help='e-TIN')
    tp_lead_days = fields.Integer('Lead Time (days)', help='Average days from order to in-house')
    tp_rating = fields.Selection([('0', 'Not rated'), ('1', 'Poor'), ('2', 'Good'), ('3', 'Excellent')],
                                 string='Rating', default='0')
