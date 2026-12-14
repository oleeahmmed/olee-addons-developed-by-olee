import { registry } from "@web/core/registry";

/**
 * Quality in the theme's sidebar (drawn by modern_theme from Odoo's own menus):
 * Overview, Inspect and Act in the sidebar; Reporting and Configuration in the top bar.
 */
const APP_XMLID = "quality_modern.menu_root";

export const menuIcons = registry.category("quality_modern.menu_icons");
for (const [xmlid, icon] of Object.entries({
    "quality_modern.menu_overview": "fa-th-large",
    "quality_modern.menu_quick": "fa-bolt",
    "quality_modern.menu_inspect": "fa-search",
    "quality_modern.menu_inspections": "fa-search",
    "quality_modern.menu_fabric": "fa-th",
    "quality_modern.menu_checks": "fa-check-square-o",
    "quality_modern.menu_floor": "fa-industry",
    "quality_modern.menu_tls": "fa-circle",
    "quality_modern.menu_tls_board": "fa-th",
    "quality_modern.menu_endline": "fa-clock-o",
    "quality_modern.menu_needle": "fa-thumb-tack",
    "quality_modern.menu_metal": "fa-magnet",
    "quality_modern.menu_act": "fa-bolt",
    "quality_modern.menu_alerts": "fa-bell",
    "quality_modern.menu_reporting": "fa-bar-chart",
    "quality_modern.menu_report_defects": "fa-bar-chart",
    "quality_modern.menu_report_inspections": "fa-line-chart",
    "quality_modern.menu_report_alerts": "fa-pie-chart",
    "quality_modern.menu_report_checks": "fa-table",
    "quality_modern.menu_config": "fa-cog",
    "quality_modern.menu_points": "fa-crosshairs",
    "quality_modern.menu_defects": "fa-list-ul",
    "quality_modern.menu_lines": "fa-industry",
    "quality_modern.menu_teams": "fa-users",
    "quality_modern.menu_reasons": "fa-sitemap",
    "quality_modern.menu_stages": "fa-list-ol",
    "quality_modern.menu_tags": "fa-tags",
})) {
    menuIcons.add(xmlid, icon);
}

registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "qm",
    ownPrefixes: ["quality_modern."],
    secondary: new Set(["quality_modern.menu_reporting", "quality_modern.menu_config"]),
    order: ["quality_modern.menu_overview", "quality_modern.menu_quick", "quality_modern.menu_inspect", "quality_modern.menu_floor", "quality_modern.menu_act"],
    icons: menuIcons,
});

// counters next to the menus
const badges = registry.category("modern_theme.menu_badges");
badges.add("quality_modern.menu_checks", (env) =>
    env.services.orm.searchCount("qm.check", [["quality_state", "=", "none"]]).catch(() => null)
);
badges.add("quality_modern.menu_needle", (env) =>
    env.services.orm.searchCount("qm.needle.log", [["state", "=", "open"]]).catch(() => null)
);
badges.add("quality_modern.menu_alerts", (env) =>
    env.services.orm.searchCount("qm.alert", [["done", "=", false]]).catch(() => null)
);

// Ctrl+K palette
const palette = registry.category("modern_theme.palette_models");
palette.add("qm.inspection", { model: "qm.inspection", label: "Inspection", icon: "fa-search" });
palette.add("qm.alert", { model: "qm.alert", label: "Quality Alert", icon: "fa-bell" });
