import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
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
// Directory card footer: Odoo's own contact statistics (res.partner
// application_statistics: sales, purchases, invoices, meetings… of the apps
// that are installed and that the user may see) as labelled numbers.
// ---------------------------------------------------------------------------
export class DirectoryStatsField extends Component {
    static template = "customer_modern.DirectoryStats";
    static props = { ...standardFieldProps };

    get list() {
        return (this.props.record.data[this.props.name] || []).slice(0, 3);
    }
}

registry.category("fields").add("cu_directory_stats", {
    component: DirectoryStatsField,
    displayName: _t("Directory statistics"),
    supportedTypes: ["json"],
});

// ---------------------------------------------------------------------------
// Profile hero: "Sales Director · Azure Interior · Fremont, United States"
// ---------------------------------------------------------------------------
export class ProfileMeta extends Component {
    static template = "customer_modern.ProfileMeta";
    static props = { ...standardWidgetProps };

    get data() {
        return this.props.record.data;
    }
    get country() {
        return m2oName(this.data.country_id);
    }
    get flag() {
        const code = this.data.country_code;
        return code ? `/base/static/img/country_flags/${code.toLowerCase()}.png` : "";
    }
    get items() {
        const d = this.data;
        const items = [];
        if (d.is_company) {
            const industry = m2oName(d.industry_id);
            items.push({ icon: "fa-building-o", text: industry || _t("Company") });
        } else {
            if (d.function) {
                items.push({ icon: "fa-briefcase", text: d.function });
            }
            const company = m2oName(d.parent_id) || d.company_name;
            if (company) {
                items.push({ icon: "fa-building-o", text: company });
            }
        }
        const place = [d.city, this.country].filter(Boolean).join(", ");
        if (place) {
            items.push({ icon: "fa-map-marker", text: place });
        }
        return items;
    }
}

registry.category("view_widgets").add("cu_profile_meta", {
    component: ProfileMeta,
    fieldDependencies: [
        { name: "country_code", type: "char" },
        { name: "company_name", type: "char" },
    ],
});

// ---------------------------------------------------------------------------
// Profile hero: one-click Email / Call / Website / Map on the saved details
// ---------------------------------------------------------------------------
export class ProfileActions extends Component {
    static template = "customer_modern.ProfileActions";
    static props = { ...standardWidgetProps };

    get actions() {
        const d = this.props.record.data;
        const actions = [];
        if (d.email) {
            actions.push({ key: "email", icon: "fa-envelope-o", label: _t("Email"), title: d.email, href: `mailto:${d.email}` });
        }
        if (d.phone) {
            const tel = String(d.phone).replace(/[^\d+]/g, "");
            actions.push({ key: "call", icon: "fa-phone", label: _t("Call"), title: d.phone, href: `tel:${tel}` });
        }
        if (d.website) {
            const url = /^https?:\/\//i.test(d.website) ? d.website : `https://${d.website}`;
            actions.push({ key: "web", icon: "fa-globe", label: _t("Website"), title: d.website, href: url, external: true });
        }
        const address = [d.street, d.street2, d.zip, d.city, m2oName(d.state_id), m2oName(d.country_id)]
            .filter(Boolean)
            .join(", ");
        if (address) {
            actions.push({
                key: "map",
                icon: "fa-map-o",
                label: _t("Map"),
                title: address,
                href: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(address)}`,
                external: true,
            });
        }
        return actions;
    }
}

registry.category("view_widgets").add("cu_profile_actions", {
    component: ProfileActions,
});
