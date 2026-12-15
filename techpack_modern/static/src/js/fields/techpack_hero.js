import { Component, useState } from "@odoo/owl";
import { formatDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { isBinarySize } from "@web/core/utils/binary";
import { formatFloat } from "@web/core/utils/numbers";
import { formatMonetary } from "@web/views/fields/formatters";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

const { DateTime } = luxon;

export const SECTION_ICONS = {
    style: "fa-id-card-o",
    sketch: "fa-picture-o",
    spec: "fa-arrows-h",
    bom: "fa-th-list",
    construction: "fa-scissors",
    colorway: "fa-tint",
    packing: "fa-archive",
    costing: "fa-calculator",
};
const FLOW = ["draft", "review", "sent", "approved", "production"];
const m2o = (v) => (v ? { id: v.id ?? v[0], name: v.display_name ?? v[1] ?? "" } : null);

/** Opens a page of the form's notebook (by its `name`), or scrolls to the style details. */
export function openFormPage(el, page) {
    const form = el.closest(".o_form_view") || document;
    if (page === "style") {
        form.querySelector(".o_tp_details")?.scrollIntoView({ behavior: "smooth", block: "center" });
        return;
    }
    const link = form.querySelector(`.o_notebook .nav-link[name="${page}"]`);
    if (link) {
        link.click();
        link.closest(".o_notebook")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
}

/** Image of a record's binary field: the saved one by URL, a new upload as data. */
export function imageSrc(record, field) {
    const value = record.data[field];
    if (!value) {
        return false;
    }
    if (isBinarySize(value) && record.resId) {
        const unique = record.data.write_date ? record.data.write_date.toMillis?.() || "" : "";
        return `/web/image/${record.resModel}/${record.resId}/${field}?unique=${unique}`;
    }
    return isBinarySize(value) ? false : `data:image/png;base64,${value}`;
}

/**
 * Header of the tech pack form: the sketch (front / back), the style, buyer and tags, where it
 * stands (Development → Production), how complete it is (8 sections, each opens its tab) and
 * the figures merchandisers look at first (quantity, ex-factory, FOB, SMV, samples, approvals).
 */
export class TechpackHero extends Component {
    static template = "techpack_modern.TechpackHero";
    static props = { ...standardWidgetProps };

    setup() {
        this.ui = useState({ side: "front" });
    }

    get record() {
        return this.props.record;
    }
    get data() {
        return this.record.data;
    }
    get isNew() {
        return !this.record.resId;
    }
    label(field) {
        const value = this.data[field];
        const selection = this.record.fields[field]?.selection || [];
        return (selection.find(([key]) => key === value) || [])[1] || "";
    }

    // ------------------------------------------------------------ head
    get image() {
        const side = this.ui.side === "back" && this.data.image_back ? "image_back" : "image_front";
        return imageSrc(this.record, side);
    }
    get hasBack() {
        return Boolean(this.data.image_back);
    }
    setSide(side) {
        this.ui.side = side;
    }
    get buyer() {
        return m2o(this.data.partner_id);
    }
    get chips() {
        const chips = [];
        const season = m2o(this.data.season_id);
        const garment = m2o(this.data.garment_type_id);
        if (season) {
            chips.push({ icon: "fa-calendar", text: season.name });
        }
        if (garment) {
            chips.push({ icon: "fa-tag", text: garment.name });
        }
        for (const [field, icon] of [["fabric_kind", "fa-th"], ["department", "fa-user-o"], ["fit", "fa-arrows-alt"]]) {
            const text = this.label(field);
            if (text) {
                chips.push({ icon, text: field === "fit" ? _t("%s fit", text) : text });
            }
        }
        if (this.data.wash && this.data.wash !== "none") {
            chips.push({ icon: "fa-tint", text: this.label("wash") });
        }
        return chips;
    }
    get stateLabel() {
        return this.label("state");
    }
    get steps() {
        const state = this.data.state;
        const current = FLOW.indexOf(state);
        const selection = Object.fromEntries(this.record.fields.state.selection);
        return FLOW.map((key, index) => ({
            key,
            label: selection[key],
            status: current < 0 ? "todo" : index < current ? "done" : index === current ? "current" : "todo",
        }));
    }
    get closedLabel() {
        return ["superseded", "cancel"].includes(this.data.state) ? this.stateLabel : "";
    }

    // ------------------------------------------------------------ completeness
    get sections() {
        return (this.data.section_data || []).map((s) => ({ ...s, icon: SECTION_ICONS[s.key] || "fa-circle-o" }));
    }
    get doneCount() {
        return this.sections.filter((s) => s.done).length;
    }
    get percent() {
        return this.data.completeness || 0;
    }
    get ring() {
        const r = 34;
        const length = 2 * Math.PI * r;
        return { r, length, offset: length * (1 - this.percent / 100) };
    }
    open(ev, page) {
        openFormPage(ev.currentTarget, page);
    }
    openKpi(ev, kpi) {
        if (kpi.page) {
            openFormPage(ev.currentTarget, kpi.page);
        }
    }

    // ------------------------------------------------------------ figures
    money(value) {
        const currencyId = this.data.currency_id?.id ?? this.data.currency_id?.[0];
        return formatMonetary(value || 0, { currencyId });
    }
    get exFactory() {
        const date = this.data.ex_factory_date;
        if (!date) {
            return { value: _t("Not set"), note: _t("ex-factory date"), tone: "muted" };
        }
        const days = Math.round(date.startOf("day").diff(DateTime.now().startOf("day"), "days").days);
        let note = _t("today");
        let tone = "warning";
        if (days > 0) {
            note = _t("in %s days", days);
            tone = days <= 14 ? "warning" : "ok";
        } else if (days < 0) {
            note = _t("%s days ago", -days);
            tone = ["approved", "production"].includes(this.data.state) ? "muted" : "danger";
        }
        // the TNA plan says more than the date alone
        if (this.data.tna_late_count) {
            note = _t("%s TNA tasks late", this.data.tna_late_count);
            tone = "danger";
        } else if (this.data.tna_next) {
            note = _t("next: %s", this.data.tna_next);
        }
        return { value: formatDate(date), note, tone };
    }
    get kpis() {
        const d = this.data;
        const fobNote = d.target_fob
            ? d.fob_gap >= 0
                ? _t("%s under target", this.money(d.fob_gap))
                : _t("%s over target", this.money(-d.fob_gap))
            : _t("no buyer target");
        const ex = this.exFactory;
        return [
            {
                key: "qty",
                icon: "fa-cubes",
                label: _t("Order qty"),
                value: d.order_qty ? formatFloat(d.order_qty, { digits: [69, 0] }) : "—",
                note: d.order_qty ? _t("pcs · %s", this.money(d.order_value)) : _t("pieces"),
                page: "costing",
            },
            { key: "ex", icon: "fa-truck", label: _t("Ex-factory"), value: ex.value, note: ex.note, tone: ex.tone, page: "tna" },
            {
                key: "fob",
                icon: "fa-usd",
                label: _t("FOB / pc"),
                value: d.fob_pc ? this.money(d.fob_pc) : "—",
                note: fobNote,
                tone: d.target_fob ? (d.fob_gap >= 0 ? "ok" : "danger") : "muted",
                page: "costing",
            },
            {
                key: "smv",
                icon: "fa-clock-o",
                label: _t("Total SMV"),
                value: formatFloat(d.total_smv || 0, { digits: [69, 2] }),
                note: _t("CM %s / dz", this.money(d.cm_cost)),
                page: "construction",
            },
            {
                key: "samples",
                icon: "fa-paper-plane-o",
                label: _t("Samples"),
                value: String(d.sample_count || 0),
                note: d.last_sample_state || _t("none yet"),
                page: "samples",
            },
            {
                key: "approvals",
                icon: "fa-hourglass-half",
                label: _t("Approvals"),
                value: String(d.pending_approvals || 0),
                note: d.pending_approvals ? _t("lab dips, strike-offs, samples") : _t("nothing waiting"),
                tone: d.pending_approvals ? "warning" : "ok",
                page: "colorways",
            },
        ];
    }
}

registry.category("view_widgets").add("tp_techpack_hero", {
    component: TechpackHero,
    fieldDependencies: [
        { name: "name", type: "char" },
        { name: "style_no", type: "char" },
        { name: "style_name", type: "char" },
        { name: "revision", type: "integer" },
        { name: "state", type: "selection" },
        { name: "partner_id", type: "many2one" },
        { name: "brand", type: "char" },
        { name: "season_id", type: "many2one" },
        { name: "garment_type_id", type: "many2one" },
        { name: "department", type: "selection" },
        { name: "fabric_kind", type: "selection" },
        { name: "fit", type: "selection" },
        { name: "wash", type: "selection" },
        { name: "image_front", type: "binary" },
        { name: "image_back", type: "binary" },
        { name: "write_date", type: "datetime" },
        { name: "order_qty", type: "integer" },
        { name: "order_value", type: "monetary" },
        { name: "ex_factory_date", type: "date" },
        { name: "currency_id", type: "many2one" },
        { name: "fob_pc", type: "monetary" },
        { name: "target_fob", type: "monetary" },
        { name: "fob_gap", type: "monetary" },
        { name: "total_smv", type: "float" },
        { name: "cm_cost", type: "monetary" },
        { name: "sample_count", type: "integer" },
        { name: "last_sample_state", type: "char" },
        { name: "pending_approvals", type: "integer" },
        { name: "completeness", type: "integer" },
        { name: "section_data", type: "json" },
        { name: "tna_late_count", type: "integer" },
        { name: "tna_next", type: "char" },
    ],
});
