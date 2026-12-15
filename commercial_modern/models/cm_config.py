from odoo import fields, models


class CmPort(models.Model):
    _name = 'cm.port'
    _description = 'Port'
    _order = 'sequence, name'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=False)
    code = fields.Char(help='UN/LOCODE, e.g. BDCGP')
    kind = fields.Selection([('sea', 'Sea port'), ('air', 'Airport'), ('land', 'Land port'), ('icd', 'ICD / River')],
                            default='sea', required=True)
    country_id = fields.Many2one('res.country', default=lambda self: self.env.ref('base.bd', raise_if_not_found=False))
    active = fields.Boolean(default=True)


class ResCompany(models.Model):
    _inherit = 'res.company'

    cm_btb_limit_pct = fields.Float('Back-to-Back Limit %', default=75.0,
                                    help='Back-to-back LCs may use up to this share of an export LC value.')
    cm_incentive_rate = fields.Float('Cash Incentive %', default=1.0,
                                     help='Default cash incentive rate on the eligible realized FOB value.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    cm_btb_limit_pct = fields.Float(related='company_id.cm_btb_limit_pct', readonly=False)
    cm_incentive_rate = fields.Float(related='company_id.cm_incentive_rate', readonly=False)


class ResBank(models.Model):
    _inherit = 'res.bank'

    cm_branch = fields.Char('Branch')
    cm_ad_code = fields.Char('AD Code', help='Authorised Dealer branch code (Bangladesh Bank)')
    cm_routing_no = fields.Char('Routing No.')
