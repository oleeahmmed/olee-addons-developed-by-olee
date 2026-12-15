import { registry } from "@web/core/registry";

/**
 * Maintenance in the theme's sidebar (drawn by modern_theme from Odoo's own menus, so groups
 * and installed modules decide what is shown): Machine Desk and Work in the sidebar; Odoo's
 * own team dashboard, calendar, Reporting and Configuration in the top bar.
 */
const APP_XMLID = "maintenance.menu_maintenance_title";

export const menuIcons = registry.category("modern_maintenance.menu_icons");
for (const [xmlid, icon] of Object.entries({
    "modern_maintenance.menu_desk": "fa-bolt",
    "modern_maintenance.menu_work": "fa-wrench",
    "modern_maintenance.menu_breakdowns": "fa-wrench",
    "modern_maintenance.menu_preventive": "fa-calendar",
    "modern_maintenance.menu_machines": "fa-cogs",
    "modern_maintenance.menu_needles": "fa-thumb-tack",
    "modern_maintenance.menu_downtime": "fa-bar-chart",
    "modern_maintenance.menu_problems": "fa-list-ul",
    // Odoo's own Maintenance menus
    "maintenance.menu_m_dashboard": "fa-users",
    "maintenance.menu_m_request": "fa-list",
    "maintenance.menu_m_request_calendar": "fa-calendar-o",
    "maintenance.maintenance_reporting": "fa-bar-chart",
    "maintenance.maintenance_request_reporting": "fa-pie-chart",
    "maintenance.menu_maintenance_configuration": "fa-cog",
    "maintenance.menu_maintenance_teams": "fa-users",
    "maintenance.menu_maintenance_cat": "fa-sitemap",
    "maintenance.menu_maintenance_stage_configuration": "fa-list-ol",
})) {
    menuIcons.add(xmlid, icon);
}

registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "mx",
    ownPrefixes: ["modern_maintenance."],
    // Odoo entries already shown by a Modern Maintenance page on the same records
    replaced: new Set(["maintenance.menu_m_request_form", "maintenance.menu_equipment_form"]),
    replacements: {
        "maintenance.menu_m_request_form": "modern_maintenance.menu_breakdowns",
        "maintenance.menu_equipment_form": "modern_maintenance.menu_machines",
    },
    topbar: new Set(["maintenance.menu_m_dashboard", "maintenance.menu_m_request"]),
    secondary: new Set([
        "maintenance.maintenance_reporting",
        "maintenance.menu_m_reports",
        "maintenance.menu_maintenance_configuration",
    ]),
    order: ["modern_maintenance.menu_desk", "modern_maintenance.menu_work"],
    icons: menuIcons,
});

// counters next to the menus (a model missing or no rights → no badge, never an error)
const badges = registry.category("modern_theme.menu_badges");
badges.add("modern_maintenance.menu_breakdowns", (env) =>
    env.services.orm
        .searchCount("maintenance.request", [["maintenance_type", "=", "corrective"], ["archive", "=", false], ["stage_id.done", "=", false]])
        .catch(() => null)
);
badges.add("modern_maintenance.menu_preventive", (env) =>
    env.services.orm
        .searchCount("maintenance.request", [
            ["maintenance_type", "=", "preventive"],
            ["archive", "=", false],
            ["stage_id.done", "=", false],
            ["schedule_date", "<=", luxon.DateTime.now().endOf("day").toUTC().toFormat("yyyy-MM-dd HH:mm:ss")],
        ])
        .catch(() => null)
);

badges.add("modern_maintenance.menu_needles", (env) =>
    env.services.orm.searchCount("mx.needle", [["state", "in", ["draft", "missing"]]]).catch(() => null)
);

// Ctrl+K palette
const palette = registry.category("modern_theme.palette_models");
palette.add("maintenance.equipment", { model: "maintenance.equipment", label: "Machine", icon: "fa-cogs" });
palette.add("maintenance.request", { model: "maintenance.request", label: "Maintenance Request", icon: "fa-wrench" });
