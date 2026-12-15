{
    'name': 'Sales Reports (Modern)',
    'summary': 'Sales order, delivery, return and invoice reports, in detail or summary, between two dates',
    'description': """
Reports of the Sales app, in the Modern Theme design: one page in Sales ▸ Reports.

* Sales Orders, Deliveries, Returns and Invoices of sales orders.
* Details (line by line) or Summary (totalled by customer, salesperson, sales team,
  product, product category, warehouse, order, month or day).
* Between two dates, filtered by customer, salesperson, team, product, category,
  warehouse, order and status. Submit and the report comes as a table.
* Export to Excel, print, open any order / delivery / invoice from the table.
* No new tables: the reports read Odoo's own orders, stock moves and invoices.
  Record rules apply to the orders a user may see.
    """,
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'author': 'Your Name',
    'license': 'LGPL-3',
    'depends': ['sales_modern', 'sale_stock', 'account'],
    'data': [
        'views/sale_report_modern_actions.xml',
        'views/sale_report_modern_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sale_report_modern/static/src/js/**/*.js',
            'sale_report_modern/static/src/xml/**/*.xml',
        ],
    },
    'installable': True,
    'application': False,
}
