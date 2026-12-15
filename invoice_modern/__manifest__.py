{
    'name': 'Modern Invoicing',
    'summary': 'A simple, modern workspace for the Odoo Invoicing app — built only on the standard models',
    'description': """
Modern Invoicing adds two apps to the home screen, both with a clean, modern
interface and a left sidebar:

* Invoicing: Invoices, Bills, Payments (received / made), Contacts (customers /
  vendors) and Products (for sale / for purchase). Credit notes and refunds stay
  one click away in the top bar.
* Accounting (accountants only): Journal Entries, Journal Items, Payments, Journals,
  Ledgers (chart of accounts, general ledger, partner ledger, cash & bank book) and
  Financial Statements (trial balance, P&L, balance sheet, tax report); Reporting
  (invoice analysis, analytic, audit trail) and Configuration (taxes, journals,
  currencies, fiscal positions, payment terms…) in the top bar.

Adding, viewing and editing all use Odoo's own invoice, payment and journal forms,
with a modern look.

* No dashboards: the app goes straight to the records.
* No new tables or fields: every screen reads and writes account.move and
  account.payment through Odoo's own views, wizards and methods.
* Rights, record rules, journals, taxes, settings and reports are Odoo's own.
  Odoo's Reporting and Configuration menus stay available in the top bar.
    """,
    'version': '19.0.1.3.0',
    'category': 'Accounting/Accounting',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'account', 'mail', 'inventory_modern', 'customer_modern'],
    'data': [
        'security/invoice_modern_groups.xml',
        'views/invoice_modern_actions.xml',
        'views/payment_method_views.xml',
        'views/invoice_modern_accounting_actions.xml',
        'views/invoice_modern_menus.xml',
        'views/invoice_modern_accounting_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'invoice_modern/static/src/js/sidebar/*.js',
            'invoice_modern/static/src/js/pages/*.js',
        ],
    },
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
