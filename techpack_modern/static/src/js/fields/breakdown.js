import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatFloat } from "@web/core/utils/numbers";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const m2oId = (v) => (Array.isArray(v) ? v[0] : v?.id || v || false);
const whole = (v) => {
    const n = Math.round(parseFloat(String(v ?? "").replace(",", ".")));
    return Number.isFinite(n) && n > 0 ? n : 0;
};
const sum = (values) => values.reduce((a, b) => a + (b || 0), 0);

/** Pieces spread over sizes by a ratio, rounded so they add up exactly (largest remainder). */
export function spreadByRatio(total, sizeIds, ratio) {
    const parts = sizeIds.map((id) => ratio[id] || 0);
    const weights = sum(parts) ? parts : sizeIds.map(() => 1);
    const totalWeight = sum(weights);
    const exact = weights.map((w) => (total * w) / totalWeight);
    const result = exact.map(Math.floor);
    let left = total - sum(result);
    const order = exact.map((value, index) => [value - Math.floor(value), index]).sort((a, b) => b[0] - a[0]);
    for (const [, index] of order) {
        if (left <= 0) {
            break;
        }
        if (weights[index]) {
            result[index] += 1;
            left -= 1;
        }
    }
    return Object.fromEntries(sizeIds.map((id, index) => [String(id), result[index]]).filter(([, q]) => q > 0));
}

/**
 * Colour × size order breakdown (tp.techpack breakdown): the colourways of the style as rows, its
 * sizes as columns, a size ratio on top. "Spread" fills a colour's sizes from its total and the
 * ratio. Stored as {ratio: {size id: parts}, rows: {colourway id: {size id: pieces}}}; saving sets
 * the colourway quantities and the order quantity.
 */
export class BreakdownField extends Component {
    static template = "techpack_modern.BreakdownField";
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.ui = useState({ sizes: [], totals: {} });
        this.sizeKey = "";
        onWillStart(() => this.loadSizes(this.props));
        onWillUpdateProps((next) => this.loadSizes(next));
    }

    // ------------------------------------------------------------ data
    get record() {
        return this.props.record;
    }
    get value() {
        const value = this.record.data[this.props.name] || {};
        return { ratio: value.ratio || {}, rows: value.rows || {} };
    }
    get sizes() {
        return this.ui.sizes;
    }
    get readonly() {
        return this.props.readonly;
    }
    get colors() {
        const list = this.record.data.colorway_ids;
        return (list?.records || []).map((r) => ({
            id: typeof r.resId === "number" ? String(r.resId) : null,
            name: r.data.name || _t("New colour"),
            swatch: r.data.hex_color || false,
        }));
    }
    get unsaved() {
        return this.colors.some((c) => !c.id);
    }
    cell(colorId, sizeId) {
        return (this.value.rows[colorId] || {})[sizeId] || 0;
    }
    rowTotal(colorId) {
        return sum(Object.values(this.value.rows[colorId] || {}));
    }
    sizeTotal(sizeId) {
        return sum(this.colors.filter((c) => c.id).map((c) => this.cell(c.id, String(sizeId))));
    }
    get grandTotal() {
        return sum(this.colors.filter((c) => c.id).map((c) => this.rowTotal(c.id)));
    }
    get ratioTotal() {
        return sum(this.sizes.map((s) => this.value.ratio[String(s.id)] || 0));
    }
    share(sizeId) {
        const total = this.grandTotal;
        return total && this.sizeTotal(sizeId) ? `${formatFloat((this.sizeTotal(sizeId) * 100) / total, { digits: [69, 0] })}%` : "";
    }
    ratioShare(sizeId) {
        const total = this.ratioTotal;
        const part = this.value.ratio[String(sizeId)] || 0;
        return total && part ? `${formatFloat((part * 100) / total, { digits: [69, 0] })}%` : "";
    }
    fmt(n) {
        return n ? formatFloat(n, { digits: [69, 0] }) : "";
    }

    sizeIdsOf(props) {
        const value = props.record.data.size_ids;
        return value?.currentIds || value?.resIds || [];
    }
    async loadSizes(props) {
        const ids = this.sizeIdsOf(props);
        const key = ids.join(",");
        if (key === this.sizeKey) {
            return;
        }
        this.sizeKey = key;
        if (!ids.length) {
            this.ui.sizes = [];
            return;
        }
        const records = await this.orm.read("tp.size", ids, ["name", "sequence", "range_id"]);
        records.sort(
            (a, b) => (m2oId(a.range_id) || 0) - (m2oId(b.range_id) || 0) || a.sequence - b.sequence || a.id - b.id
        );
        if (key === this.sizeKey) {
            this.ui.sizes = records.map((r) => ({ id: r.id, name: r.name }));
        }
    }

    // ------------------------------------------------------------ edit
    commit(value) {
        const total = sum(Object.values(value.rows).map((cells) => sum(Object.values(cells))));
        const changes = { [this.props.name]: value };
        if (total && "order_qty" in this.record.data) {
            changes.order_qty = total;
        }
        this.record.update(changes);
    }
    setCell(colorId, sizeId, ev) {
        const value = this.value;
        const cells = { ...(value.rows[colorId] || {}) };
        const qty = whole(ev.target.value);
        if (qty) {
            cells[String(sizeId)] = qty;
        } else {
            delete cells[String(sizeId)];
        }
        this.commit({ ratio: value.ratio, rows: { ...value.rows, [colorId]: cells } });
    }
    setRatio(sizeId, ev) {
        const value = this.value;
        const ratio = { ...value.ratio };
        const parts = whole(ev.target.value);
        if (parts) {
            ratio[String(sizeId)] = parts;
        } else {
            delete ratio[String(sizeId)];
        }
        this.commit({ ratio, rows: value.rows });
    }
    totalInput(colorId) {
        const typed = this.ui.totals[colorId];
        return typed !== undefined ? typed || "" : this.fmt(this.rowTotal(colorId));
    }
    setTotal(colorId, ev) {
        this.ui.totals[colorId] = whole(ev.target.value);
    }
    spread(colorId) {
        const total = this.ui.totals[colorId] ?? this.rowTotal(colorId);
        if (!total) {
            return;
        }
        const value = this.value;
        const cells = spreadByRatio(total, this.sizes.map((s) => s.id), value.ratio);
        delete this.ui.totals[colorId];
        this.commit({ ratio: value.ratio, rows: { ...value.rows, [colorId]: cells } });
    }
    spreadAll() {
        for (const color of this.colors.filter((c) => c.id)) {
            if (this.ui.totals[color.id] || this.rowTotal(color.id)) {
                this.spread(color.id);
            }
        }
    }
}

registry.category("fields").add("tp_breakdown", {
    component: BreakdownField,
    supportedTypes: ["json"],
    relatedFields: [],
    fieldDependencies: [
        { name: "size_ids", type: "many2many", relation: "tp.size" },
        { name: "order_qty", type: "integer" },
    ],
});
