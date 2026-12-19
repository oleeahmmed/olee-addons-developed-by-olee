{
    'name': 'Modern Quality',
    'summary': 'Garment quality from order to shipment: buyer standard, incoming, fabric, cutting, '
               'inline, end-line, finishing, final AQL and packing — in the Modern Theme look',
    'description': """
Quality management for garment factories, laid out as the flow from order to shipment, on top of
Odoo Community's Sales, Inventory and Manufacturing, in the shared Modern Theme design.

1. Buyer Requirement & Quality Standard — a Quality Plan per order / style, copied from the
   buyer's standard: AQL (critical / major / minor), measurement chart (POM, tolerances),
   defect criteria (how the buyer rates each defect), testing requirements, checklists, DHU
   targets and packing rules. A flow tracker shows the 9 steps of the order at a glance.
2. Fabric & Accessories Incoming Inspection — each material of a receipt (fabric, thread,
   buttons, zippers, labels, packing material) on its own ISO 2859-1 sample.
3. Fabric Inspection & Testing — 4-point system roll by roll (points per 100 yd²), and the lab
   tests: GSM, shrinkage, colour fastness, spirality, pilling, pH, shade.
4. Cutting Quality Inspection — spreading, marker, panel cutting, numbering and bundling
   checklist, panel measurements, defective panels %.
5. Sewing Inline Quality — Traffic Light rounds per operator (green / yellow / red), DHU.
6. End-line Quality Inspection — hourly sheet: checked, defective, rework, rejects, DHU, FPY.
7. Finishing Quality Inspection — trimming, ironing, measurement, stains, appearance; DHU.
8. Final Inspection (AQL) — ISO 2859-1 sample of the shipment, Ac / Re per severity,
   measurements and garment tests.
9. Packing & Shipment Quality — carton audit (√ cartons): quantity, assortment, barcode,
   shipping marks, condition. The delivery is held until the final inspection and the
   packing check have passed (per plan, switchable).

A failed inspection opens a quality alert (CAPA: root cause by 6M, containment, corrective and
preventive action, disposition: rework, scrap, return to vendor) and can be re-inspected.
Compliance beside the flow: metal (needle) detector log with hourly calibration (Fe / non-Fe /
stainless test pieces, held garments), third-party inspections (SGS, Intertek, BV, QIMA, buyer
QA: booking, result, report, fee, re-inspection) and compliance audits (BSCI, WRAP, SMETA, fire /
electrical / structural, Higg, ZDHC, C-TPAT, buyer COC) with findings and the corrective action
plan (CAP) followed to verification; certificates expiring are flagged.

Overview dashboard, defect Pareto, pivot / graph analysis and printable reports.
    """,
    'version': '19.0.2.1.1',
    'category': 'Supply Chain/Quality',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'mail', 'product', 'stock', 'mrp', 'hr', 'sale_stock'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'data/defects.xml',
        'data/library.xml',
        'data/compliance_data.xml',
        'views/qm_config_views.xml',
        'views/qm_plan_views.xml',
        'views/qm_inspection_views.xml',
        'views/qm_alert_views.xml',
        'views/integration_views.xml',
        'views/qm_compliance_views.xml',
        'views/quality_modern_actions.xml',
        'views/quality_modern_menus.xml',
        'report/quality_reports.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'quality_modern/static/src/js/**/*',
            'quality_modern/static/src/xml/**/*',
        ],
        'web.report_assets_common': [
            'quality_modern/static/src/scss/quality_report.scss',
        ],
    },
    'installable': True,
    'application': True,
}
