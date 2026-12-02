{
    'name': 'Modern Contacts',
    'summary': 'A simple, modern workspace for the Odoo Contacts app — built only on the standard models',
    'description': """
Modern Contacts gives Odoo's Contacts app a clean, modern interface with a left sidebar:
all contacts, companies, people, customers and vendors, shown as a contact directory
(header with a tab and count per page, profile cards) and a profile page per contact.
Adding, viewing and editing all use Odoo's own contact form, with a modern look.

* No new app: it lives inside the Contacts app, which now opens straight on the records.
* No new tables or fields: every screen reads and writes res.partner through Odoo's
  own views and methods.
* Sales, purchase and invoicing figures only show when those apps are installed and
  the user may see them. Customers / Vendors pages need Invoicing.
* Rights, record rules and settings are Odoo's own; Odoo's Configuration menu stays
  available in the sidebar.
    """,
    'version': '19.0.1.1.0',
    'category': 'Sales/CRM',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'contacts', 'mail'],
    'data': [
        'views/res_partner_views.xml',
        'views/customer_modern_actions.xml',
        'views/customer_modern_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'customer_modern/static/src/js/sidebar/*.js',
            'customer_modern/static/src/js/pages/*.js',
            'customer_modern/static/src/js/directory/*.js',
            'customer_modern/static/src/xml/*.xml',
        ],
    },
    'installable': True,
    'application': False,
}
