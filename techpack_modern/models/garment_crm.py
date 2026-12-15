"""Buyer inquiry → costing (tech pack) → quotation → order: the garment funnel on CRM leads."""
from odoo import Command, api, fields, models

from .constants import DEPARTMENTS

FUNNEL = [
    ('inquiry', 'Inquiry'),
    ('costing', 'Costing'),
    ('quoted', 'Quoted'),
    ('ordered', 'Ordered'),
    ('lost', 'Lost'),
]


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    tp_techpack_ids = fields.One2many('tp.techpack', 'lead_id', string='Tech Packs / Costings')
    tp_techpack_count = fields.Integer(compute='_compute_tp_funnel', string='Costings', store=True)
    tp_style_ref = fields.Char('Buyer Style Ref.')
    tp_garment_type_id = fields.Many2one('tp.garment.type', string='Garment Type')
    tp_season_id = fields.Many2one('tp.season', string='Season')
    tp_department = fields.Selection(DEPARTMENTS, string='Department')
    tp_target_qty = fields.Integer('Target Qty (pcs)')
    tp_target_fob = fields.Monetary('Target FOB / pc', currency_field='company_currency')
    tp_ship_date = fields.Date('Wanted Ship Date')
    tp_inquiry_date = fields.Date('Inquiry Date', default=fields.Date.context_today)
    tp_funnel_stage = fields.Selection(FUNNEL, string='Garment Funnel', compute='_compute_tp_funnel', store=True,
                                       index=True, group_expand='_tp_expand_funnel',
                                       help="Inquiry: buyer asked. Costing: a tech pack / costing is being made. "
                                            "Quoted: the price went to the buyer (tech pack sent or quotation). "
                                            "Ordered: a sales order is confirmed. Lost: the lead was lost.")
    tp_quoted_fob = fields.Monetary('Quoted FOB / pc', compute='_compute_tp_funnel', store=True,
                                    currency_field='company_currency')
    tp_ordered_amount = fields.Monetary('Ordered Value', compute='_compute_tp_funnel', store=True,
                                        currency_field='company_currency')

    @api.model
    def _tp_expand_funnel(self, values, domain):
        return [key for key, _label in FUNNEL]

    @api.depends('active', 'probability', 'tp_techpack_ids.state', 'tp_techpack_ids.fob_pc',
                 'order_ids.state', 'order_ids.amount_untaxed')
    def _compute_tp_funnel(self):
        for lead in self:
            techpacks = lead.tp_techpack_ids.filtered(lambda t: t.state not in ('cancel', 'superseded'))
            orders = lead.order_ids.filtered(lambda o: o.state != 'cancel')
            confirmed = orders.filtered(lambda o: o.state == 'sale')
            lead.tp_techpack_count = len(techpacks)
            priced = techpacks.filtered('fob_pc')
            lead.tp_quoted_fob = priced[:1].fob_pc if priced else 0.0
            lead.tp_ordered_amount = sum(
                o.currency_id._convert(o.amount_untaxed, lead.company_currency or o.company_id.currency_id,
                                       o.company_id, o.date_order or fields.Date.context_today(lead))
                for o in confirmed)
            if confirmed:
                stage = 'ordered'
            elif not lead.active and lead.probability == 0:
                stage = 'lost'
            elif orders or techpacks.filtered(lambda t: t.state in ('sent', 'approved', 'production')):
                stage = 'quoted'
            elif techpacks:
                stage = 'costing'
            else:
                stage = 'inquiry'
            lead.tp_funnel_stage = stage

    def action_tp_new_techpack(self):
        """Costing for the inquiry: a tech pack with the buyer's data, linked to the lead."""
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id or self.partner_id
        vals = {
            'style_no': self.tp_style_ref or self.name,
            'style_name': self.name if self.tp_style_ref else False,
            'lead_id': self.id,
            'order_qty': self.tp_target_qty,
            'ex_factory_date': self.tp_ship_date,
        }
        if partner:
            vals['partner_id'] = partner.id
        if self.tp_garment_type_id:
            vals['garment_type_id'] = self.tp_garment_type_id.id
        if self.tp_season_id:
            vals['season_id'] = self.tp_season_id.id
        if self.tp_department:
            vals['department'] = self.tp_department
        if self.tp_target_fob:
            target = self.company_currency
            vals['target_fob'] = self.tp_target_fob
            if target:
                vals['currency_id'] = target.id
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('New Costing'),
            'res_model': 'tp.techpack',
            'view_mode': 'form',
            'context': {f'default_{key}': value for key, value in vals.items() if value},
        }

    def action_tp_view_techpacks(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': self.env._('Tech Packs / Costings'),
            'res_model': 'tp.techpack',
            'views': [[False, 'list'], [False, 'form']],
            'domain': [('lead_id', '=', self.id)],
            'context': {'default_lead_id': self.id, 'default_partner_id': self.partner_id.commercial_partner_id.id},
        }
        if len(self.tp_techpack_ids) == 1:
            action.update(res_id=self.tp_techpack_ids.id, views=[[False, 'form']])
        return action

    def action_new_quotation(self):
        """sale_crm's "New Quotation": the inquiry's tech packs come along."""
        action = super().action_new_quotation()
        techpacks = self.tp_techpack_ids.filtered(lambda t: t.state not in ('cancel', 'superseded'))
        if techpacks:
            action.setdefault('context', {})
            action['context'] = dict(action['context'], default_techpack_ids=[Command.set(techpacks.ids)])
        return action


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    lead_id = fields.Many2one('crm.lead', string='Inquiry', index='btree_not_null', tracking=True,
                              check_company=True, copy=False,
                              help="Buyer inquiry (CRM) this costing answers.")


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        # quotation made from an inquiry: link its costings (once)
        for order in orders.filtered(lambda o: o.opportunity_id and not o.techpack_ids):
            techpacks = order.opportunity_id.tp_techpack_ids.filtered(
                lambda t: t.state not in ('cancel', 'superseded'))
            if techpacks:
                order.techpack_ids = [Command.set(techpacks.ids)]
        return orders

    def write(self, vals):
        result = super().write(vals)
        if 'techpack_ids' in vals:
            # a tech pack added to a quotation of an inquiry joins the inquiry
            for order in self.filtered('opportunity_id'):
                order.techpack_ids.filtered(lambda t: not t.lead_id).write({'lead_id': order.opportunity_id.id})
        return result
