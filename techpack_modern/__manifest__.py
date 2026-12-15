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
    """,
    'version': '19.0.1.0.0',
    'category': 'Manufacturing/Garments',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'mail', 'product', 'uom', 'sale'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'data/library.xml',
        'views/tp_techpack_views.xml',
        'views/tp_sample_views.xml',
        'views/tp_config_views.xml',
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
