{
    'name': 'Sales Modern',
    'summary': 'A modern Sales workspace with structured menus and a live dashboard — built on Odoo’s standard models',
    'description': """
Sales Modern gives Odoo's Sales app a clean, modern interface with a live dashboard
and a structured left sidebar for Overview, Sales Operations, Delivery & Fulfillment,
Sales Team and Customer Management, with Reporting and Configuration in the top bar.

* No separate app: Sales opens on the Sales Dashboard, then links into the records.
* Built on Odoo's own sale.order, sale.report, stock.picking, account.move and
  mail.activity models, plus focused models for customer groups, visits, complaints,
  order types, approval rules, sales targets and commissions.
* Rights, record rules, settings, mail templates, taxes, pricelists and invoicing
  are Odoo's own. Odoo's original Sales menus remain accessible.
    """,
    'version': '19.0.4.0.0',
    'category': 'Sales/Sales',
    'author': 'Your Name',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'sale_management', 'sale_stock', 'account', 'sales_team', 'mail', 'inventory_modern', 'customer_modern'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'views/report_layout.xml',
        'views/sales_modern_team_views.xml',
        'views/sm_customer_group_views.xml',
        'views/sm_customer_visit_views.xml',
        'views/sm_customer_complaint_views.xml',
        'views/sm_order_type_views.xml',
        'views/sm_approval_views.xml',
        'views/sm_sales_target_views.xml',
        'views/sm_commission_views.xml',
        'views/res_partner_views.xml',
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
