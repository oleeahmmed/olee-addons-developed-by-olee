import { Component, reactive, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const FOCUS_KEY = "pos_modern.focus";

function readFocus() {
    try {
        return window.localStorage.getItem(FOCUS_KEY) === "1"; // inside Odoo's sidebar and top bar unless turned on
    } catch {
        return true;
    }
}

/** Full-screen register (shared by Menu, Tables and Kitchen; remembered in this browser). */
export const psFocus = reactive({
    on: readFocus(),
    toggle() {
        this.on = !this.on;
        try {
            window.localStorage.setItem(FOCUS_KEY, this.on ? "1" : "0");
        } catch {
            // private window: for this visit only
        }
    },
});

export function usePsFocus() {
    return useState(psFocus);
}

/**
 * The bar on top of every POS screen: the page's own controls on the left and right,
 * the screens of the register in the middle (Menu · Tables · Kitchen · Orders), and the
 * full-screen switch.
 */
export class PsAppBar extends Component {
    static template = "pos_modern.AppBar";
    static props = {
        current: String,
        restaurant: { type: Boolean, optional: true },
        slots: { type: Object, optional: true },
    };

    setup() {
        this.action = useService("action");
        this.focus = usePsFocus();
    }

    get items() {
        const actions = registry.category("actions");
        const items = [{ key: "menu", label: _t("Menu"), icon: "fa-th-large", action: "pos_modern.action_menu" }];
        if (this.props.restaurant) {
            items.push({ key: "tables", label: _t("Tables"), icon: "fa-cutlery", action: "pos_modern.action_tables" });
            if (actions.contains("pos_restaurant_bd.kds")) {
                items.push({ key: "kitchen", label: _t("Kitchen"), icon: "fa-fire", action: "pos_restaurant_bd.action_kds" });
            }
        }
        items.push({ key: "orders", label: _t("Orders"), icon: "fa-list-alt", action: "pos_modern.action_orders" });
        return items;
    }

    go(item) {
        if (item.key === this.props.current) {
            return;
        }
        return this.action.doAction(item.action, { clearBreadcrumbs: true });
    }
}
