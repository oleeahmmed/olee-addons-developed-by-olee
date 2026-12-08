{
    'name': 'Manufacturing Modern',
    'summary': 'A simple, modern workspace for the Odoo Manufacturing app — built only on the standard models',
    'description': """
Manufacturing Modern gives Odoo's Manufacturing app a clean, modern interface with
a left sidebar: manufacturing orders, bills of materials, unbuild
orders, work orders, work centers and products.
Adding, viewing and editing all use Odoo's own forms, with a modern look.

* No new app: it lives inside the Manufacturing app, which now opens straight on the records.
* No new tables or fields: every screen reads and writes mrp.production, mrp.bom,
  mrp.workorder, product.template... through Odoo's own views, wizards and methods.
* Order Tracking (by order no, buyer reference or production no) and section-to-section
  production on Odoo's own stock: sections are stock locations under Pre-Production, raw
  materials are issued with Pick Components (Manufacturing in 2 steps), goods move between
  sections with Inventory's Internal Transfer (scan the production orders on it), finished
  goods come from Produce and leave with the sales order's delivery.
* Rights, record rules, work orders, settings and reports are Odoo's own.
  Odoo's original Manufacturing menus stay available (sidebar groups and top-bar menus).
    """,
    'version': '19.0.2.0.0',
    'category': 'Manufacturing/Manufacturing',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'mrp', 'mail', 'sale_mrp', 'sale_stock', 'barcodes', 'inventory_modern'],
    'data': [
        'security/ir.model.access.csv',
        'views/floor_location_views.xml',
        'views/floor_picking_views.xml',
        'views/floor_production_views.xml',
        'views/floor_sale_views.xml',
        'report/floor_reports.xml',
        'views/mrp_modern_actions.xml',
        'views/mrp_modern_menus.xml',
        'views/floor_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'mrp_modern/static/src/js/sidebar/*.js',
            'mrp_modern/static/src/js/pages/*.js',
            'mrp_modern/static/src/js/floor/*.js',
            'mrp_modern/static/src/xml/*.xml',
            'mrp_modern/static/src/scss/*.scss',
        ],
    },
    'installable': True,
    'application': False,
}
