import { Component, onMounted, onWillStart, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const STORE = "production_modern.scan_station";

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
 * Sewing scan station — a PC or phone at the line with a barcode scanner (a scanner types the
 * bundle code and Enter). Pick the line once; "In" at the line's start, "Out" at its end.
 * Each "Out" adds the bundle's pieces to the current hour of today's line board; the board
 * (target, output, hour by hour) stays on screen. Written hourly output is on the board form.
 * "Finishing" receives sewn bundles at finishing; "Carton" marks a carton (its label) packed.
 */
export class SewingScanStation extends Component {
    static template = "production_modern.ScanStation";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.input = useRef("code");
        this.state = useState({
            lines: [],
            lineId: remember("line") || false,
            kind: remember("kind") || "output",
            code: "",
            busy: false,
            result: null,
            board: null,
            history: [],
        });
        onWillStart(async () => {
            this.state.lines = await this.orm.searchRead(
                "qm.line",
                [["line_type", "=", "sewing"], ["gp_output_mode", "!=", "manual"]],
                ["name", "floor", "gp_output_mode"],
                { order: "sequence, name" }
            );
            if (!this.state.lines.some((l) => l.id === this.state.lineId)) {
                this.state.lineId = this.state.lines[0]?.id || false;
            }
            await this.loadBoard();
        });
        onMounted(() => this.focus());
    }

    focus() {
        this.input.el?.focus();
    }

    async loadBoard() {
        this.state.board = this.state.lineId
            ? await this.orm.call("gp.sewing.output", "gp_line_summary", [this.state.lineId])
            : null;
    }

    async onLine(ev) {
        this.state.lineId = Number(ev.target.value) || false;
        remember("line", this.state.lineId);
        this.state.result = null;
        await this.loadBoard();
        this.focus();
    }

    setKind(kind) {
        this.state.kind = kind;
        remember("kind", kind);
        this.focus();
    }

    async onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            await this.scan();
        }
    }

    async scan() {
        const code = this.state.code.trim();
        if (!code || this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            const kind = this.state.kind;
            let result;
            if (kind === "finishing") {
                result = await this.orm.call("gp.finishing.entry", "gp_finishing_scan", [code]);
            } else if (kind === "carton") {
                result = await this.orm.call("gp.carton", "gp_carton_scan", [code]);
            } else {
                result = await this.orm.call("gp.sewing.output", "gp_scan", [this.state.lineId, code, kind]);
            }
            this.state.result = result;
            if (result.ok && result.board) {
                this.state.board = result.board;
            }
            this.state.history.unshift({ code, ok: result.ok, message: result.message, kind: this.state.kind });
            this.state.history.splice(10);
        } finally {
            this.state.code = "";
            this.state.busy = false;
            this.focus();
        }
    }

    get currentHour() {
        const board = this.state.board;
        return board?.hours.find((h) => h.no === board.current_hour);
    }

    hourClass(hour) {
        const board = this.state.board;
        const classes = [];
        if (hour.no === board.current_hour) {
            classes.push("gps-now");
        }
        if (hour.qty && hour.qty >= hour.target) {
            classes.push("gps-good");
        } else if (hour.no < board.current_hour && hour.target) {
            classes.push("gps-low");
        }
        return classes.join(" ");
    }

    barWidth(hour) {
        return `width: ${Math.min(100, hour.target ? (hour.qty * 100) / hour.target : 0)}%`;
    }

    openBoard() {
        if (this.state.board?.id) {
            this.action.doAction({
                type: "ir.actions.act_window",
                res_model: "gp.sewing.board",
                res_id: this.state.board.id,
                views: [[false, "form"]],
            });
        }
    }

    get kindLabel() {
        return {
            input: _t("Line input"),
            output: _t("Line output"),
            finishing: _t("Received in finishing"),
            carton: _t("Carton packed"),
        }[this.state.kind];
    }

    get needsLine() {
        return ["input", "output"].includes(this.state.kind);
    }
}

registry.category("actions").add("production_modern.scan_station", SewingScanStation);
