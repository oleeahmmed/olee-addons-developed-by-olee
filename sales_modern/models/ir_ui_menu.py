from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _sales_modern_sync_invoice_menu(self):
        """Add an Invoices link when the Invoicing (account) app is installed.

        Uses Odoo\'s built-in customer invoices action; no custom behavior.
        Runs on install/upgrade so the menu appears only when account is available.
        """
        action = self.env.ref("account.action_move_out_invoice", raise_if_not_found=False)
        parent = self.env.ref("sales_modern.menu_sell", raise_if_not_found=False)
        if not action or not parent:
            return
        group = self.env.ref("account.group_account_readonly", raise_if_not_found=False)
        vals = {
            "name": "Invoices",
            "parent_id": parent.id,
            "action": f"ir.actions.act_window,{action.id}",
            "sequence": 4,
            "group_ids": [(6, 0, group.ids)] if group else [],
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
