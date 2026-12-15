import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const newKey = () => Math.random().toString(36).slice(2, 12);
const isBlank = (v) => v === undefined || v === null || v === "" || v === false;
const num = (v) => {
    if (isBlank(v)) {
        return null;
    }
    const n = parseFloat(String(v).replace(",", "."));
    return Number.isFinite(n) ? Math.round(n * 100) / 100 : null;
};
const m2oId = (v) => (Array.isArray(v) ? v[0] : v?.id || v || false);

/**
 * The spec sheet of a tech pack (tp.techpack spec_sheet): points of measure as rows, the
 * style's sizes as columns, tolerances and the grade (increment per size). "Grade" fills every
 * size from the base size; "Load template" brings the garment type's points of measure.
 * Values are stored as {rows: [{key, code, name, method, tol_minus, tol_plus, grade, critical,
 * values: {size id: value}}]}.
 */
export class SpecSheetField extends Component {
    static template = "techpack_modern.SpecSheetField";
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.ui = useState({ sizes: [], showMethod: true });
        this.sizeKey = "";
        onWillStart(() => this.loadSizes(this.props));
        onWillUpdateProps((next) => this.loadSizes(next));
    }

    // ------------------------------------------------------------ data

    get record() {
        return this.props.record;
    }
    get rows() {
        return this.record.data[this.props.name]?.rows || [];
    }
    get sizes() {
        return this.ui.sizes;
    }
    get baseId() {
        return m2oId(this.record.data.base_size_id);
    }
    get unit() {
        return this.record.data.spec_unit === "inch" ? "inch" : "cm";
    }
    get garmentId() {
        return m2oId(this.record.data.garment_type_id);
    }
    get readonly() {
        return this.props.readonly;
    }
    get keyCount() {
        return this.rows.filter((r) => r.critical).length;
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

    commit(rows) {
        this.record.update({ [this.props.name]: { rows } });
    }
    cloneRows() {
        return this.rows.map((r) => ({ ...r, values: { ...(r.values || {}) } }));
    }

    // ------------------------------------------------------------ display

    display(value) {
        if (isBlank(value)) {
            return "";
        }
        return String(value);
    }
    cellValue(row, size) {
        return this.display((row.values || {})[String(size.id)]);
    }
    isBase(size) {
        return size.id === this.baseId;
    }
    /** The value of the base size, and whether a row can be graded. */
    canGrade(row) {
        return !isBlank((row.values || {})[String(this.baseId)]);
    }

    // ------------------------------------------------------------ edit

    setField(index, field, ev) {
        const rows = this.cloneRows();
        const raw = ev.target.value;
        rows[index][field] = ["tol_minus", "tol_plus", "grade"].includes(field) ? num(raw) ?? 0 : raw;
        this.commit(rows);
    }
    setValue(index, size, ev) {
        const rows = this.cloneRows();
        const value = num(ev.target.value);
        if (value === null) {
            delete rows[index].values[String(size.id)];
        } else {
            rows[index].values[String(size.id)] = value;
        }
        this.commit(rows);
    }
    toggleKey(index) {
        const rows = this.cloneRows();
        rows[index].critical = !rows[index].critical;
        this.commit(rows);
    }
    addRow() {
        const rows = this.cloneRows();
        const used = new Set(rows.map((r) => r.code));
        const code = [...LETTERS].find((l) => !used.has(l)) || "";
        rows.push({ key: newKey(), code, name: "", method: "", tol_minus: 1, tol_plus: 1, grade: 0, critical: false, values: {} });
        this.commit(rows);
    }
    removeRow(index) {
        const rows = this.cloneRows();
        rows.splice(index, 1);
        this.commit(rows);
    }
    moveRow(index, delta) {
        const rows = this.cloneRows();
        const target = index + delta;
        if (target < 0 || target >= rows.length) {
            return;
        }
        [rows[index], rows[target]] = [rows[target], rows[index]];
        this.commit(rows);
    }

    /** Every size from the base size and the grade: base ± steps × grade. */
    grade() {
        const sizes = this.sizes;
        const baseIndex = sizes.findIndex((s) => s.id === this.baseId);
        if (baseIndex < 0) {
            this.notification.add(_t("Choose the base size first."), { type: "warning" });
            return;
        }
        const rows = this.cloneRows();
        let graded = 0;
        for (const row of rows) {
            const base = num(row.values[String(this.baseId)]);
            if (base === null) {
                continue;
            }
            const grade = num(row.grade) || 0;
            sizes.forEach((size, i) => {
                row.values[String(size.id)] = Math.round((base + (i - baseIndex) * grade) * 100) / 100;
            });
            graded++;
        }
        this.commit(rows);
        this.notification.add(
            graded
                ? _t("%s points of measure graded from size %s.", graded, sizes[baseIndex].name)
                : _t("Enter the base size values first."),
            { type: graded ? "success" : "warning" }
        );
    }

    async loadTemplate() {
        if (!this.garmentId) {
            this.notification.add(_t("Choose the garment type first."), { type: "warning" });
            return;
        }
        const load = async () => {
            const rows = await this.orm.call("tp.techpack", "get_spec_template", [
                [],
                this.garmentId,
                this.sizes.map((s) => s.id),
                this.baseId || false,
            ]);
            this.commit(rows);
        };
        if (this.rows.length) {
            this.dialog.add(ConfirmationDialog, {
                title: _t("Load the template?"),
                body: _t("The points of measure of the garment type replace the %s rows of this spec sheet.", this.rows.length),
                confirmLabel: _t("Replace"),
                confirm: load,
                cancel: () => {},
            });
        } else {
            await load();
        }
    }

    toggleMethod() {
        this.ui.showMethod = !this.ui.showMethod;
    }

    /** Arrow keys and Enter move between the size cells, like a spreadsheet. */
    onCellKey(ev) {
        const moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], Enter: [1, 0] };
        const move = moves[ev.key];
        if (!move) {
            return;
        }
        const cell = ev.target.closest("td");
        const row = cell?.parentElement;
        if (!row) {
            return;
        }
        const col = [...row.children].indexOf(cell);
        const targetRow = move[0] > 0 ? row.nextElementSibling : row.previousElementSibling;
        const input = targetRow?.children[col]?.querySelector("input");
        if (input) {
            ev.preventDefault();
            input.focus();
            input.select();
        }
    }
}

registry.category("fields").add("tp_spec_sheet", {
    component: SpecSheetField,
    supportedTypes: ["json"],
    relatedFields: [],
    fieldDependencies: [
        { name: "size_ids", type: "many2many", relation: "tp.size" },
        { name: "base_size_id", type: "many2one", relation: "tp.size" },
        { name: "garment_type_id", type: "many2one", relation: "tp.garment.type" },
        { name: "spec_unit", type: "selection" },
    ],
});
