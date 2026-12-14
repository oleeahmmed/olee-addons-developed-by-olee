{
    'name': 'Modern Quality',
    'summary': 'Quality management for garment factories: AQL inspections, fabric 4-point, '
               'inline DHU, quality checks and CAPA alerts — in the Modern Theme look',
    'description': """
Quality management for apparel / garment factories (and any manufacturer or trader), on top of
Odoo Community's Inventory and Manufacturing, in the shared Modern Theme design.

* AQL inspections (ISO 2859-1 / ANSI Z1.4): incoming trims, pre-final and final / pre-shipment
  inspections with code letter, sample size, Ac / Re per critical / major / minor AQL, defect
  library, measurement chart (points of measure with tolerances) and carton audit (√n).
* Inline and end-line inspections per sewing line with DHU (defects per hundred units) and
  defective %, judged against the line's target DHU.
* Fabric inspection by the 4-point system (points per 100 square yards, roll rejection).
* Control points that create quality checks on receipts, deliveries and manufacturing orders
  (pass / fail, measure with tolerance, instructions); optional blocking of validation.
* Floor QC: Traffic Light System per operator (green / yellow / red, red again raises an
  alert), hourly end-line sheet (DHU, defective %, rework, rejects, first pass yield), the
  broken needle register (needle policy) and metal detection with test-card calibration.
* Quality alerts with CAPA: root cause (6M), containment, corrective and preventive action.
* Overview dashboard, Pareto defect analysis, pivot / graph reporting and printable reports.

Odoo's own features are untouched: new models only (qm.*) and view inheritance for smart
buttons. Blocking validation is opt-in per control point.
    """,
    'version': '19.0.1.2.0',
    'category': 'Supply Chain/Quality',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'mail', 'product', 'stock', 'mrp', 'hr'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'data/defects.xml',
        'data/floor_data.xml',
        'views/qm_config_views.xml',
        'views/qm_point_views.xml',
        'views/qm_check_views.xml',
        'views/qm_alert_views.xml',
        'views/qm_inspection_views.xml',
        'views/qm_fabric_views.xml',
        'views/qm_floor_views.xml',
        'views/integration_views.xml',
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
