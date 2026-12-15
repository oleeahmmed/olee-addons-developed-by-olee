import { registry } from "@web/core/registry";

/**
 * Tech Pack in the theme's sidebar (drawn by modern_theme from Odoo's own menus).
 * Reporting and Configuration go to the top bar.
 */
const APP_XMLID = "techpack_modern.menu_root";

export const menuIcons = registry.category("techpack_modern.menu_icons");
for (const [xmlid, icon] of Object.entries({
    "techpack_modern.menu_develop": "fa-pencil-square-o",
    "techpack_modern.menu_techpacks": "fa-file-text-o",
    "techpack_modern.menu_samples": "fa-cubes",
    "techpack_modern.menu_tna": "fa-calendar-check-o",
    "techpack_modern.menu_tna_tasks": "fa-list-ol",
    "techpack_modern.menu_merchandising": "fa-shopping-bag",
    "techpack_modern.menu_inquiries": "fa-filter",
    "techpack_modern.menu_order_breakdown": "fa-th",
    "techpack_modern.menu_bookings": "fa-cubes",
    "techpack_modern.menu_material_status": "fa-tasks",
    "techpack_modern.menu_reporting": "fa-bar-chart",
    "techpack_modern.menu_report_costing": "fa-calculator",
    "techpack_modern.menu_report_techpacks": "fa-line-chart",
    "techpack_modern.menu_report_samples": "fa-pie-chart",
    "techpack_modern.menu_config": "fa-cog",
    "techpack_modern.menu_garment_types": "fa-clone",
    "techpack_modern.menu_size_ranges": "fa-arrows-h",
    "techpack_modern.menu_seasons": "fa-calendar",
    "techpack_modern.menu_machines": "fa-wrench",
})) {
    menuIcons.add(xmlid, icon);
}

registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "tp",
    ownPrefixes: ["techpack_modern."],
    secondary: new Set(["techpack_modern.menu_reporting", "techpack_modern.menu_config"]),
    order: ["techpack_modern.menu_develop", "techpack_modern.menu_merchandising"],
    icons: menuIcons,
});

// counters next to the menus
const badges = registry.category("modern_theme.menu_badges");
badges.add("techpack_modern.menu_techpacks", (env) =>
    env.services.orm.searchCount("tp.techpack", [["state", "=", "sent"]]).catch(() => null)
);
badges.add("techpack_modern.menu_samples", (env) =>
    env.services.orm.searchCount("tp.sample", [["state", "in", ["plan", "making", "sent"]]]).catch(() => null)
);

badges.add("techpack_modern.menu_tna", (env) =>
    env.services.orm
        .searchCount("tp.tna.line", [
            ["actual_date", "=", false],
            ["planned_date", "<", luxon.DateTime.now().toISODate()],
        ])
        .catch(() => null)
);

badges.add("techpack_modern.menu_bookings", (env) =>
    env.services.orm.searchCount("tp.booking", [["state", "in", ["draft", "confirmed"]]]).catch(() => null)
);

// Ctrl+K palette
const palette = registry.category("modern_theme.palette_models");
palette.add("tp.techpack", { model: "tp.techpack", label: "Tech Pack", icon: "fa-file-text-o" });
palette.add("tp.sample", { model: "tp.sample", label: "Sample", icon: "fa-cubes" });
palette.add("tp.booking", { model: "tp.booking", label: "Material Booking", icon: "fa-cubes" });
