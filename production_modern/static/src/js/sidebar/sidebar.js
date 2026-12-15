import { registry } from "@web/core/registry";

/**
 * Garment Production in the theme's sidebar (drawn by modern_theme from Odoo's own menus).
 * Reporting goes to the top bar.
 */
const APP_XMLID = "production_modern.menu_root";

export const menuIcons = registry.category("production_modern.menu_icons");
for (const [xmlid, icon] of Object.entries({
    "production_modern.menu_store": "fa-archive",
    "production_modern.menu_rolls": "fa-circle-o-notch",
    "production_modern.menu_requisitions": "fa-hand-paper-o",
    "production_modern.menu_material_status": "fa-tasks",
    "production_modern.menu_leftover": "fa-cubes",
    "production_modern.menu_ledger": "fa-book",
    "production_modern.menu_cutting": "fa-scissors",
    "production_modern.menu_cuttings": "fa-th-large",
    "production_modern.menu_bundles": "fa-tags",
    "production_modern.menu_sewing": "fa-industry",
    "production_modern.menu_scan_station": "fa-barcode",
    "production_modern.menu_line_boards": "fa-tachometer",
    "production_modern.menu_line_plans": "fa-calendar",
    "production_modern.menu_scans": "fa-exchange",
    "production_modern.menu_sewing_lines": "fa-sliders",
    "production_modern.menu_finishing": "fa-archive",
    "production_modern.menu_finishing_output": "fa-magic",
    "production_modern.menu_finishing_status": "fa-th",
    "production_modern.menu_packing_lists": "fa-list-alt",
    "production_modern.menu_reporting": "fa-bar-chart",
    "production_modern.menu_report_dpr": "fa-file-text-o",
    "production_modern.menu_report_sewing": "fa-area-chart",
    "production_modern.menu_report_hourly": "fa-clock-o",
    "production_modern.menu_report_cutting": "fa-line-chart",
})) {
    menuIcons.add(xmlid, icon);
}

registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "gp",
    ownPrefixes: ["production_modern."],
    secondary: new Set(["production_modern.menu_reporting"]),
    order: ["production_modern.menu_store", "production_modern.menu_cutting", "production_modern.menu_sewing", "production_modern.menu_finishing"],
    icons: menuIcons,
});

const badges = registry.category("modern_theme.menu_badges");
badges.add("production_modern.menu_requisitions", (env) =>
    env.services.orm.searchCount("gp.requisition", [["state", "in", ["requested", "approved"]]]).catch(() => null)
);
badges.add("production_modern.menu_cuttings", (env) =>
    env.services.orm.searchCount("gp.cutting", [["state", "in", ["laying", "cut", "bundled"]]]).catch(() => null)
);

badges.add("production_modern.menu_line_plans", (env) =>
    env.services.orm.searchCount("gp.line.plan", [["state", "=", "running"]]).catch(() => null)
);

badges.add("production_modern.menu_packing_lists", (env) =>
    env.services.orm.searchCount("gp.packing.list", [["state", "in", ["packing", "packed"]]]).catch(() => null)
);

const palette = registry.category("modern_theme.palette_models");
palette.add("gp.cutting", { model: "gp.cutting", label: "Cutting Order", icon: "fa-scissors" });
palette.add("gp.bundle", { model: "gp.bundle", label: "Bundle", icon: "fa-tags" });
palette.add("gp.sewing.board", { model: "gp.sewing.board", label: "Line Board", icon: "fa-tachometer" });
palette.add("gp.line.plan", { model: "gp.line.plan", label: "Line Plan", icon: "fa-calendar" });
palette.add("gp.packing.list", { model: "gp.packing.list", label: "Packing List", icon: "fa-list-alt" });
palette.add("gp.carton", { model: "gp.carton", label: "Carton", icon: "fa-archive" });
palette.add("gp.requisition", { model: "gp.requisition", label: "Requisition", icon: "fa-hand-paper-o" });
