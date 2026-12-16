import { registry } from "@web/core/registry";
import { menuIcons } from "@sales_modern/js/sidebar/sidebar";

/** Sales ▸ Analysis & Reports (top bar): registers prefix, menu order, and icons. */
const sidebarApp = registry.category("modern_theme.sidebar_apps").get("sale.sale_menu_root", null);
if (sidebarApp) {
    if (!sidebarApp.ownPrefixes.includes("sale_report_modern.")) {
        sidebarApp.ownPrefixes.push("sale_report_modern.");
    }
    if (sidebarApp.childOrder) {
        sidebarApp.childOrder["sale_report_modern.menu_reports"] = [
            "sale_report_modern.menu_report_sales",
            "sale_report_modern.menu_report_customers",
            "sale_report_modern.menu_report_products",
            "sale_report_modern.menu_report_salespersons",
            "sale_report_modern.menu_report_teams",
            "sale_report_modern.menu_report_orders",
            "sale_report_modern.menu_report_deliveries",
            "sale_report_modern.menu_report_profitability",
            "sale_report_modern.menu_report_outstanding",
            "sale_report_modern.menu_report_forecast",
            "sale_report_modern.menu_report_returns",
            "sale_report_modern.menu_report_invoices",
        ];
    }
}
for (const [xmlid, icon] of Object.entries({
    "sale_report_modern.menu_reports": "fa-bar-chart",
    "sale_report_modern.menu_report_sales": "fa-bar-chart",
    "sale_report_modern.menu_report_customers": "fa-address-book-o",
    "sale_report_modern.menu_report_products": "fa-cube",
    "sale_report_modern.menu_report_salespersons": "fa-user",
    "sale_report_modern.menu_report_teams": "fa-users",
    "sale_report_modern.menu_report_orders": "fa-shopping-cart",
    "sale_report_modern.menu_report_deliveries": "fa-truck",
    "sale_report_modern.menu_report_profitability": "fa-balance-scale",
    "sale_report_modern.menu_report_outstanding": "fa-clock-o",
    "sale_report_modern.menu_report_forecast": "fa-line-chart",
    "sale_report_modern.menu_report_returns": "fa-undo",
    "sale_report_modern.menu_report_invoices": "fa-file-text-o",
})) {
    menuIcons.add(xmlid, icon);
}
