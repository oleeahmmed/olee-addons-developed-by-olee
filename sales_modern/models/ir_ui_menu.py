from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _mt_menu_requirements(self):
        """Hide menus backed by optional apps (such as CRM) when those apps are absent."""
        res = super()._mt_menu_requirements()
        res["sales_modern.menu_sales_stages"] = "crm.stage" in self.env
        return res

    @api.model
    def _sales_modern_sync_invoice_menu(self):
        """Keep the Invoices link under Sales Operations using Odoo's built-in action.

        Updated via code because existing installations store sales_modern.menu_invoices
        with noupdate=True, so parent/sequence/group changes apply cleanly on upgrade.
        """
        action = self.env.ref("account.action_move_out_invoice", raise_if_not_found=False)
        parent = self.env.ref("sales_modern.menu_operations", raise_if_not_found=False)
        if not action or not parent:
            return
        groups = self.env["res.groups"]
        for xmlid in ("account.group_account_readonly", "account.group_account_invoice"):
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if group:
                groups |= group
        vals = {
            "name": "Invoices",
            "parent_id": parent.id,
            "action": f"ir.actions.act_window,{action.id}",
            "sequence": 7,
            "group_ids": [(6, 0, groups.ids)] if groups else [],
        }
        existing = self.env.ref("sales_modern.menu_invoices", raise_if_not_found=False)
        if existing:
            existing.write(vals)
        else:
            menu = self.create(vals)
            self.env["ir.model.data"].create({
                "name": "menu_invoices",
                "module": "sales_modern",
                "model": "ir.ui.menu",
                "res_id": menu.id,
                "noupdate": True,
            })
