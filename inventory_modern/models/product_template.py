"""Product Modern: standard views for the pages of the product catalog.

Read-only, on Odoo's own product.template (no new table or field).
"""
from odoo import api, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    # ------------------------------------------------------------------
    # Standard views shown in the pages (by xml id; a missing one falls
    # back to the model's default view)
    # ------------------------------------------------------------------
    @api.model
    def product_modern_view_ids(self):
        def ref(xmlid):
            record = self.env.ref(xmlid, raise_if_not_found=False)
            return record.id if record else False

        views = {
            'list': ref('product.product_template_tree_view'),
            # directory cards and the profile page of this app
            # (views/product_template_views.xml), Odoo's own views if missing
            'kanban': ref('inventory_modern.product_template_kanban_directory')
            or ref('product.product_template_kanban_view'),
            'form': ref('product.product_template_only_form_view'),
            'search': ref('product.product_template_search_view'),
            'activity': ref('product.product_template_view_activity') or False,
        }
        ids = {}
        for prefix in ('all', 'sale', 'purchase', 'goods', 'services', 'pos'):
            for view_type, view_id in views.items():
                ids[f'{prefix}_{view_type}'] = view_id
        return ids

    # ------------------------------------------------------------------
    # Directory header: how many records each page holds (user's own rights)
    # ------------------------------------------------------------------
    @api.model
    def product_modern_directory_counts(self):
        counts = {
            'all': self.search_count([]),
            'sale': self.search_count([('sale_ok', '=', True)]),
            'purchase': self.search_count([('purchase_ok', '=', True)]),
            'goods': self.search_count([('type', '=', 'consu')]),
            'services': self.search_count([('type', '=', 'service')]),
        }
        if 'available_in_pos' in self._fields:
            counts['pos'] = self.search_count([('available_in_pos', '=', True)])
        return counts
