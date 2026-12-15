"""Finishing: sewn bundles received, then thread trimming, ironing, folding and polybag counted
per style, colour and size (with rejects and alters)."""
from odoo import api, fields, models
from odoo.exceptions import UserError

from .constants import FINISH_PROCESSES


class GpFinishingEntry(models.Model):
    _name = 'gp.finishing.entry'
    _description = 'Finishing Output'
    _order = 'date desc, id desc'
    _check_company_auto = True

    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    process = fields.Selection(FINISH_PROCESSES, required=True, default='iron', index=True)
    section_id = fields.Many2one('qm.line', string='Section / Table',
                                 domain="[('line_type', 'in', ('finishing', 'packing'))]")
    techpack_id = fields.Many2one('tp.techpack', string='Style', required=True, index=True, check_company=True)
    style_no = fields.Char(related='techpack_id.style_no', store=True)
    sale_order_id = fields.Many2one('sale.order', string='Order', index='btree_not_null', check_company=True,
                                    domain="[('techpack_ids', 'in', techpack_id)]")
    colorway_id = fields.Many2one('tp.colorway', string='Colour', domain="[('techpack_id', '=', techpack_id)]")
    size_id = fields.Many2one('tp.size', string='Size')
    qty = fields.Integer('Good Pieces', required=True)
    reject_qty = fields.Integer('Rejected')
    alter_qty = fields.Integer('Sent for Alter', help="Pieces sent back to the sewing line for repair.")
    bundle_id = fields.Many2one('gp.bundle', string='Bundle', index='btree_not_null', readonly=True)
    user_id = fields.Many2one('res.users', string='Entered By', default=lambda self: self.env.user)
    note = fields.Char()

    @api.constrains('qty', 'reject_qty', 'alter_qty')
    def _check_qty(self):
        for entry in self:
            if min(entry.qty, entry.reject_qty, entry.alter_qty) < 0:
                raise UserError(self.env._("Finishing quantities cannot be negative."))

    @api.model
    def gp_finishing_scan(self, code):
        """Scan station "Finishing": a sewn bundle arrives at finishing."""
        bundle = self.env['gp.bundle'].search([('name', '=', (code or '').strip())], limit=1)
        try:
            if not bundle:
                raise UserError(self.env._("No bundle %s.", code))
            bundle.action_gp_receive_finishing()
        except UserError as error:
            return {'ok': False, 'message': str(error.args[0]) if error.args else str(error)}
        return {'ok': True,
                'message': self.env._("%(bundle)s · %(size)s · %(qty)s pcs received in finishing",
                                      bundle=bundle.name, size=bundle.size_id.name or '',
                                      qty=bundle.qty - bundle.reject_qty),
                'bundle': {'name': bundle.name, 'style': bundle.style_no or '', 'colour': bundle.colorway_id.name or '',
                           'size': bundle.size_id.name or '', 'qty': bundle.qty - bundle.reject_qty}}


class GpBundle(models.Model):
    _inherit = 'gp.bundle'

    def action_gp_receive_finishing(self):
        """Sewn bundles arrive at finishing: counted as received there."""
        for bundle in self:
            if bundle.state != 'sewn':
                states = dict(self._fields['state'].selection)
                raise UserError(self.env._("Bundle %(bundle)s is %(state)s, not sewn.",
                                           bundle=bundle.name, state=states.get(bundle.state)))
        self.write({'state': 'finishing', 'section': 'finishing'})
        self.env['gp.finishing.entry'].create([{
            'process': 'receive', 'techpack_id': b.techpack_id.id, 'sale_order_id': b.sale_order_id.id,
            'colorway_id': b.colorway_id.id, 'size_id': b.size_id.id, 'qty': b.qty - b.reject_qty,
            'bundle_id': b.id, 'company_id': b.company_id.id,
        } for b in self])
        return True


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    gp_finished_qty = fields.Integer('Finished (poly)', compute='_compute_gp_finishing')

    def _compute_gp_finishing(self):
        data = dict(self.env['gp.finishing.entry']._read_group(
            [('techpack_id', 'in', self.ids), ('process', '=', 'poly')], ['techpack_id'], ['qty:sum']))
        for tp in self:
            tp.gp_finished_qty = data.get(tp, 0)
