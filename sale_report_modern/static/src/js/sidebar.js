import { registry } from "@web/core/registry";
import { menuIcons } from "@sales_modern/js/sidebar/sidebar";

/** Sales ▸ Reports in the Sales sidebar: an own group (like Sell and Catalog), with icons. */
const sidebarApp = registry.category("modern_theme.sidebar_apps").get("sale.sale_menu_root", null);
if (sidebarApp && !sidebarApp.ownPrefixes.includes("sale_report_modern.")) {
    sidebarApp.ownPrefixes.push("sale_report_modern.");
}
for (const [xmlid, icon] of Object.entries({
    "sale_report_modern.menu_reports": "fa-bar-chart",
    "sale_report_modern.menu_report_orders": "fa-shopping-cart",
    "sale_report_modern.menu_report_deliveries": "fa-truck",
    "sale_report_modern.menu_report_returns": "fa-undo",
    "sale_report_modern.menu_report_invoices": "fa-file-text-o",
})) {
    menuIcons.add(xmlid, icon);
}
