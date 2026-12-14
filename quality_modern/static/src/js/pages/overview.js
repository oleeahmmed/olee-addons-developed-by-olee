import { Component, onWillStart, useState } from "@odoo/owl";
import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";

const { DateTime } = luxon;

/**
 * Quality overview: today's work (checks to do, open / critical alerts), the last 30 days
 * (inspections passed, DHU, fabric rejections), the top defects (Pareto), DHU by line and
 * the latest inspections. Every tile opens the page behind it.
 */
export class QualityOverview extends Component {
    static template = "quality_modern.Overview";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ loading: true, data: null, canCreate: false });
        onWillStart(async () => {
            const [canCreate] = await Promise.all([
                user.checkAccessRight("qm.inspection", "create").catch(() => false),
                this.load(),
            ]);
            this.state.canCreate = canCreate;
        });
    }

    get firstName() {
        return (user.name || "").split(" ")[0];
    }

    async load() {
        const since = serializeDateTime(DateTime.now().minus({ days: 30 }).startOf("day"));
        const done30 = [["state", "=", "done"], ["date", ">=", since]];
        const safe = (promise, fallback) => promise.catch(() => fallback);
        const [
            checksTodo, checksFailed, alertsOpen, alertsCritical, inspections, fabrics, defects, lines, recent, openAlerts,
        ] = await Promise.all([
            safe(this.orm.searchCount("qm.check", [["quality_state", "=", "none"]]), 0),
            safe(this.orm.searchCount("qm.check", [["quality_state", "=", "fail"], ["control_date", ">=", since]]), 0),
            safe(this.orm.searchCount("qm.alert", [["done", "=", false]]), 0),
            safe(this.orm.searchCount("qm.alert", [["done", "=", false], ["severity", "=", "critical"]]), 0),
            safe(this.orm.searchRead("qm.inspection", done30, ["result", "total_defects", "checked_qty"], { limit: 5000 }), []),
            safe(this.orm.searchRead("qm.fabric.inspection", done30, ["result", "roll_count", "rejected_rolls", "total_length"], { limit: 2000 }), []),
            safe(this.orm.formattedReadGroup("qm.inspection.defect", [["inspection_id.date", ">=", since]], ["defect_id"], ["qty:sum"]), []),
            safe(this.orm.formattedReadGroup("qm.inspection", [...done30, ["line_id", "!=", false]], ["line_id"], ["total_defects:sum", "checked_qty:sum"]), []),
            safe(this.orm.searchRead("qm.inspection", [["state", "!=", "cancel"]], ["name", "inspection_type", "partner_id", "style_ref", "dhu", "result", "date", "state"], { limit: 6, order: "date desc, id desc" }), []),
            safe(this.orm.searchRead("qm.alert", [["done", "=", false]], ["name", "title", "severity", "user_id", "date_deadline", "stage_id"], { limit: 6 }), []),
        ]);
        const passed = inspections.filter((i) => i.result === "pass").length;
        const judged = inspections.filter((i) => i.result !== "pending").length;
        const defectsTotal = inspections.reduce((s, i) => s + (i.total_defects || 0), 0);
        const checked = inspections.reduce((s, i) => s + (i.checked_qty || 0), 0);
        const rolls = fabrics.reduce((s, f) => s + (f.roll_count || 0), 0);
        const rejectedRolls = fabrics.reduce((s, f) => s + (f.rejected_rolls || 0), 0);
        const topDefects = defects
            .map((d) => ({ id: d.defect_id?.[0], name: d.defect_id?.[1], qty: d["qty:sum"] || 0 }))
            .sort((a, b) => b.qty - a.qty)
            .slice(0, 8);
        const maxDefect = Math.max(1, ...topDefects.map((d) => d.qty));
        const lineRows = lines
            .map((l) => ({
                id: l.line_id?.[0],
                name: l.line_id?.[1] || "",
                dhu: l["checked_qty:sum"] ? (l["total_defects:sum"] * 100) / l["checked_qty:sum"] : 0,
                checked: l["checked_qty:sum"] || 0,
            }))
            .sort((a, b) => b.dhu - a.dhu);
        const maxDhu = Math.max(1, ...lineRows.map((l) => l.dhu));
        this.state.data = {
            checksTodo,
            checksFailed,
            alertsOpen,
            alertsCritical,
            inspectionCount: inspections.length,
            passRate: judged ? Math.round((passed * 100) / judged) : null,
            dhu: checked ? ((defectsTotal * 100) / checked).toFixed(2) : "0.00",
            checked,
            rolls,
            rejectedRolls,
            fabricLength: Math.round(fabrics.reduce((s, f) => s + (f.total_length || 0), 0)),
            defects: topDefects.map((d) => ({
                ...d,
                name: d.name || _t("Undefined"),
                width: Math.round((d.qty * 100) / maxDefect),
            })),
            lines: lineRows.map((l) => ({ ...l, dhuText: l.dhu.toFixed(2), width: Math.round((l.dhu * 100) / maxDhu) })),
            recent,
            openAlerts,
        };
        this.state.loading = false;
    }

    typeLabel(type) {
        return {
            incoming: _t("Incoming"),
            inline: _t("Inline"),
            endline: _t("End-line"),
            pre_final: _t("Pre-final"),
            final: _t("Final"),
        }[type] || type;
    }
    resultLabel(result) {
        return { pass: _t("Passed"), fail: _t("Failed"), pending: _t("Pending") }[result] || "";
    }

    open(xmlid) {
        return this.action.doAction(xmlid);
    }
    openRecord(model, id) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]] });
    }
    newInspection(type) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "qm.inspection",
            views: [[false, "form"]],
            context: { default_inspection_type: type },
        });
    }
}

registry.category("actions").add("quality_modern.overview", QualityOverview);
