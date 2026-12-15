import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { STATUS_LABELS } from "../fields/flow_field";

const { DateTime } = luxon;

// page (client action) of each step of the flow
const STEP_ACTIONS = {
    plan: "quality_modern.action_plans",
    incoming: "quality_modern.action_incoming",
    fabric: "quality_modern.action_fabric",
    cutting: "quality_modern.action_cutting",
    inline: "quality_modern.action_inline",
    endline: "quality_modern.action_endline",
    finishing: "quality_modern.action_finishing",
    final: "quality_modern.action_final",
    packing: "quality_modern.action_packing",
};

/**
 * Quality overview: the order-to-shipment flow (9 steps, what is open and how each step did
 * in the last 30 days), the orders in production with their 9 steps, top defects, DHU by
 * line, open alerts and the latest failures. Numbers come from qm.overview get_data.
 */
export class QualityOverview extends Component {
    static template = "quality_modern.Overview";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ loading: true, refreshing: false, data: null, canCreate: false });
        onWillStart(async () => {
            const [canCreate] = await Promise.all([
                user.checkAccessRight("qm.plan", "create").catch(() => false),
                this.load(),
            ]);
            this.state.canCreate = canCreate;
        });
    }

    get firstName() {
        return (user.name || "").split(" ")[0];
    }
    get greeting() {
        const hour = DateTime.now().hour;
        return hour < 12 ? _t("Good morning") : hour < 17 ? _t("Good afternoon") : _t("Good evening");
    }
    get todayLabel() {
        return DateTime.now().toFormat("cccc, d LLLL");
    }
    /** Pass rate of the last 30 days as a verdict: tone (ring colour) and a short title. */
    get health() {
        const rate = this.state.data && this.state.data.kpis.pass_rate;
        if (rate === null || rate === undefined) {
            return { tone: "is-none", title: _t("No inspection closed yet"), rate: 0 };
        }
        if (rate >= 95) {
            return { tone: "is-good", title: _t("Excellent"), rate };
        }
        if (rate >= 85) {
            return { tone: "is-good", title: _t("On track"), rate };
        }
        if (rate >= 70) {
            return { tone: "is-warn", title: _t("Needs attention"), rate };
        }
        return { tone: "is-bad", title: _t("At risk"), rate };
    }

    async load() {
        try {
            const data = await this.orm.call("qm.overview", "get_data", []);
            const maxDefect = Math.max(1, ...data.defects.map((d) => d.qty));
            const totalDefects = data.defects.reduce((sum, d) => sum + d.qty, 0) || 1;
            data.defects = data.defects.map((d) => ({
                ...d,
                width: Math.round((d.qty * 100) / maxDefect),
                share: Math.round((d.qty * 100) / totalDefects),
            }));
            // a step's colour: failed in the period, work open now, passed, or not started
            data.stages = data.stages.map((s) => ({
                ...s,
                tone: s.fail ? "fail" : s.open ? "progress" : s.pass ? "pass" : "todo",
            }));
            const maxDhu = Math.max(1, ...data.lines.map((l) => Math.max(l.dhu_value, l.target || 0)));
            data.lines = data.lines.map((l) => ({
                ...l,
                width: Math.round((l.dhu_value * 100) / maxDhu),
                targetAt: l.target ? Math.round((l.target * 100) / maxDhu) : null,
                over: l.target && l.dhu_value > l.target,
            }));
            this.state.data = data;
        } catch {
            this.state.data = null;
        }
        this.state.loading = false;
    }

    async refresh() {
        this.state.refreshing = true;
        await this.load();
        this.state.refreshing = false;
    }

    initials(text) {
        const words = (text || "").replace(/[^\p{L}\p{N} ]/gu, " ").split(" ").filter(Boolean);
        return ((words[0] || "?")[0] + (words[1] ? words[1][0] : (words[0] || "")[1] || "")).toUpperCase();
    }
    relative(date) {
        return date ? DateTime.fromSQL(date, { zone: "utc" }).toRelative() : "";
    }

    statusLabel(status) {
        return STATUS_LABELS[status] || "";
    }
    shipLabel(date) {
        if (!date) {
            return _t("No ship date");
        }
        const days = Math.round(DateTime.fromISO(date).diff(DateTime.now().startOf("day"), "days").days);
        if (days < 0) {
            return _t("%s days late", -days);
        }
        if (days === 0) {
            return _t("Ships today");
        }
        return _t("Ships in %s days", days);
    }
    shipTone(date) {
        if (!date) {
            return "";
        }
        const days = DateTime.fromISO(date).diff(DateTime.now().startOf("day"), "days").days;
        return days < 0 ? "is-late" : days <= 7 ? "is-soon" : "";
    }

    openStep(key) {
        return this.action.doAction(STEP_ACTIONS[key]);
    }
    open(xmlid) {
        return this.action.doAction(xmlid);
    }
    openRecord(model, id) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]] });
    }
    newPlan() {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: "qm.plan", views: [[false, "form"]] });
    }
    newInspection(stage) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "qm.inspection",
            views: [[false, "form"]],
            context: { default_stage: stage },
        });
    }
}

registry.category("actions").add("quality_modern.overview", QualityOverview);
