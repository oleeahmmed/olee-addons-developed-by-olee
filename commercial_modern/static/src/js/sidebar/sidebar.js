import { registry } from "@web/core/registry";

/**
 * Commercial in the theme's sidebar (drawn by modern_theme from Odoo's own menus).
 * Reporting and Configuration go to the top bar.
 */
const APP_XMLID = "commercial_modern.menu_root";

export const menuIcons = registry.category("commercial_modern.menu_icons");
for (const [xmlid, icon] of Object.entries({
    "commercial_modern.menu_export": "fa-ship",
    "commercial_modern.menu_export_lcs": "fa-university",
    "commercial_modern.menu_shipments": "fa-file-text-o",
    "commercial_modern.menu_incentives": "fa-gift",
    "commercial_modern.menu_import": "fa-exchange",
    "commercial_modern.menu_pis": "fa-file-o",
    "commercial_modern.menu_btb_lcs": "fa-retweet",
    "commercial_modern.menu_uds": "fa-certificate",
    "commercial_modern.menu_reporting": "fa-bar-chart",
    "commercial_modern.menu_report_lc": "fa-pie-chart",
    "commercial_modern.menu_report_btb": "fa-calendar",
    "commercial_modern.menu_report_exports": "fa-line-chart",
    "commercial_modern.menu_config": "fa-cog",
    "commercial_modern.menu_settings": "fa-sliders",
    "commercial_modern.menu_ports": "fa-anchor",
    "commercial_modern.menu_banks": "fa-bank",
})) {
    menuIcons.add(xmlid, icon);
}

registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "cm",
    ownPrefixes: ["commercial_modern."],
    secondary: new Set(["commercial_modern.menu_reporting", "commercial_modern.menu_config"]),
    order: ["commercial_modern.menu_export", "commercial_modern.menu_import"],
    icons: menuIcons,
});

// counters next to the menus: what needs the commercial team now
const today = () => luxon.DateTime.now().toISODate();
const badges = registry.category("modern_theme.menu_badges");
badges.add("commercial_modern.menu_shipments", (env) =>
    env.services.orm.searchCount("cm.export.invoice", [["state", "=", "shipped"]]).catch(() => null)
);
badges.add("commercial_modern.menu_pis", (env) =>
    env.services.orm.searchCount("cm.pi", [["state", "in", ["draft", "confirmed"]]]).catch(() => null)
);
badges.add("commercial_modern.menu_btb_lcs", (env) =>
    env.services.orm
        .searchCount("cm.btb.lc", [
            ["state", "=", "accepted"],
            ["maturity_date", "<=", today()],
        ])
        .catch(() => null)
);
badges.add("commercial_modern.menu_uds", (env) =>
    env.services.orm.searchCount("cm.ud", [["state", "=", "applied"]]).catch(() => null)
);

// Ctrl+K palette
const palette = registry.category("modern_theme.palette_models");
palette.add("cm.export.lc", { model: "cm.export.lc", label: "Export LC", icon: "fa-university" });
palette.add("cm.btb.lc", { model: "cm.btb.lc", label: "BTB LC", icon: "fa-retweet" });
palette.add("cm.export.invoice", { model: "cm.export.invoice", label: "Export Invoice", icon: "fa-ship" });
palette.add("cm.pi", { model: "cm.pi", label: "Proforma Invoice", icon: "fa-file-o" });
