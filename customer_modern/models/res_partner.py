"""Customer Modern: standard views for the pages of the Contacts app.

Read-only, on Odoo's own res.partner (no new table or field).
"""
from odoo import api, models

LIST_FIELDS = ['name', 'display_name', 'is_company', 'parent_id', 'email', 'phone', 'country_id',
               'city', 'create_date', 'user_id']


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ------------------------------------------------------------------
    # Standard views shown in the pages (by xml id; a missing one falls
    # back to the model's default view)
    # ------------------------------------------------------------------
    @api.model
    def customer_modern_view_ids(self):
        def ref(xmlid):
            record = self.env.ref(xmlid, raise_if_not_found=False)
            return record.id if record else False

        views = {
            'list': ref('base.view_partner_tree'),
            # directory cards and the profile page of this app (views/res_partner_views.xml),
            # Odoo's own views if they are missing
            'kanban': ref('customer_modern.res_partner_kanban_directory') or ref('base.res_partner_kanban_view'),
            'form': ref('customer_modern.view_partner_form_profile') or ref('base.view_partner_form'),
            'search': ref('base.view_res_partner_filter'),
            'activity': ref('mail.mail_activity_view_partner') or False,
        }
        ids = {}
        for prefix in ('contact', 'company', 'person', 'customer', 'vendor'):
            for view_type, view_id in views.items():
                ids[f'{prefix}_{view_type}'] = view_id
        return ids

    # ------------------------------------------------------------------
    # Directory header: how many records each page holds (user's own rights)
    # ------------------------------------------------------------------
    @api.model
    def customer_modern_directory_counts(self):
        has_ranks = 'customer_rank' in self._fields
        counts = {
            'contact': self.search_count([]),
            'company': self.search_count([('is_company', '=', True)]),
            'person': self.search_count([('is_company', '=', False)]),
        }
        if has_ranks:
            counts['customer'] = self.search_count([('customer_rank', '>', 0)])
            counts['vendor'] = self.search_count([('supplier_rank', '>', 0)])
        return counts
