import { registry } from "@web/core/registry";

/**
 * Sales in the theme's sidebar.
 *
 * Modern Theme draws one sidebar for every app from Odoo's own menus (so groups,
 * settings and installed modules always decide what is shown). Following the theme's
 * convention:
 *   - Groups 1–5 live in the left sidebar: Overview, Sales Operations,
 *     Delivery & Fulfillment, Sales Team, and Customer Management.
 *   - Groups 6–7 live in the top bar: Reporting / Reports and Configuration
 *     (Odoo's remaining Configuration entries merge right beneath our setup items).
 *   - Leftover Odoo groups (e.g. Orders to Upsell, Product Variants, MRP Order
 *     Tracking) stay accessible in the top bar under "More".
 */
const APP_XMLID = "sale.sale_menu_root";

// Merge Odoo's Configuration subtree into our single Configuration dropdown.
const MERGE_INTO = {
    "sale.menu_sale_config": "sales_modern.menu_config",
};

const SIDEBAR_ORDER = [
    "sales_modern.menu_overview_group",
    "sales_modern.menu_operations",
    "sales_modern.menu_delivery",
    "sales_modern.menu_team",
    "sales_modern.menu_customer_mgmt",
];

const GROUP_CHILD_ORDER = {
    "sales_modern.menu_overview_group": [
        "sales_modern.menu_overview",
        "sales_modern.menu_activities",
    ],
    "sales_modern.menu_operations": [
        "sales_modern.menu_quotations",
        "sales_modern.menu_orders",
        "sales_modern.menu_customers",
        "sales_modern.menu_products",
        "sales_modern.menu_pricelists",
        "sales_modern.menu_to_invoice",
        "sales_modern.menu_invoices",
    ],
    "sales_modern.menu_delivery": [
        "sales_modern.menu_deliveries",
        "sales_modern.menu_pending_deliveries",
        "sales_modern.menu_partial_deliveries",
        "sales_modern.menu_sales_returns",
    ],
    "sales_modern.menu_team": [
        "sales_modern.menu_salespeople",
        "sales_modern.menu_teams",
        "sales_modern.menu_sales_targets",
        "sales_modern.menu_team_activities",
        "sales_modern.menu_commissions",
    ],
    "sales_modern.menu_customer_mgmt": [
        "sales_modern.menu_customer_followups",
        "sales_modern.menu_customer_visits",
        "sales_modern.menu_customer_complaints",
        "sales_modern.menu_customer_groups",
        "sales_modern.menu_customer_credit",
    ],
    "sales_modern.menu_config": [
        "sales_modern.menu_config_settings",
        "sales_modern.menu_config_teams",
        "sales_modern.menu_order_types",
        "sales_modern.menu_payment_terms",
        "sales_modern.menu_sales_stages",
        "sales_modern.menu_approval_rules",
        "sales_modern.menu_commission_plans",
    ],
};

// In the top bar (not the sidebar): Reporting and Configuration.
const SECONDARY = new Set(["sale.menu_sale_report", "sales_modern.menu_config", "sale.menu_sale_config"]);

// Odoo entries already shown by a Sales Modern page on the same records.
const REPLACED = new Set([
    "sale.menu_sale_quotations",
    "sale.menu_sale_order",
    "sale.res_partner_menu",
    "sale.menu_sale_order_invoice",
    "sale.menu_product_template_action",
    "sale.menu_products",
    "sale.menu_product_pricelist_main",
    "sale.report_sales_team",
    "sale.sales_team_config",
    "sale.menu_sale_general_settings",
]);

// Where a pinned / recent shortcut of a replaced entry should go instead: the same
// page, opened on its own records (Odoo's "Quotations" action starts on "My Quotations",
// which hides quotations owned by another salesperson).
const REPLACEMENTS = {
    "sale.menu_sale_quotations": "sales_modern.menu_quotations",
    "sale.menu_sale_order": "sales_modern.menu_orders",
    "sale.menu_sale_order_invoice": "sales_modern.menu_to_invoice",
    "sale.res_partner_menu": "sales_modern.menu_customers",
    "sale.menu_product_template_action": "sales_modern.menu_products",
    "sale.menu_products": "sales_modern.menu_products",
    "sale.menu_product_pricelist_main": "sales_modern.menu_pricelists",
    "sale.report_sales_team": "sales_modern.menu_teams",
    "sale.sales_team_config": "sales_modern.menu_config_teams",
    "sale.menu_sale_general_settings": "sales_modern.menu_config_settings",
};

