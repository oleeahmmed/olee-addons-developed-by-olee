"""Product pages moved here from the retired ``product_modern`` addon.

Hand every record that ``product_modern`` created over to ``inventory_modern`` (same
database rows, new owner), so views, actions and menus are updated in place and
nothing is deleted and re-created. Safe to run more than once.
"""

OLD = 'product_modern'
NEW = 'inventory_modern'

RENAMES = {
    'action_products': 'action_product_directory',
    'action_products_sale': 'action_product_directory_sale',
    'action_products_purchase': 'action_product_directory_purchase',
    'action_products_goods': 'action_product_directory_goods',
    'action_products_services': 'action_product_directory_services',
    'action_products_pos': 'action_product_directory_pos',
}


def migrate(cr, version):
    if not version:
        return
    for old_name, new_name in RENAMES.items():
        cr.execute(
            "UPDATE ir_model_data SET module = %s, name = %s "
            "WHERE module = %s AND name = %s "
            "AND NOT EXISTS (SELECT 1 FROM ir_model_data WHERE module = %s AND name = %s)",
            (NEW, new_name, OLD, old_name, NEW, new_name),
        )
    cr.execute(
        "UPDATE ir_model_data o SET module = %s WHERE o.module = %s "
        "AND NOT EXISTS (SELECT 1 FROM ir_model_data n WHERE n.module = %s AND n.name = o.name)",
        (NEW, OLD, NEW),
    )
    # Leftovers (an id the new owner already had): drop the old claim.
    cr.execute("DELETE FROM ir_model_data WHERE module = %s", (OLD,))
    # The old addon no longer exists: keep Odoo from trying to load or uninstall it.
    cr.execute(
        "UPDATE ir_module_module SET state = 'uninstalled' WHERE name = %s AND state IN ('installed', 'to upgrade')",
        (OLD,),
    )
