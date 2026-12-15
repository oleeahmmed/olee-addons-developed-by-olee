{
    'name': 'Tech Pack ↔ Quality',
    'summary': 'Quality plan from a tech pack: buyer, style, colours, sizes and the graded measurement chart',
    'description': """
Bridge of Tech Pack and Modern Quality (installed by itself when both are there).

* "Quality Plan" on the tech pack: a Modern Quality plan for the style, with the buyer,
  style number, order quantity, colours and sizes, and the spec sheet as the plan's
  measurement chart (every point of measure × size, with its tolerances): the cutting,
  finishing and final inspections then measure against the approved tech pack.
* The plan shows its tech pack; the tech pack counts its quality plans.
    """,
    'version': '19.0.1.0.0',
    'category': 'Manufacturing/Garments',
    'author': 'Olee',
    'license': 'LGPL-3',
    'depends': ['techpack_modern', 'quality_modern'],
    'data': ['views/techpack_quality_views.xml'],
    'auto_install': True,
    'installable': True,
}
