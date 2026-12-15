# Modern Invoicing (`invoice_modern`)

A simple, modern workspace for Odoo 19's **Invoicing**, in the same design as the other
modern apps. It shows two apps on the home screen: **Invoicing** (opens on Invoices) and
**Accounting** (accountants only: Odoo's "Read-only" or "Show Full Accounting Features"
group; opens on Journal Entries). No new tables or fields: every screen uses Odoo's own `account.move` /
`account.payment` views, forms, wizards and reports. The app has no dashboards.

| Sidebar page | What it shows |
|---|---|
| Invoices | Odoo's own list, kanban and activity views with exactly the domains, default filters and defaults of Odoo's Invoicing menu |
| Bills | the same for vendor bills |
| Payments ▸ Received / Made | incoming and outgoing payments |
| Contacts ▸ Customers / Vendors | Odoo's partner lists (same actions as Odoo's menus) |
| Products ▸ For Sale / For Purchase | Odoo's product lists |
| More (top bar) | credit notes, refunds |
| Reporting, Configuration (top bar) | Odoo's own menus |

| Accounting app | What it shows |
|---|---|
| Journal Entries, Journal Items, Payments, Journals | Odoo's journal entries / items, all payments, journals overview |
| Ledgers | chart of accounts, general ledger, partner ledger, cash & bank book |
| Financial Statements | trial balance, profit & loss, balance sheet, tax report |
| Reporting (top bar) | invoice analysis, analytic items, analytic report, audit trail |
| Configuration (top bar) | settings, chart of accounts, taxes, journals, currencies, fiscal positions, payment terms, analytic accounts / plans |

While a user can open the Accounting app, Odoo's own Accounting and Review groups and the
accounting part of Invoicing ▸ Configuration are shown there, not in Invoicing
(`modern_theme.moved_menus`, see `static/src/js/sidebar/accounting_sidebar.js`).

Payments figures only show for users allowed to read payments. Rights, record rules,
journals, taxes, sequences and printed invoices are Odoo's own.
