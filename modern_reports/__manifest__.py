{
    'name': 'Modern Reports',
    'summary': 'Garment-industry print design: quotations, sales and purchase orders, invoices, delivery challans, production orders and BoM sheets',
    'description': """
One print design, built for garment and accessories factories, for every business document:

* Quotation, Sales Order, Pro-Forma, RFQ, Purchase Order, Invoice / Bill / Credit Note;
* Delivery Challan (also receipts and internal transfers) with a barcode and boxes for vehicle,
  driver and cartons to fill by hand;
* Production Order with the required materials, issue / return / wastage columns and the
  operations, plus a Bill of Materials sheet.

Layout: company and document number box, party and order-terms boxes (Buyer PO, delivery date,
payment terms...), item table with item code and unit, total quantity, amount in words
(lakh / crore for BDT and INR), terms, totals, and four signature boxes.

Uninstall to get the standard Odoo layouts back.

Colours, font and background follow the Modern Reports settings (or Odoo's Document Layout, or the
Modern Theme brand colour). Empty item rows fill the page so totals and signatures always sit at the
bottom of the last page.

Design options: item table borders, table header, title style, row spacing, text size, page frame,
line numbers, amount in words, payment cards, signature lines.

Settings > Invoicing > Modern Reports.
    """,
    'version': '19.0.3.1.1',
    'category': 'Accounting/Accounting',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['account', 'sale', 'purchase', 'stock', 'mrp'],
    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'report/paperformat.xml',
        'report/layout.xml',
        'report/report_overrides.xml',
        'report/mrp_reports.xml',
        'views/payment_method_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        # preview HTML loads the common bundle, the PDF body loads the pdf bundle: both need it
        'web.report_assets_common': [
            'modern_reports/static/src/scss/modern_reports.scss',
            'modern_reports/static/src/js/page_fill.js',
        ],
        'web.report_assets_pdf': [
            'modern_reports/static/src/js/page_fill.js',
        ],
    },
    'installable': True,
    'application': False,
}
