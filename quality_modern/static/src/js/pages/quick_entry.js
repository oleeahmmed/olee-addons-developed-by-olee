import { Component, onWillStart, useState } from "@odoo/owl";
import { AutoComplete } from "@web/core/autocomplete/autocomplete";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const STORE = "quality_modern.quick";
const DAY_START_HOUR = 8; // the first working hour of the floor: 08:00 is "Hour 1"

function remember(key, value) {
    try {
        const all = JSON.parse(window.localStorage.getItem(STORE) || "{}");
        if (value === undefined) {
            return all[key];
        }
        all[key] = value;
        window.localStorage.setItem(STORE, JSON.stringify(all));
    } catch {
        // private window: nothing remembered
    }
    return value;
}

/** Operator search: type 2–3 letters of the name or the ID card number, pick. */
export class QmPersonPicker extends Component {
    static template = "quality_modern.QmPersonPicker";
    static components = { AutoComplete };
    static props = {
        value: { type: String, optional: true },
        placeholder: { type: String, optional: true },
        onSelect: Function,
    };

    setup() {
        this.orm = useService("orm");
    }

    get sources() {
        return [
            {
                options: async (term) => {
                    const found = await this.orm
                        .call("hr.employee", "name_search", [], { name: term || "", limit: 8 })
                        .catch(() => []);
                    if (!found.length) {
                        return [{ label: _t("No operator found") }];
                    }
                    return found.map(([id, name]) => ({ label: name, onSelect: () => this.props.onSelect(id, name) }));
                },
            },
        ];
    }
}

/**
 * Quick Entry: the QA floor's khata on one screen, entered by taps.
 *   End-line — today's sheet of the line: tap OK, tap the defect (one tap = one defective
 *              piece), Rework OK, Reject; the hour follows the clock; Undo takes a tap back.
 *   Traffic light — the line's operators from the last round, a − / + per operator, Save.
 *   Needle — operator, machine, all parts found or not, Save.
 *   Metal — detector, three test cards, pieces passed and detected, Save.
 * Everything is written at once to the usual records (qm.quick), nothing is lost.
 */
