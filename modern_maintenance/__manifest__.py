{
    'name': 'Modern Maintenance',
    'summary': 'Machine maintenance for garment and accessories factories — one-tap breakdowns, '
               'downtime and preventive care, in the Modern Theme look',
    'description': """
Modern Maintenance gives Odoo's Maintenance app a simple floor-first interface for garment and
accessories factories (sewing lines, cutting, finishing, button / snap / rivet machines, utilities).

* Machine Desk: one screen for the floor. Pick the machine, tap the problem, "Machine stopped"
  — the mechanic sees it at once with a live downtime clock; "Start repair", then "Running".
  Preventive jobs due today are on the same screen with one "Done" tap.
* Downtime per breakdown (machine stopped → running again), machine status Running / Down,
  common garment machine problems (thread / needle breaking, skip stitch, oil leak…).
* Breakdowns, Preventive and Machines pages with summary tiles over Odoo's own views.

Built only on Odoo's maintenance.request / maintenance.equipment: Odoo's stages, teams,
recurring preventive maintenance, MTBF / MTTR, calendar, rights and record rules stay as they are.

* Spare parts on a request: the mechanic lists the parts (needle, bobbin case, belt, motor…),
  the store presses "Issue parts" — a done stock move to "Maintenance consumption", so the
  store stock goes down — and the parts cost adds up per request and per machine.
* Needle register: a new needle only against the old one, per machine and operator. A broken
  needle with a piece missing holds the garments (bundle) for the metal detector and alerts
  the maintenance managers until it is cleared.
    """,
    'version': '19.0.1.3.0',
    'category': 'Supply Chain/Maintenance',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_theme', 'maintenance', 'stock_maintenance', 'mail', 'hr'],
    'data': [
        'security/ir.model.access.csv',
        'data/data.xml',
        'views/maintenance_views.xml',
        'views/mx_needle_views.xml',
        'views/modern_maintenance_actions.xml',
        'views/modern_maintenance_menus.xml',
        'report/machine_qr.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'modern_maintenance/static/src/js/**/*',
            'modern_maintenance/static/src/xml/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
