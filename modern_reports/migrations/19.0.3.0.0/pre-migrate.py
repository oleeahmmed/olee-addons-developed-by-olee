"""Delivery challan support moved here from the retired ``modern_reports_stock`` addon.

Hand every record that addon created over to ``modern_reports`` (same rows, new owner), so views and
report actions are updated in place. Safe to run more than once.
"""

OLD = 'modern_reports_stock'
NEW = 'modern_reports'


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        "UPDATE ir_model_data o SET module = %s WHERE o.module = %s "
        "AND NOT EXISTS (SELECT 1 FROM ir_model_data n WHERE n.module = %s AND n.name = o.name)",
        (NEW, OLD, NEW),
    )
    cr.execute("DELETE FROM ir_model_data WHERE module = %s", (OLD,))
    cr.execute(
        "UPDATE ir_module_module SET state = 'uninstalled' WHERE name = %s AND state IN ('installed', 'to upgrade')",
        (OLD,),
    )
