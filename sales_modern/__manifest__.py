{
    'name': 'Sales Modern',
    'summary': 'A modern Sales workspace with a premium overview — built on Odoo’s standard models',
    'description': """
Sales Modern gives Odoo's Sales app a clean, modern interface with a premium live
overview and a left sidebar for quotations, sales orders, invoicing, customers,
products and teams. The overview summarizes the active company's pipeline, bookings,
follow-ups and top performers; record work uses Odoo's own forms and modern pages.

* No separate app: Sales opens on the overview, then links into the records.
* No new tables or fields: the overview reads sale.order and sale.report; record
  screens use Odoo's own views, wizards and methods.
* Rights, record rules, settings, mail templates, taxes, pricelists and invoicing
  are Odoo's own. Odoo's original Sales menus stay available in the sidebar.
    """,
    'version': '19.0.2.1.6',
    'category': 'Sales/Sales',
    'author': 'Your Name',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'sale_management', 'sales_team', 'mail', 'inventory_modern', 'customer_modern'],
    'data': [
        'views/report_layout.xml',
        'views/sales_modern_team_views.xml',
        'views/sale_order_views.xml',
        'views/sales_modern_actions.xml',
        'views/sales_modern_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sales_modern/static/src/js/sidebar/*.js',
            'sales_modern/static/src/js/pages/*.js',
            'sales_modern/static/src/js/fields/*.js',

            'sales_modern/static/src/xml/*.xml',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
