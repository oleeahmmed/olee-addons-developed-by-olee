{
    'name': 'Sales Reports (Modern)',
    'summary': 'Ten sales analysis and operational reports (orders, customers, products, team, deliveries, profitability, outstanding, forecast) with Excel export',
    'description': """
Analysis & Reports for the Sales app, in the Modern Theme design (Sales ▸ Analysis & Reports):

* Sales Analysis, Customer Analysis, Product Analysis, Salesperson Performance,
  Sales Team Performance, Order Analysis, Delivery Analysis, Sales Profitability
  (powered by Odoo's sale_margin), Outstanding Sales (with AR ageing buckets),
  and Sales Forecast (weighted open quotations and optional CRM opportunities),
  plus Returns and Invoices detail/summary views.
* Details (line by line) or Summary (grouped by customer, salesperson, sales team,
  product, product category, warehouse, order, month or day).
* Export to Excel, print, and open any linked order, delivery, invoice, customer,
  product or opportunity directly from the table.
* No new tables: every report reads Odoo's own records (plus sales_modern targets)
  with record rules applied and profitability restricted to Sales Managers / Accounting.
    """,
    'version': '19.0.2.0.0',
    'category': 'Sales/Sales',
    'author': 'Your Name',
    'license': 'LGPL-3',
    'depends': ['sales_modern', 'sale_stock', 'sale_margin', 'account'],
    'data': [
        'views/sale_report_modern_actions.xml',
        'views/sale_report_modern_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sale_report_modern/static/src/scss/report_page.scss',
            'sale_report_modern/static/src/js/**/*.js',
            'sale_report_modern/static/src/xml/**/*.xml',
        ],
    },
    'installable': True,
    'application': False,
}
