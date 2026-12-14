import { Component, onWillStart, onWillUnmount, useExternalListener, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { minutesLabel } from "./list_pages";

const { DateTime } = luxon;
const REFRESH_MS = 60000; // breakdowns reported from other phones appear within a minute
const STORE = "modern_maintenance.desk";
// a scanned QR sticker lands on /odoo/maintenance-desk?machine=<id> (read before the router rewrites the URL)
let scannedMachine = Number(new URLSearchParams(window.location.search).get("machine")) || 0;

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

/**
 * Machine Desk — the floor's Andon board.
 *   Every machine is a tile, grouped by line: green running, red down (with its clock).
 *   Tap a running machine → report it (problem, note, "Machine stopped").
 *   Tap a down machine → "Start repair", then "Running again".
 *   Beside the board: the down queue (oldest first) and preventive jobs due.
 * Everything is written to Odoo's own maintenance requests (mx.desk), with the user's rights.
 */
export class MaintenanceDesk extends Component {
    static template = "modern_maintenance.Desk";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            busy: false,
            data: { machines: [], stats: {}, down: [], due: [], problems: [] },
            line: remember("line") || "",
            query: "",
            sheet: null, // { kind: "report" | "down", machine, row }
            problemId: false,
            note: "",
            now: DateTime.now(),
        });
        onWillStart(async () => {
            await this.reload();
            const machine = scannedMachine && this.state.data.machines.find((m) => m.id === scannedMachine);
            scannedMachine = 0;
            if (machine) {
                this.state.line = "";
                this.tapMachine(machine);
            }
        });
        const tick = setInterval(() => (this.state.now = DateTime.now()), 30000);
        const refresh = setInterval(() => !this.state.busy && !this.state.sheet && this.reload(), REFRESH_MS);
        onWillUnmount(() => {
            clearInterval(tick);
            clearInterval(refresh);
        });
        useExternalListener(window, "keydown", (ev) => ev.key === "Escape" && this.closeSheet());
    }

    // ------------------------------------------------------------------ data
    async run(method, args = []) {
        if (this.state.busy) {
            return null;
        }
        this.state.busy = true;
        try {
            const data = await this.orm.call("mx.desk", method, args);
            this.state.data = data;
            this.state.now = DateTime.now();
            if (this.state.line && !this.lines.includes(this.state.line)) {
                this.state.line = remember("line", "");
            }
            return data;
        } catch (error) {
            const message = error?.data?.message || error?.message || _t("Something went wrong, please try again.");
            this.notification.add(message, { type: "danger" });
            return null;
        } finally {
            this.state.busy = false;
            this.state.loading = false;
        }
    }
    reload() {
        return this.run("load");
    }

    // ------------------------------------------------------------------ board
    get lines() {
        return [...new Set(this.state.data.machines.map((m) => m.line).filter(Boolean))].sort();
    }
    setLine(ev) {
        this.state.line = remember("line", ev.target.value);
    }
    get groups() {
        const q = this.state.query.trim().toLowerCase();
        const groups = new Map();
        for (const m of this.state.data.machines) {
            if (this.state.line && m.line !== this.state.line) {
                continue;
            }
            if (q && !`${m.name} ${m.category} ${m.line}`.toLowerCase().includes(q)) {
                continue;
            }
            const key = m.line || "";
            if (!groups.has(key)) {
                groups.set(key, { key: key || "-", line: key || _t("No line"), machines: [], down: 0 });
            }
            const g = groups.get(key);
            g.machines.push(m);
            g.down += m.down ? 1 : 0;
        }
        // lines in order, machines without a line last
        return [...groups.values()].sort((a, b) => (a.key === "-") - (b.key === "-") || a.line.localeCompare(b.line));
    }
    downRow(machine) {
        return this.state.data.down.find((r) => r.id === machine.request_id);
    }
    tapMachine(machine) {
        const row = machine.down && this.downRow(machine);
        this.state.problemId = false;
        this.state.note = "";
        this.state.sheet = row ? { kind: "down", machine, row } : { kind: "report", machine };
    }
    tapRow(row) {
        const machine = this.state.data.machines.find((m) => m.id === row.machine_id) || { id: row.machine_id, name: row.machine, line: row.location };
        this.state.sheet = { kind: "down", machine, row };
    }
    closeSheet() {
        this.state.sheet = null;
    }

    // ------------------------------------------------------------------ actions
    pickProblem(id) {
        this.state.problemId = this.state.problemId === id ? false : id;
    }
    async report() {
        const machine = this.state.sheet?.machine;
        if (!machine) {
            return;
        }
        const data = await this.run("report", [machine.id, this.state.problemId || false, this.state.note || ""]);
        if (!data) {
            return;
        }
        this.closeSheet();
        this.notification.add(
            data.duplicate
                ? _t("%s was already reported — the mechanic has it.", machine.name)
                : _t("%s reported. The mechanic sees it now.", machine.name),
            { type: data.duplicate ? "warning" : "success" }
        );
    }
    async start(row) {
        if (await this.run("start", [row.id])) {
            this.closeSheet();
        }
    }
    async finish(row, message) {
        if (await this.run("finish", [row.id])) {
            this.closeSheet();
            this.notification.add(message, { type: "success" });
        }
    }
    openRequest(id) {
        this.closeSheet();
        this.action.doAction({ type: "ir.actions.act_window", res_model: "maintenance.request", res_id: id, views: [[false, "form"]] });
    }
    openPage(xmlid) {
        this.action.doAction(xmlid);
    }
    newMachine() {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "maintenance.equipment", views: [[false, "form"]], target: "current" });
    }

    // ------------------------------------------------------------------ display
    minutesSince(value) {
        if (!value) {
            return 0;
        }
        return Math.max(0, this.state.now.diff(DateTime.fromSQL(value, { zone: "utc" }), "minutes").minutes);
    }
    since(value) {
        return minutesLabel(this.minutesSince(value));
    }
    when(value) {
        return value ? DateTime.fromSQL(value, { zone: "utc" }).toLocal().toFormat("d MMM, HH:mm") : _t("No date");
    }
    get stats() {
        const s = this.state.data.stats || {};
        const total = s.machines || 0;
        const running = Math.max(total - (s.down || 0), 0);
        return [
            { key: "down", label: _t("Down now"), value: s.down || 0, note: s.down ? _t("waiting for a mechanic") : _t("all running"), tone: s.down ? "bad" : "good" },
            { key: "running", label: _t("Running"), value: total ? `${Math.round((running * 100) / total)}%` : "—", note: _t("%s of %s machines", running, total), tone: "" },
            { key: "today", label: _t("Stopped today"), value: s.today || 0, note: _t("breakdowns since midnight"), tone: "" },
            { key: "downtime", label: _t("Downtime today"), value: minutesLabel(s.downtime), note: _t("lost machine time"), tone: s.downtime > 60 ? "warn" : "" },
        ];
    }
}

registry.category("actions").add("modern_maintenance.desk", MaintenanceDesk);
