import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/** Display name of a many2one value, whatever shape the record gives it. */
function m2oName(value) {
    if (!value) {
        return "";
    }
    if (Array.isArray(value)) {
        return value[1] || "";
    }
    return value.display_name || "";
}

// ---------------------------------------------------------------------------
// Profile hero: category · type · unit · reference · variants, under the name
// ---------------------------------------------------------------------------
export class ProfileMeta extends Component {
    static template = "inventory_modern.ProfileMeta";
    static props = { ...standardWidgetProps };

    get data() {
        return this.props.record.data;
    }
    get typeLabel() {
        const field = this.props.record.fields.type;
        const selection = field?.selection || [];
        const pair = selection.find(([value]) => value === this.data.type);
        return pair ? pair[1] : this.data.type || "";
    }
    get items() {
        const d = this.data;
        const items = [];
        const category = m2oName(d.categ_id);
        if (category) {
            items.push({ icon: "fa-folder-o", text: category });
        }
        if (this.typeLabel) {
            items.push({ icon: "fa-cube", text: this.typeLabel });
        }
        const uom = m2oName(d.uom_id);
        if (uom) {
            items.push({ icon: "fa-balance-scale", text: uom });
        }
        if (d.default_code) {
            items.push({ icon: "fa-barcode", text: d.default_code });
        }
        if (d.product_variant_count > 1) {
            items.push({ icon: "fa-sitemap", text: _t("%s variants", d.product_variant_count) });
        }
        return items;
    }
}

registry.category("view_widgets").add("pd_profile_meta", {
    component: ProfileMeta,
    fieldDependencies: [
        { name: "categ_id", type: "many2one" },
        { name: "type", type: "selection" },
        { name: "uom_id", type: "many2one" },
        { name: "default_code", type: "char" },
        { name: "product_variant_count", type: "integer" },
    ],
});

// ---------------------------------------------------------------------------
// Profile hero: quick actions (variants). Sales / POS / Purchase are Odoo's own
// toggles right under it, so no status chips are repeated here.
// ---------------------------------------------------------------------------
export class ProfileActions extends Component {
    static template = "inventory_modern.ProfileActions";
    static props = { ...standardWidgetProps };

    get data() {
        return this.props.record.data;
    }
    get actions() {
        const actions = [];
        // On a single variant the button would open the variants of the wrong record
        // (a product.product id, not its template): only show it on the template form.
        if (this.props.record.resModel === "product.template" && (this.data.product_variant_count || 0) > 1) {
            actions.push({
                key: "variants",
                icon: "fa-sitemap",
                label: _t("Variants"),
                run: () => this.openVariants(),
            });
        }
        return actions;
    }
    onAction(act) {
        return act.run();
    }
    openVariants() {
        const resId = this.props.record.resId;
        return this.env.services.action.doAction("product.product_variant_action", {
            additionalContext: {
                search_default_product_tmpl_id: [resId],
                default_product_tmpl_id: resId,
            },
        });
    }
}

registry.category("view_widgets").add("pd_profile_actions", {
    component: ProfileActions,
    fieldDependencies: [
        { name: "product_variant_count", type: "integer" },
    ],
});
