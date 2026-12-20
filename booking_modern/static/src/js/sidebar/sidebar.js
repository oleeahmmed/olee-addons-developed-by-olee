import { registry } from "@web/core/registry";

/** Booking in the theme's sidebar (drawn by modern_theme from Odoo's own menus); Configuration in the top bar. */
const APP_XMLID = "booking_modern.menu_root";

export const menuIcons = registry.category("booking_modern.menu_icons");
for (const [xmlid, icon] of Object.entries({
    "booking_modern.menu_bookings": "fa-calendar-check-o",
    "booking_modern.menu_event_types": "fa-clock-o",
    "booking_modern.menu_schedules": "fa-calendar-o",
    "booking_modern.menu_my_page": "fa-link",
    "booking_modern.menu_analysis": "fa-bar-chart",
    "booking_modern.menu_config": "fa-cog",
    "booking_modern.menu_profiles": "fa-users",
    "booking_modern.menu_webhooks": "fa-plug",
})) {
    menuIcons.add(xmlid, icon);
}

registry.category("modern_theme.sidebar_apps").add(APP_XMLID, {
    legacyPrefix: "bk",
    ownPrefixes: ["booking_modern."],
    secondary: new Set(["booking_modern.menu_config"]),
    order: ["booking_modern.menu_event_types", "booking_modern.menu_schedules", "booking_modern.menu_bookings"],
    icons: menuIcons,
});

registry.category("modern_theme.menu_badges").add("booking_modern.menu_bookings", (env) =>
    env.services.orm.searchCount("bk.booking", [["state", "=", "pending"]]).catch(() => null)
);

registry.category("modern_theme.palette_models").add("bk.booking", {
    model: "bk.booking", label: "Booking", icon: "fa-calendar-check-o",
});
