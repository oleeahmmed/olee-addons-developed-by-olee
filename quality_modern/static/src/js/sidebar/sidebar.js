import { registry } from "@web/core/registry";

/**
 * Quality in the theme's sidebar (drawn by modern_theme from Odoo's own menus), in the order
 * the goods move: plans, materials, production, shipment, then alerts. Reporting and
 * Configuration go to the top bar.
 */
const APP_XMLID = "quality_modern.menu_root";

export const menuIcons = registry.category("quality_modern.menu_icons");
for (const [xmlid, icon] of Object.entries({
    "quality_modern.menu_overview": "fa-th-large",
    "quality_modern.menu_plans": "fa-file-text-o",
    "quality_modern.menu_materials": "fa-sign-in",
    "quality_modern.menu_incoming": "fa-sign-in",
    "quality_modern.menu_fabric": "fa-th",
    "quality_modern.menu_production": "fa-industry",
    "quality_modern.menu_cutting": "fa-scissors",
    "quality_modern.menu_inline": "fa-random",
    "quality_modern.menu_endline": "fa-flag-checkered",
    "quality_modern.menu_finishing": "fa-magic",
    "quality_modern.menu_shipment": "fa-truck",
    "quality_modern.menu_final": "fa-search",
    "quality_modern.menu_packing": "fa-archive",
    "quality_modern.menu_metal": "fa-magnet",
    "quality_modern.menu_third_party": "fa-user-secret",
    "quality_modern.menu_compliance": "fa-shield",
    "quality_modern.menu_audits": "fa-shield",
    "quality_modern.menu_cap": "fa-tasks",
    "quality_modern.menu_act": "fa-bolt",
    "quality_modern.menu_alerts": "fa-bell",
    "quality_modern.menu_reporting": "fa-bar-chart",
    "quality_modern.menu_report_inspections": "fa-line-chart",
    "quality_modern.menu_report_defects": "fa-bar-chart",
    "quality_modern.menu_report_plans": "fa-file-text-o",
    "quality_modern.menu_report_alerts": "fa-pie-chart",
    "quality_modern.menu_config": "fa-cog",
    "quality_modern.menu_standards": "fa-book",
    "quality_modern.menu_defects": "fa-list-ul",
    "quality_modern.menu_tests": "fa-flask",
    "quality_modern.menu_checklists": "fa-check-square-o",
    "quality_modern.menu_lines": "fa-industry",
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
    order: [
        "quality_modern.menu_overview",
        "quality_modern.menu_plans",
        "quality_modern.menu_materials",
        "quality_modern.menu_production",
        "quality_modern.menu_shipment",
        "quality_modern.menu_compliance",
        "quality_modern.menu_act",
    ],
    icons: menuIcons,
});

// counters next to the menus: what is open at each step
const badges = registry.category("modern_theme.menu_badges");
const openCount = (stage) => (env) =>
    env.services.orm
        .searchCount("qm.inspection", [["stage", "=", stage], ["state", "in", ["draft", "progress"]]])
        .catch(() => null);
for (const stage of ["incoming", "fabric", "cutting", "inline", "endline", "finishing", "final", "packing"]) {
    badges.add(`quality_modern.menu_${stage}`, openCount(stage));
}
badges.add("quality_modern.menu_plans", (env) =>
    env.services.orm.searchCount("qm.plan", [["state", "=", "draft"]]).catch(() => null)
);
badges.add("quality_modern.menu_alerts", (env) =>
    env.services.orm.searchCount("qm.alert", [["done", "=", false]]).catch(() => null)
);

badges.add("quality_modern.menu_third_party", (env) =>
    env.services.orm.searchCount("qm.third.party", [["state", "in", ["draft", "booked"]]]).catch(() => null)
);
badges.add("quality_modern.menu_cap", (env) =>
    env.services.orm.searchCount("qm.audit.finding", [["state", "!=", "verified"]]).catch(() => null)
);

// Ctrl+K palette
const palette = registry.category("modern_theme.palette_models");
palette.add("qm.plan", { model: "qm.plan", label: "Quality Plan", icon: "fa-file-text-o" });
palette.add("qm.inspection", { model: "qm.inspection", label: "Inspection", icon: "fa-search" });
palette.add("qm.alert", { model: "qm.alert", label: "Quality Alert", icon: "fa-bell" });