export class QualityQuickEntry extends Component {
    static template = "quality_modern.QuickEntry";
    static components = { QmPersonPicker };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            busy: false,
            tab: remember("tab") || "endline",
            lineId: remember("line") || false,
            lines: [],
            defects: [],
            allDefects: false,
            // end-line
            sheet: null,
            hourId: false,
            multi: false,
            picked: [],
            log: [],
            flash: "",
            // traffic light
            tls: null,
            tlsResult: null,
            // needle / metal
            needle: this.emptyNeedle(),
            metal: this.emptyMetal(),
            saved: [],
        });
        onWillStart(async () => {
            const data = await this.orm.call("qm.quick", "load", []);
            this.state.lines = data.lines;
            this.state.defects = data.defects;
            if (!data.lines.some((l) => l.id === this.state.lineId)) {
                this.state.lineId = data.lines[0]?.id || false;
            }
            await this.loadTab();
            this.state.loading = false;
        });
    }

    // ------------------------------------------------------------------ common
    get tabs() {
        return [
            { key: "endline", label: _t("End-line"), icon: "fa-clock-o" },
            { key: "tls", label: _t("Traffic light"), icon: "fa-circle" },
            { key: "needle", label: _t("Needle"), icon: "fa-thumb-tack" },
            { key: "metal", label: _t("Metal"), icon: "fa-magnet" },
        ];
    }

    get line() {
        return this.state.lines.find((l) => l.id === this.state.lineId);
    }

    async setTab(key) {
        this.state.tab = remember("tab", key);
        await this.loadTab();
    }

    async setLine(ev) {
        this.state.lineId = remember("line", parseInt(ev.target.value) || false);
        this.state.tlsResult = null;
        this.state.log = [];
        await this.loadTab();
    }

    async loadTab() {
        if (!this.state.lineId) {
            return;
        }
        if (this.state.tab === "endline") {
            this.setSheet(await this.orm.call("qm.quick", "endline_state", [this.state.lineId]));
        } else if (this.state.tab === "tls") {
            this.state.tls = await this.orm.call("qm.quick", "tls_state", [this.state.lineId]);
        }
    }

    async run(fn) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            return await fn();
        } finally {
            this.state.busy = false;
        }
    }

    open(model, id) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]] });
    }

    // ------------------------------------------------------------------ end-line
    setSheet(sheet) {
        this.state.sheet = sheet;
        const hours = sheet.hours;
        if (!hours.some((h) => h.id === this.state.hourId)) {
            // the hour of the clock (08:00 = Hour 1), else the last one
            const n = new Date().getHours() - DAY_START_HOUR + 1;
            const byClock = hours.find((h) => h.key === String(n));
            this.state.hourId = (byClock || hours[hours.length - 1] || {}).id || false;
        }
    }

    get hour() {
        return this.state.sheet?.hours.find((h) => h.id === this.state.hourId);
    }

    get shownDefects() {
        return this.state.allDefects ? this.state.defects : this.state.defects.slice(0, 12);
    }

    defectName(id) {
        return this.state.defects.find((d) => d.id === id)?.name || "";
    }

    async tally(kind, defectIds = [], sign = 1) {
        const sheet = this.state.sheet;
        if (!sheet || !this.state.hourId) {
            return;
        }
        await this.run(async () => {
            const hourId = this.state.hourId;
            this.setSheet(await this.orm.call("qm.quick", "endline_tally", [sheet.id, hourId, kind, defectIds, sign]));
            if (sign > 0) {
                this.state.log.unshift({ kind, defectIds, hourId, key: Date.now() });
                this.state.log.splice(8);
                const labels = { ok: _t("OK"), defect: _t("Defective"), rework_ok: _t("Rework OK"), reject: _t("Reject") };
                const names = defectIds.map((id) => this.defectName(id)).join(", ");
                this.state.flash = names ? `${labels[kind]}: ${names}` : labels[kind];
            }
        });
    }

    tapDefect(defect) {
        if (this.state.multi) {
            const picked = this.state.picked;
            const i = picked.indexOf(defect.id);
            i >= 0 ? picked.splice(i, 1) : picked.push(defect.id);
            return;
        }
        return this.tally("defect", [defect.id]);
    }

    async savePiece() {
        const ids = [...this.state.picked];
        if (!ids.length) {
            return;
        }
        await this.tally("defect", ids);
        this.state.picked = [];
    }

    async undo() {
        const last = this.state.log[0];
        if (!last) {
            return;
        }
        const keep = this.state.hourId;
        this.state.hourId = last.hourId;
        await this.tally(last.kind, last.defectIds, -1);
        this.state.hourId = keep;
        this.state.log.shift();
        this.state.flash = _t("Taken back");
    }

    async addHour() {
        await this.run(async () => {
            this.state.sheet = await this.orm.call("qm.quick", "endline_add_hour", [this.state.sheet.id]);
            this.state.hourId = this.state.sheet.hours[this.state.sheet.hours.length - 1].id;
        });
    }

    dhuTone(dhu) {
        const target = this.state.sheet?.target || 0;
        if (!target) {
            return "";
        }
        return dhu > target ? "is-bad" : dhu > target * 0.8 ? "is-warn" : "is-good";
    }

    // ------------------------------------------------------------------ traffic light
    tlsColor(row) {
        const t = this.state.tls;
        return row.defects >= t.red_at ? "red" : row.defects >= t.yellow_at ? "yellow" : "green";
    }

    step(row, by) {
        row.defects = Math.max((row.defects || 0) + by, 0);
    }

    pickOperator(target, id, name) {
        target.employee_id = id;
        target.employee = name;
    }

    addOperator() {
        this.state.tls.rows.push({ employee_id: false, employee: "", operation: "", machine: "", defects: 0, last_color: false });
    }

    removeOperator(index) {
        this.state.tls.rows.splice(index, 1);
    }

    get tlsCounts() {
        const counts = { green: 0, yellow: 0, red: 0 };
        for (const row of this.state.tls?.rows || []) {
            if (row.employee_id) {
                counts[this.tlsColor(row)]++;
            }
        }
        return counts;
    }

    async saveRound() {
        const t = this.state.tls;
        await this.run(async () => {
            this.state.tlsResult = await this.orm.call("qm.quick", "tls_save", [this.state.lineId, t.rows, t.sample_size]);
            this.state.tls = await this.orm.call("qm.quick", "tls_state", [this.state.lineId]);
        });
    }

    // ------------------------------------------------------------------ needle / metal
    emptyNeedle() {
        return { employee_id: false, employee: "", machine: "", needle_type: remember("needle_type") || "", bundle_no: "", missing: false };
    }

    emptyMetal() {
        return {
            detector: remember("detector") || "",
            style_ref: "",
            test_fe: false,
            test_non_fe: false,
            test_sus: false,
            checked_qty: "",
            detected_qty: "",
        };
    }

    get needleReady() {
        const n = this.state.needle;
        return n.employee_id && n.machine.trim();
    }

    async saveNeedle() {
        const n = this.state.needle;
        if (!this.needleReady) {
            return;
        }
        await this.run(async () => {
            remember("needle_type", n.needle_type);
            const res = await this.orm.call("qm.quick", "needle_save", [{ ...n, line_id: this.state.lineId }]);
            this.state.saved.unshift({
                model: "qm.needle.log",
                id: res.id,
                name: res.name,
                text: `${n.employee} · ${n.machine}`,
                tone: res.alert ? "bad" : "good",
                note: res.alert ? _t("Part missing — alert %s", res.alert) : _t("All parts · closed"),
            });
            this.state.needle = this.emptyNeedle();
        });
    }

    get metalReady() {
        return this.state.metal.detector.trim();
    }

    async saveMetal() {
        const m = this.state.metal;
        if (!this.metalReady) {
            return;
        }
        await this.run(async () => {
            remember("detector", m.detector);
            const res = await this.orm.call("qm.quick", "metal_save", [{ ...m, line_id: this.state.lineId }]);
            this.state.saved.unshift({
                model: "qm.metal.check",
                id: res.id,
                name: res.name,
                text: `${m.detector} · ${m.checked_qty || 0} pcs`,
                tone: res.result === "fail" ? "bad" : "good",
                note: !res.calibration_ok
                    ? _t("Calibration failed — stop the detector")
                    : res.result === "fail"
                      ? _t("Metal detected — open it to say what was done")
                      : _t("Passed"),
            });
            this.state.metal = this.emptyMetal();
        });
    }
}

registry.category("actions").add("quality_modern.quick", QualityQuickEntry);
