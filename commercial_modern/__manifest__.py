{
    'name': 'Commercial',
    'summary': 'Garment export commercial for Bangladesh: master LC / sales contract, PI, back-to-back LC, '
               'UD / UP, EXP, commercial invoice, packing list, B/L, bank submission, realization, cash incentive',
    'description': """
Commercial (export & import) for Bangladesh garment factories, in the Modern Theme look.

* Export LC / Sales Contract: buyer, issuing and lien bank, value with tolerance, payment at sight
  or usance with tenor, incoterm, ports, last shipment and expiry dates, amendments (value and
  dates), linked buyer orders. Position: order value, back-to-back limit (e.g. 75%), BTB opened
  and available, shipped, balance to ship, realized.
* Proforma invoices from fabric, yarn, trims and service suppliers, checked against the purchase
  orders ("Register PI" on a confirmed purchase order).
* Back-to-back LCs opened on the PIs of one supplier against one export LC; the BTB limit of the
  export LC cannot be passed. Acceptance, maturity (acceptance + tenor) and payment.
* UD / UP (BGMEA, BKMEA, BEPZA): application, approval, amendments, the BTB LCs covered and the
  value addition.
* Export invoices: goods from the buyer orders (what is still to ship), cartons, net / gross
  weight, CBM; EXP and shipping bill; forwarder, vessel, container, ETD / ETA, B/L or AWB;
  certificate of origin; documents to the bank, discrepancies, acceptance, maturity, realization
  with bank charges, short realization and BDT value. Commercial invoice and packing list PDFs;
  Odoo customer invoice from the shipment.
* Cash incentive claims on the realized invoices: net FOB × rate, audit, receipt.
    """,
    'version': '19.0.1.0.1',
    'category': 'Sales/Commercial',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'mail', 'sale', 'purchase', 'account'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'views/cm_export_lc_views.xml',
        'views/cm_import_views.xml',
        'views/cm_export_invoice_views.xml',
        'views/cm_config_views.xml',
        'views/order_views.xml',
        'views/commercial_modern_actions.xml',
        'views/commercial_modern_menus.xml',
        'report/commercial_reports.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'commercial_modern/static/src/js/**/*',
        ],
    },
    'installable': True,
    'application': True,
}
