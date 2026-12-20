{
    'name': 'Modern Purchase',
    'summary': 'A simple, modern workspace for the Odoo Purchase app — built only on the standard models',
    'description': """
Modern Purchase gives Odoo's Purchase app a clean, modern interface with a left sidebar:
requests for quotation, purchase orders, orders to bill, vendors and products.
Adding, viewing and editing all use Odoo's own forms, with a modern look.

* No new app: it lives inside the Purchase app, which now opens straight on the records.
* No new tables or fields: every screen reads and writes purchase.order, res.partner,
  product.template... through Odoo's own views, wizards and methods.
* Rights, record rules, settings, mail templates and invoicing are Odoo's own.
  Odoo's original Purchase menus stay available in the sidebar.
    """,
    'version': '19.0.2.4.1',
    'category': 'Inventory/Purchase',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'purchase', 'mail', 'inventory_modern', 'customer_modern'],
    'data': [
        'views/purchase_order_views.xml',
        'views/purchase_modern_actions.xml',
        'views/purchase_modern_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'purchase_modern/static/src/js/sidebar/*.js',
            'purchase_modern/static/src/js/pages/*.js',
            'purchase_modern/static/src/xml/*.xml',
        ],
    },
    'installable': True,
    'application': False,
}
