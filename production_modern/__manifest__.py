{
    'name': 'Garment Production',
    'summary': 'Garment store and floor: fabric rolls (shade, width, GSM, 4-point), store requisitions and issue, '
               'store ledger and left over, cutting (marker, ratio, lay) and numbered bundles with bundle cards',
    'description': """
Garment production floor for Bangladesh factories, in the Modern Theme look.

* Floors: Fabric Store, Trims Store and Finished Goods (store stock) and Cutting, Sewing,
  Finishing (work in progress) in every warehouse.
* Fabric rolls are lots: shade, dye lot, width, GSM, length and weight entered on the receipt
  lines; the 4-point fabric inspection of Modern Quality fills each roll's points and result;
  laid and balance length from the cutting lays. Fabric material products are tracked by lot.
* Store requisitions: a floor asks for material (or loads what is in-house and not issued from
  the style's bookings), the manager approves, the store issues it with an internal transfer.
  The booking material status counts these issues (net of returns).
* Store ledger, material stock and left over by location.
* Cutting orders per style × colour: marker, size ratio from the tech pack, lay roll by roll
  (shade, plies, used yards and kg, end bits, balance), cut quantity by size, actual fabric
  consumption per dozen against the tech pack, cutting rejects; the TNA "Cutting" task closes.
* Bundles: per roll (one shade) and size, of N pieces, numbered pieces per size; bundle cards
  with barcode; lay sheet PDF. Cut quantity on the tech pack and the buyer order.
* Sewing lines (the lines of Modern Quality) with operators, helpers, working hours and how the
  hourly output is taken: bundle scan, written by the supervisor, or both.
* Line plan: style × line, plan quantity, target per hour / day from SMV × manpower × planned
  efficiency, end date on the company's working days, sewn and balance.
* Line board per line, day and style: hour rows with target, scanned, written, output, variance
  and efficiency; day efficiency (produced ÷ available minutes) and DHU from the end-line
  inspections of Modern Quality.
* Scan station: bundle cards scanned in at the start of the line and out at its end (one scan per
  bundle, undo for a wrong scan); line WIP; sewn quantity on the tech pack and the buyer order;
  the TNA "Sewing" task closes on the first output.
* Finishing: sewn bundles received in finishing (scan or from the bundle list), then thread
  trimming, ironing, folding and polybag counted per style, colour and size with rejects and
  alters; finishing status per style (pivot).
* Packing: packing list per buyer order and style; cartons made from what is left to pack, by
  the style's assortment (solid colour / solid size, size ratio, mixed); carton labels with
  barcode (scanned "packed" at the scan station); order check (ordered / listed / packed per
  colour × size); packing list PDF with CTN ranges, N.W., G.W. and CBM.
* Shipment: "Ship" puts the packed pieces on the order's delivery by colour × size variant;
  when it is validated the packing list is shipped and the TNA "Packing" / "Ex-factory" close.
* Export invoice (Modern Commercial) from packing lists: one line per order line (colour × size)
  with the packed pieces, cartons and CTN range, N.W., G.W. and CBM (totals equal the packing
  lists'); a packing list goes on one export invoice only.
    """,
    'version': '19.0.1.4.0',
    'category': 'Manufacturing/Garments',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'techpack_modern', 'quality_modern', 'commercial_modern', 'stock', 'mrp', 'hr'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'report/production_reports.xml',
        'report/packing_reports.xml',
        'report/dpr_report.xml',
        'views/stock_views.xml',
        'views/production_views.xml',
        'views/sewing_views.xml',
        'views/packing_views.xml',
        'views/commercial_views.xml',
        'views/dpr_views.xml',
        'views/production_actions.xml',
        'views/production_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'production_modern/static/src/js/**/*',
            'production_modern/static/src/xml/**/*',
        ],
    },
    'installable': True,
    'application': True,
}
