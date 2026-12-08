"""Order Tracking and section transfers moved here from the retired ``mrp_floor_location`` addon.

Everything that addon created (models, fields, views, actions, menus, reports) is handed over to
``mrp_modern`` — same database rows, new owner — so data and settings are kept and records are
updated in place. Safe to run more than once.
"""

OLD = 'mrp_floor_location'
NEW = 'mrp_modern'


def migrate(cr, version):
    if not version:
        return
    cr.execute("SELECT id FROM ir_module_module WHERE name = %s", (OLD,))
    old = cr.fetchone()
    cr.execute("SELECT id FROM ir_module_module WHERE name = %s", (NEW,))
    new = cr.fetchone()
    if not new:
        return
    cr.execute(
        "UPDATE ir_model_data o SET module = %s WHERE o.module = %s "
        "AND NOT EXISTS (SELECT 1 FROM ir_model_data n WHERE n.module = %s AND n.name = o.name)",
        (NEW, OLD, NEW),
    )
    cr.execute("DELETE FROM ir_model_data WHERE module = %s", (OLD,))
    if old:
        for table in ('ir_model_constraint', 'ir_model_relation'):
            cr.execute("SELECT to_regclass(%s)", (table,))
            if cr.fetchone()[0]:
                cr.execute("UPDATE %s SET module = %%s WHERE module = %%s" % table, (new[0], old[0]))
        # The old addon no longer exists: keep Odoo from trying to load or uninstall it.
        cr.execute(
            "UPDATE ir_module_module SET state = 'uninstalled' "
            "WHERE id = %s AND state IN ('installed', 'to upgrade')",
            (old[0],),
        )
