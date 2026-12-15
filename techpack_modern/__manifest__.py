{
    'name': 'Tech Pack',
    'summary': 'Garment tech packs for Bangladesh export factories: spec sheet with grading, fabric & trims, '
               'construction with SMV, colourways & lab dips, artwork, packing, samples and FOB costing',
    'description': """
Tech Pack management for garment factories and buying houses, in the Modern Theme look.

* Style: buyer, brand, season, department, garment type, fabric type, fit, wash, front / back /
  detail sketches, composition and care.
* Spec sheet: points of measure × sizes, tolerances, grade per size, key measurements, base
  size; "Grade from base" fills every size, "Load template" brings the garment type's POMs.
* Fabric & trims (BOM): fabric, trims, thread, labels, packing with placement, composition,
  construction, GSM, cuttable width, supplier, consumption per dozen or per piece, wastage,
  unit price and cost per dozen; trim approvals.
* Construction: operations by section, machine (SNLS, overlock, flatlock, kansai…), seam,
  SPI, thread and SMV.
* Colourways with Pantone / TCX and lab dip approval; artwork & embellishment (print,
  embroidery, wash, labels, hangtags) with strike-off approval.
* Labels & packing: folding, polybag, pcs per carton, carton size, assortment, shipping mark.
* FOB cost sheet the Bangladesh way: fabric and trims per dozen, CM = SMV × CPM × 12 ÷
  efficiency, wash, print, testing, freight, commercial %, profit % → FOB per dozen and piece,
  against the buyer's target price.
* Samples: proto, fit, size set, SMS, photo, PP, TOP, shipment and test samples, with due
  dates, courier / AWB, buyer comments and resubmission rounds.
* Revisions (Rev 0, 1, 2…), workflow Development → Review → Sent to buyer → Approved →
  Production, links to sales orders and the style product, PDF tech pack and cost sheet.
* Library: 5 garment types (T-shirt, polo, hoodie, woven shirt, 5-pocket jeans) with POMs,
  grading, operations with SMV and materials; size ranges, seasons and machine types.
* Quality: "Quality Plan" on an approved tech pack makes a Modern Quality plan with the buyer,
  style, quantity, colours, sizes and the spec sheet as the measurement chart (every point of
  measure × size with its tolerances), so cutting, finishing and final inspections measure
  against the approved tech pack.
* Garment ERP layer (only with this app, so Modern Sales / Purchase / Inventory stay generic):
  garment fields on products (item type, style, buyer, season, HS code, fabric GSM / width /
  construction, yarn count, trim type, nominated supplier), contacts (buyer code, agent and
  commission, consignees, notify parties, payment mode, supplier category, BIN / TIN, lead time,
  rating), sales orders (job no., buyer PO, projection / confirmed, ex-factory and shipment
  schedule, tolerance, agent commission, produced and shipped status) and purchase orders
  (booking, style, buyer orders, in-house date, colour / GSM / width on the lines).
* Style product with one variant per colour × size; Odoo bill of materials from the tech pack
  (materials per piece with wastage, body-colour fabric per colour variant, operations with SMV);
  sales order lines from the colour × size breakdown at the costed FOB.
* Material booking: fabric, trims, yarn and subcontract services (knitting, dyeing, AOP) from the
  BOM × breakdown; main / short / sample bookings, purchase orders from the bookings and the
  material status of each style (required, booked, ordered, in-house, issued, left over).
* A confirmed sales order gives its tech packs the TNA plan and the quality plan by themselves.
* Order costing: a confirmed garment order gets its own analytic account (plan "Garment Orders");
  its lines, invoices and the material purchases of its bookings carry it, so the order P&L
  (revenue, costs, margin) reads from the analytic items.
* Buyer inquiry funnel on CRM: inquiry → costing (tech pack from the lead) → quoted → ordered /
  lost, with style, quantity, target FOB and ship date on the lead; quotations made from the lead
  take its tech packs along.
    """,
    'version': '19.0.1.5.0',
    'category': 'Manufacturing/Garments',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'mail', 'product', 'uom', 'sale', 'quality_modern',
                'purchase_stock', 'mrp', 'sale_mrp', 'crm', 'sale_crm'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'data/library.xml',
        'data/tna.xml',
        'data/garment_data.xml',
        'views/tp_techpack_views.xml',
        'views/tp_sample_views.xml',
        'views/tp_config_views.xml',
        'views/tp_quality_views.xml',
        'views/tp_tna_views.xml',
        'views/tp_booking_views.xml',
        'views/garment_views.xml',
        'views/garment_crm_views.xml',
        'views/techpack_modern_actions.xml',
        'views/techpack_modern_menus.xml',
        'report/techpack_reports.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'techpack_modern/static/src/js/**/*',
            'techpack_modern/static/src/xml/**/*',
        ],
    },
    'installable': True,
    'application': True,
}
