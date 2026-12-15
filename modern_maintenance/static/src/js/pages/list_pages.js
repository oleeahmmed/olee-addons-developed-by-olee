import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

const { DateTime } = luxon;

/**
 * Pages of Modern Maintenance: the shared modern page of modern_theme (header, summary tiles
 * that are also filters, then Odoo's own control panel and views) over Odoo's own
 * maintenance.request / maintenance.equipment and their own forms.
 */
const startOfDay = (now) => serializeDateTime(now.startOf("day"));
const endOfDay = (now) => serializeDateTime(now.endOf("day"));
const local = (value) => (value ? DateTime.fromSQL(value, { zone: "utc" }).toLocal() : null);
const sum = (rows, field) => rows.reduce((s, r) => s + (r[field] || 0), 0);

/** 95 → "1h 35m" */
export function minutesLabel(minutes) {
    const m = Math.max(0, Math.round(minutes || 0));
    return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`;
}

class MaintenanceSummaryPage extends SummaryListPage {
    static cssPrefix = "mx";
    static storagePrefix = "modern_maintenance";
}

class RequestPage extends MaintenanceSummaryPage {
    static resModel = "maintenance.request";
    static stateField = "maintenance_type";
    get scopeDomain() {
        return [["archive", "=", false]];
    }
    get context() {
        return { default_maintenance_type: this.constructor.states[0] };
    }
}

class BreakdownsPage extends RequestPage {
    static title = _t("Breakdowns");
    static subtitle = _t("Machines that stopped — who is on it, how long they were down");
    static icon = "fa-wrench";
    static newLabel = _t("New breakdown");
    static emptyTitle = _t("No breakdown yet");
    static emptyText = _t("Report one from the Machine Desk: pick the machine, tap the problem.");
    static prefix = "breakdown";
    static types = ["kanban", "list", "pivot", "graph"];
    static states = ["corrective"];
    static statFields = ["done", "mx_downtime", "mx_stopped_at"];
    static tileNote = (rows) => _t("Downtime %s", minutesLabel(sum(rows, "mx_downtime")));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-wrench", tone: "ink" },
        { key: "down", label: _t("Down now"), icon: "fa-exclamation-circle", tone: "danger", domain: () => [["stage_id.done", "=", false]], test: (r) => !r.done },
        {
            key: "long",
            label: _t("Down over 1 hour"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: (now) => [["stage_id.done", "=", false], ["mx_stopped_at", "<", serializeDateTime(now.minus({ hours: 1 }))]],
            test: (r, now) => !r.done && r.mx_stopped_at && local(r.mx_stopped_at) < now.minus({ hours: 1 }),
        },
        {
            key: "today",
            label: _t("Stopped today"),
            icon: "fa-calendar-check-o",
            tone: "info",
            domain: (now) => [["mx_stopped_at", ">=", startOfDay(now)], ["mx_stopped_at", "<=", endOfDay(now)]],
            test: (r, now) => r.mx_stopped_at && local(r.mx_stopped_at).hasSame(now, "day"),
        },
        { key: "fixed", label: _t("Repaired"), icon: "fa-check-circle-o", tone: "success", domain: () => [["stage_id.done", "=", true]], test: (r) => r.done },
    ];
}

class PreventivePage extends RequestPage {
    static title = _t("Preventive");
    static subtitle = _t("Planned care: oiling, cleaning, timing checks — before the machine stops");
    static icon = "fa-calendar";
    static newLabel = _t("New preventive job");
    static emptyTitle = _t("No preventive job yet");
    static emptyText = _t("Plan one for a machine and make it recurrent: every week, every month…");
    static prefix = "preventive";
    static types = ["list", "kanban", "calendar"];
    static states = ["preventive"];
    static statFields = ["done", "schedule_date", "equipment_id"];
    static tileNote = (rows) => _t("%s machines", new Set(rows.map((r) => r.equipment_id?.[0] || r.id)).size);
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-calendar", tone: "ink" },
        {
            key: "due",
            label: _t("Due today / late"),
            icon: "fa-bell",
            tone: "danger",
            domain: (now) => [["stage_id.done", "=", false], ["schedule_date", "<=", endOfDay(now)]],
            test: (r, now) => !r.done && r.schedule_date && local(r.schedule_date) <= now.endOf("day"),
        },
        {
            key: "week",
            label: _t("Next 7 days"),
            icon: "fa-calendar-o",
            tone: "info",
            domain: (now) => [["stage_id.done", "=", false], ["schedule_date", ">", endOfDay(now)], ["schedule_date", "<=", endOfDay(now.plus({ days: 7 }))]],
            test: (r, now) => !r.done && r.schedule_date && local(r.schedule_date) > now.endOf("day") && local(r.schedule_date) <= now.plus({ days: 7 }).endOf("day"),
        },
        { key: "done", label: _t("Done"), icon: "fa-check-circle-o", tone: "success", domain: () => [["stage_id.done", "=", true]], test: (r) => r.done },
    ];
}

class MachinesPage extends MaintenanceSummaryPage {
    static title = _t("Machines");
    static subtitle = _t("Every machine of the floor: running or down, its line, its history");
    static icon = "fa-cogs";
    static newLabel = _t("New machine");
    static emptyTitle = _t("No machine yet");
    static emptyText = _t("Add your machines with their number, type and line — or import them from Excel.");
    static resModel = "maintenance.equipment";
    static prefix = "machine";
    static types = ["kanban", "list"];
    static stateField = "mx_status";
    static states = ["running", "down"];
    static statFields = ["mx_line"];
    static tileNote = (rows) => _t("%s lines", new Set(rows.map((r) => r.mx_line).filter(Boolean)).size);
    static tiles = [
        { key: "all", label: _t("All machines"), icon: "fa-cogs", tone: "ink" },
        { key: "down", label: _t("Down"), icon: "fa-exclamation-circle", tone: "danger", domain: () => [["mx_status", "=", "down"]], test: (r) => r.mx_status === "down" },
        { key: "running", label: _t("Running"), icon: "fa-check-circle-o", tone: "success", domain: () => [["mx_status", "=", "running"]], test: (r) => r.mx_status === "running" },
    ];
}

class NeedlesPage extends MaintenanceSummaryPage {
    static title = _t("Needle Register");
    static subtitle = _t("A new needle only against the old one — a missing piece holds the garments");
    static icon = "fa-thumb-tack";
    static newLabel = _t("New needle change");
    static emptyTitle = _t("No needle change yet");
    static emptyText = _t("Record each change: machine, operator, needle, and what came back of the old one.");
    static resModel = "mx.needle";
    static prefix = "needle";
    static types = ["list", "pivot", "graph"];
    static stateField = "state";
    static states = ["draft", "missing", "cleared"];
    static statFields = ["qty", "date", "reason"];
    static tileNote = (rows) => _t("%s needles", sum(rows, "qty"));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-thumb-tack", tone: "ink" },
        { key: "missing", label: _t("Piece missing"), icon: "fa-exclamation-triangle", tone: "danger", domain: () => [["state", "=", "missing"]], test: (r) => r.state === "missing" },
        { key: "requested", label: _t("Requested"), icon: "fa-hand-paper-o", tone: "warning", domain: () => [["state", "=", "draft"]], test: (r) => r.state === "draft" },
        {
            key: "today",
            label: _t("Today"),
            icon: "fa-calendar-check-o",
            tone: "info",
            domain: (now) => [["date", ">=", startOfDay(now)], ["date", "<=", endOfDay(now)]],
            test: (r, now) => r.date && local(r.date).hasSame(now, "day"),
        },
        { key: "broken", label: _t("Broken"), icon: "fa-chain-broken", tone: "muted", domain: () => [["reason", "=", "broken"]], test: (r) => r.reason === "broken" },
    ];
}

const actions = registry.category("actions");
actions.add("modern_maintenance.needles", NeedlesPage);
actions.add("modern_maintenance.breakdowns", BreakdownsPage);
actions.add("modern_maintenance.preventive", PreventivePage);
actions.add("modern_maintenance.machines", MachinesPage);
