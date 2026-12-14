{
    'name': 'Modern Maintenance — Spare Parts',
    'summary': 'Spare parts on maintenance requests: requisition from the store, stock out, '
               'parts cost per machine',
    'description': """
Bridge between Modern Maintenance and Inventory (installs itself when both are there).

* Spare parts tab on a maintenance request: the mechanic lists the parts (needle, bobbin case,
  belt, motor, sensor…) — that is the requisition to the store.
* "Issue parts" (store / inventory user): a done stock move from the warehouse stock to the
  "Maintenance consumption" location, so the store stock goes down.
* Parts cost on the request and the total per machine, in the Downtime & cost analysis.
    """,
    'version': '19.0.1.0.0',
    'category': 'Supply Chain/Maintenance',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['modern_maintenance', 'stock_maintenance'],
    'data': [
        'security/ir.model.access.csv',
        'views/maintenance_views.xml',
    ],
    'auto_install': True,
    'installable': True,
}
