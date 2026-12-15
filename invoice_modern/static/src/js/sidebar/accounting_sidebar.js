import { registry } from "@web/core/registry";

/**
 * The Accounting app (invoice_modern.menu_acct_root) in the theme's sidebar.
 *
 * Sidebar: Journal Entries, Journal Items, Payments, Journals, then the Ledgers and
 * Financial Statements groups. Top bar: Reporting and Configuration.
 * Odoo's own accounting menus of the Invoicing app (Accounting, Review and the
 * accounting part of Configuration) are shown here instead: the theme hides them
 * from Invoicing while the user can open this app (modern_theme.moved_menus).
 */
const APP_XMLID = "invoice_modern.menu_acct_root";

const movedMenus = registry.category("modern_theme.moved_menus");
for (const xmlid of [
    "account.menu_finance_entries",
    "account.account_audit_menu",
    "account.account_account_menu",
]) {
    movedMenus.add(xmlid, APP_XMLID);
}

/** Font Awesome icon per menu xmlid (Odoo ships FA 4.7). Other addons may add entries. */
export const accountingIcons = registry.category("invoice_modern.accounting_icons");
for (const [xmlid, icon] of Object.entries({
    "invoice_modern.menu_acct_entries": "fa-book",
    "invoice_modern.menu_acct_items": "fa-list",
    "invoice_modern.menu_acct_payments": "fa-money",
    "invoice_modern.menu_acct_journals": "fa-th",
    "invoice_modern.menu_acct_ledgers": "fa-book",
    "invoice_modern.menu_acct_accounts": "fa-sitemap",
    "invoice_modern.menu_acct_general_ledger": "fa-book",
    "invoice_modern.menu_acct_partner_ledger": "fa-address-book-o",
    "invoice_modern.menu_acct_cash_book": "fa-university",
    "invoice_modern.menu_acct_statements": "fa-line-chart",
    "invoice_modern.menu_acct_trial_balance": "fa-balance-scale",
    "invoice_modern.menu_acct_profit_loss": "fa-line-chart",
    "invoice_modern.menu_acct_balance_sheet": "fa-columns",
    "invoice_modern.menu_acct_tax_report": "fa-percent",
    "invoice_modern.menu_acct_reporting": "fa-bar-chart",
    "invoice_modern.menu_acct_invoice_analysis": "fa-file-text-o",
    "invoice_modern.menu_acct_analytic_items": "fa-pie-chart",
    "invoice_modern.menu_acct_analytic_report": "fa-pie-chart",
    "invoice_modern.menu_acct_audit_trail": "fa-history",
    "invoice_modern.menu_acct_configuration": "fa-cog",
})) {
    accountingIcons.add(xmlid, icon);
}

registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "ac",
    ownPrefixes: ["invoice_modern."],
    secondary: new Set(["invoice_modern.menu_acct_reporting", "invoice_modern.menu_acct_configuration"]),
    order: [
        "invoice_modern.menu_acct_entries",
        "invoice_modern.menu_acct_items",
        "invoice_modern.menu_acct_payments",
        "invoice_modern.menu_acct_journals",
        "invoice_modern.menu_acct_ledgers",
        "invoice_modern.menu_acct_statements",
    ],
    icons: accountingIcons,
});
