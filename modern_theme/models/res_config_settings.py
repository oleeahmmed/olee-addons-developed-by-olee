from odoo import fields, models

# shadcn/ui colour themes; the stylesheet keys on html[data-mt-color].
MT_COLORS = [
    ("blue", "Blue"),
    ("neutral", "Neutral"),
    ("green", "Green"),
    ("orange", "Orange"),
    ("rose", "Rose"),
    ("red", "Red"),
    ("violet", "Violet"),
    ("yellow", "Yellow"),
]
MT_COLOR_PARAM = "modern_theme.primary_color"
MT_COLOR_DEFAULT = "blue"

# Form tabs (Order Lines · Other Info…); the stylesheet keys on html[data-mt-tabs].
MT_TAB_STYLES = [
    ("line", "Line: quiet labels, the open tab underlined"),
    ("folder", "Folder: file-folder tabs, the open one filled dark"),
]
MT_TABS_PARAM = "modern_theme.tab_style"
MT_TABS_DEFAULT = "line"

MT_SB_MENUS = [
    ("tree", "Tree: each menu folds open under its own row"),
    ("sections", "Sections: menus as small headings, their pages listed under them with icons"),
]
MT_SB_APPS = [
    ("show", "Show"),
    ("hide", "Hide (open apps with the apps button of the top bar)"),
]
MT_SB_WIDTH = [
    ("compact", "Compact"),
    ("normal", "Normal"),
    ("wide", "Wide"),
]
MT_FONTS = [
    ("inter", "Inter"),
    ("dm-sans", "DM Sans"),
    ("jakarta", "Plus Jakarta Sans"),
    ("poppins", "Poppins"),
    ("nunito", "Nunito"),
    ("roboto", "Roboto"),
]

# html attribute (data-mt-*) -> (config parameter, allowed values, default)
MT_OPTION_ATTRS = {
    "tabs": (MT_TABS_PARAM, [k for k, _ in MT_TAB_STYLES], MT_TABS_DEFAULT),
    "sb-menus": ("modern_theme.sidebar_menu_style", [k for k, _ in MT_SB_MENUS], "tree"),
    "sb-apps": ("modern_theme.sidebar_apps", [k for k, _ in MT_SB_APPS], "show"),
    "sidebar-width": ("modern_theme.sidebar_width", [k for k, _ in MT_SB_WIDTH], "normal"),
    "font": ("modern_theme.font", [k for k, _ in MT_FONTS], "inter"),
}


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    mt_primary_color = fields.Selection(
        MT_COLORS, string="Theme color", default=MT_COLOR_DEFAULT,
        config_parameter=MT_COLOR_PARAM,
        help="Primary colour of buttons, links, active menus and the POS counter, in light and dark.",
    )
    mt_tab_style = fields.Selection(
        MT_TAB_STYLES, string="Tab style", default=MT_TABS_DEFAULT,
        config_parameter=MT_TABS_PARAM,
        help="Look of the tabs on every form (Order Lines, Other Info, Notes…).",
    )
    mt_sidebar_menu_style = fields.Selection(
        MT_SB_MENUS, string="Sidebar menus", default="tree",
        config_parameter="modern_theme.sidebar_menu_style",
        help="How the open app's menus are drawn in the sidebar.",
    )
    mt_sidebar_apps = fields.Selection(
        MT_SB_APPS, string="Apps in the sidebar", default="show",
        config_parameter="modern_theme.sidebar_apps",
        help="The list of the other apps under the open app's menus. The apps button of the top bar always opens every app.",
    )
    mt_sidebar_width = fields.Selection(
        MT_SB_WIDTH, string="Sidebar width", default="normal",
        config_parameter="modern_theme.sidebar_width",
    )
    mt_font = fields.Selection(
        MT_FONTS, string="Font", default="inter",
        config_parameter="modern_theme.font",
        help="Typeface of the whole backend. Bangla text keeps Hind Siliguri / Noto Sans Bengali.",
    )
