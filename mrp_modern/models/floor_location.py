from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockLocation(models.Model):
    _inherit = 'stock.location'

    floor_section = fields.Boolean(
        'Production Section', index=True,
        help="A floor or department of the factory. Manufacturing Orders are in it when it is their "
             "Components Location: their raw materials (the work in progress) are stocked there.")
    floor_sequence = fields.Integer('Section Order', default=10)
    floor_production_count = fields.Integer('Production Orders here', compute='_compute_floor_production_count')

    def _compute_floor_production_count(self):
        data = dict(self.env['mrp.production']._read_group(
            [('location_src_id', 'in', self.ids), ('state', 'in', ('confirmed', 'progress', 'to_close'))],
            ['location_src_id'], ['__count']))
        for location in self:
            location.floor_production_count = data.get(location, 0)

    @api.model
    def _floor_warehouse(self, company=None):
        company = company or self.env.company
        return self.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # a new section goes under the warehouse's Pre-Production location: Odoo's raw
            # material issue (Pick Components) can then bring components into it
            if vals.get('floor_section') and not vals.get('location_id'):
                company = self.env['res.company'].browse(vals.get('company_id')) if vals.get('company_id') else None
                warehouse = self._floor_warehouse(company)
                if warehouse:
                    vals['location_id'] = (warehouse.pbm_loc_id or warehouse.view_location_id).id
                vals.setdefault('usage', 'internal')
        return super().create(vals_list)

    @api.model
    def action_floor_enable_two_steps(self):
        """Manufacturing in 2 steps (Pick components then manufacture) for the company's warehouses."""
        warehouses = self.env['stock.warehouse'].search([('company_id', 'in', self.env.companies.ids),
                                                         ('manufacture_steps', '=', 'mrp_one_step')])
        if not warehouses:
            raise UserError(_("Raw material issue (Pick components then manufacture) is already on."))
        warehouses.write({'manufacture_steps': 'pbm'})
        sections = self.search([('floor_section', '=', True)])
        for section in sections:
            warehouse = section.warehouse_id
            if warehouse.pbm_loc_id and section.location_id != warehouse.pbm_loc_id and \
                    not section.location_id.floor_section and section.location_id == warehouse.view_location_id:
                section.location_id = warehouse.pbm_loc_id
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}