/** Font Awesome icon per menu xmlid (Odoo ships FA 4.7). Other addons may add entries. */
export const menuIcons = registry.category("sales_modern.menu_icons");
for (const [xmlid, icon] of Object.entries({
    // 1. Overview
    "sales_modern.menu_overview_group": "fa-th-large",
    "sales_modern.menu_overview": "fa-line-chart",
    "sales_modern.menu_activities": "fa-clock-o",
    // 2. Sales Operations
    "sales_modern.menu_operations": "fa-shopping-cart",
    "sales_modern.menu_quotations": "fa-file-text-o",
    "sales_modern.menu_orders": "fa-shopping-cart",
    "sales_modern.menu_customers": "fa-address-book-o",
    "sales_modern.menu_products": "fa-cube",
    "sales_modern.menu_pricelists": "fa-tags",
    "sales_modern.menu_to_invoice": "fa-file-text",
    "sales_modern.menu_invoices": "fa-file-text-o",
    // 3. Delivery & Fulfillment
    "sales_modern.menu_delivery": "fa-truck",
    "sales_modern.menu_deliveries": "fa-truck",
    "sales_modern.menu_pending_deliveries": "fa-hourglass-half",
    "sales_modern.menu_partial_deliveries": "fa-adjust",
    "sales_modern.menu_sales_returns": "fa-undo",
    // 4. Sales Team
    "sales_modern.menu_team": "fa-users",
    "sales_modern.menu_salespeople": "fa-user",
    "sales_modern.menu_teams": "fa-users",
    "sales_modern.menu_sales_targets": "fa-bullseye",
    "sales_modern.menu_team_activities": "fa-tasks",
    "sales_modern.menu_commissions": "fa-percent",
    // 5. Customer Management
    "sales_modern.menu_customer_mgmt": "fa-handshake-o",
    "sales_modern.menu_customer_followups": "fa-phone",
    "sales_modern.menu_customer_visits": "fa-map-marker",
    "sales_modern.menu_customer_complaints": "fa-exclamation-triangle",
    "sales_modern.menu_customer_groups": "fa-object-group",
    "sales_modern.menu_customer_credit": "fa-credit-card",
    // 7. Configuration
    "sales_modern.menu_config": "fa-cog",
    "sales_modern.menu_config_settings": "fa-cog",
    "sales_modern.menu_config_teams": "fa-users",
    "sales_modern.menu_order_types": "fa-sitemap",
    "sales_modern.menu_payment_terms": "fa-calendar-check-o",
    "sales_modern.menu_sales_stages": "fa-list-ol",
    "sales_modern.menu_approval_rules": "fa-check-square-o",
    "sales_modern.menu_commission_plans": "fa-sliders",
    // Odoo's own Sales menus
    "sale.menu_sale_quotations": "fa-file-text-o",
    "sale.menu_sale_order": "fa-shopping-cart",
    "sale.report_sales_team": "fa-users",
    "sale.res_partner_menu": "fa-address-book-o",
    "sale.menu_sale_order_invoice": "fa-file-text",
    "sale.menu_sale_order_upselling": "fa-level-up",
    "sale.menu_product_template_action": "fa-cube",
    "sale.menu_products": "fa-cubes",
    "sale.menu_product_pricelist_main": "fa-tags",
    "sale.menu_reporting_sales": "fa-bar-chart",
    "sale.menu_reporting_salespeople": "fa-user",
    "sale.menu_reporting_product": "fa-cube",
    "sale.menu_reporting_customer": "fa-address-book-o",
    "sale.menu_sale_general_settings": "fa-cog",
    "sale.sales_team_config": "fa-users",
    "sale.menu_tag_config": "fa-tag",
    "sale.menu_product_attribute_action": "fa-sliders",
    "sale.menu_product_combos": "fa-th-list",
    "sale.menu_product_categories": "fa-sitemap",
    "sale.menu_product_tags": "fa-tags",
    "sale.menu_product_uom_form_action": "fa-balance-scale",
    "sale.payment_provider_menu": "fa-credit-card",
    "sale.payment_method_menu": "fa-money",
    "sale.sale_menu_config_activity_type": "fa-th",
    "sale.sale_menu_config_activity_plan": "fa-tasks",
    "sale_management.sale_order_template_menu": "fa-clone",
    "sale_pdf_quote_builder.sale_menu_quotation_document_action": "fa-file-pdf-o",
    "sale.payment_token_menu": "fa-key",
    "sale.payment_transaction_menu": "fa-exchange",
})) {
    menuIcons.add(xmlid, icon);
}

// Keep ownPrefixes as a mutable array: sale_report_modern appends its prefix to it.
registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "ss",
    ownPrefixes: ["sales_modern."],
    mergeInto: MERGE_INTO,
    order: SIDEBAR_ORDER,
    childOrder: GROUP_CHILD_ORDER,
    replaced: REPLACED,
    replacements: REPLACEMENTS,
    secondary: SECONDARY,
    icons: menuIcons,
});
