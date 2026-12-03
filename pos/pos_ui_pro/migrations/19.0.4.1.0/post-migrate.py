def migrate(cr, version):
    """Blue was the old default colour: shops still on it now follow Modern Theme's colour."""
    cr.execute("UPDATE pos_config SET pux_theme_color = 'theme' WHERE pux_theme_color = 'blue' OR pux_theme_color IS NULL")
