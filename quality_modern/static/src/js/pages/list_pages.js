import { serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { ListPage } from "@modern_theme/js/app_kit/list_page";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

/**
 * Pages of Modern Quality: the shared modern page of modern_theme (header, summary tiles
 * that are also filters, then Odoo's own control panel and views). Records open in the
 * module's own forms (views/qm_*_views.xml).
 */
const PAGE = { cssPrefix: "qm", storagePrefix: "quality_modern" };
const sum = (rows, field) => rows.reduce((s, r) => s + (r[field] || 0), 0);
const fmt = (value, digits = 2) => (Number(value) || 0).toFixed(digits);
const day = (dt) => serializeDate(dt);

class QualitySummaryPage extends SummaryListPage {
    static cssPrefix = PAGE.cssPrefix;
    static storagePrefix = PAGE.storagePrefix;
}

// --------------------------------------------------------------------------- inspections

const dhuNote = (rows) => {
    const checked = sum(rows, "checked_qty");
    return checked ? _t("DHU %s · %s pcs", fmt((sum(rows, "total_defects") * 100) / checked), checked) : _t("No piece checked");
};

class InspectionsPage extends QualitySummaryPage {
    static title = _t("Inspections");
    static subtitle = _t("AQL final and incoming inspections, inline and end-line DHU checks");
    static icon = "fa-search";
    static newLabel = _t("New inspection");
    static emptyTitle = _t("No inspection yet");
    static emptyText = _t("Final / pre-shipment inspections follow AQL; inline and end-line follow the line's DHU.");
    static resModel = "qm.inspection";
    static prefix = "inspection";
    static types = ["list", "kanban", "pivot", "graph"];
    static states = ["draft", "progress", "done"];
    static statFields = ["inspection_type", "result", "total_defects", "checked_qty"];
    static tileNote = dhuNote;
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-search", tone: "ink" },
        {
            key: "inline",
            label: _t("Inline / End-line"),
            icon: "fa-random",
            tone: "info",
            domain: () => [["inspection_type", "in", ["inline", "endline"]]],
            test: (r) => ["inline", "endline"].includes(r.inspection_type),
        },
        {
            key: "final",
            label: _t("Final / Pre-final"),
            icon: "fa-truck",
            tone: "muted",
            domain: () => [["inspection_type", "in", ["pre_final", "final"]]],
            test: (r) => ["pre_final", "final"].includes(r.inspection_type),
        },
        {
            key: "incoming",
            label: _t("Incoming"),
            icon: "fa-sign-in",
            tone: "muted",
            domain: () => [["inspection_type", "=", "incoming"]],
            test: (r) => r.inspection_type === "incoming",
        },
        { key: "pass", label: _t("Passed"), icon: "fa-check-circle-o", tone: "success", domain: () => [["result", "=", "pass"]], test: (r) => r.result === "pass" },
        { key: "fail", label: _t("Failed"), icon: "fa-times-circle-o", tone: "danger", domain: () => [["result", "=", "fail"]], test: (r) => r.result === "fail" },
    ];
}

// --------------------------------------------------------------------------- fabric

class FabricPage extends QualitySummaryPage {
    static title = _t("Fabric Inspection");
    static subtitle = _t("4-point system: points per 100 yd², roll by roll, before cutting");
    static icon = "fa-th";
    static newLabel = _t("New fabric inspection");
    static emptyTitle = _t("No fabric inspected yet");
    static emptyText = _t("Inspect received fabric rolls with the 4-point system before they go to cutting.");
    static resModel = "qm.fabric.inspection";
    static prefix = "fabric";
    static types = ["list", "pivot"];
    static states = ["draft", "progress", "done"];
    static statFields = ["result", "total_length", "roll_count", "rejected_rolls"];
    static tileNote = (rows) => _t("%s rolls · %s yd", sum(rows, "roll_count"), fmt(sum(rows, "total_length"), 0));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-th", tone: "ink" },
        { key: "progress", label: _t("In progress"), icon: "fa-spinner", tone: "info", domain: () => [["state", "=", "progress"]], test: (r) => r.state === "progress" },
        { key: "pass", label: _t("Accepted"), icon: "fa-check-circle-o", tone: "success", domain: () => [["result", "=", "pass"]], test: (r) => r.result === "pass" },
        { key: "fail", label: _t("Rejected"), icon: "fa-times-circle-o", tone: "danger", domain: () => [["result", "=", "fail"]], test: (r) => r.result === "fail" },
    ];
}

// --------------------------------------------------------------------------- checks

class ChecksPage extends QualitySummaryPage {
    static title = _t("Quality Checks");
    static subtitle = _t("Checks of the control points on receipts, deliveries and manufacturing orders");
    static icon = "fa-check-square-o";
    static newLabel = _t("New check");
    static emptyTitle = _t("No quality check");
    static emptyText = _t("Add control points: checks then appear here on every matching operation.");
    static resModel = "qm.check";
    static prefix = "check";
    static types = ["list", "kanban", "pivot", "graph"];
    static stateField = "quality_state";
    static states = ["none", "pass", "fail"];
    static statFields = ["control_date"];
    static tileNote = () => "";
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-check-square-o", tone: "ink" },
        { key: "todo", label: _t("To do"), icon: "fa-hourglass-half", tone: "warning", domain: () => [["quality_state", "=", "none"]], test: (r) => r.quality_state === "none" },
        { key: "pass", label: _t("Passed"), icon: "fa-check-circle-o", tone: "success", domain: () => [["quality_state", "=", "pass"]], test: (r) => r.quality_state === "pass" },
        { key: "fail", label: _t("Failed"), icon: "fa-times-circle-o", tone: "danger", domain: () => [["quality_state", "=", "fail"]], test: (r) => r.quality_state === "fail" },
    ];
}

// --------------------------------------------------------------------------- alerts

class AlertsPage extends QualitySummaryPage {
    static title = _t("Quality Alerts");
    static subtitle = _t("Problems to solve: root cause, containment, corrective and preventive action");
    static icon = "fa-bell";
    static newLabel = _t("New alert");
    static emptyTitle = _t("No quality alert");
    static emptyText = _t("Raise an alert from a failed check or inspection, or create one here.");
    static resModel = "qm.alert";
    static prefix = "alert";
    static types = ["kanban", "list", "pivot", "graph", "activity"];
    static statFields = ["done", "severity", "priority", "date_deadline", "affected_qty"];
    static tileNote = (rows) => _t("%s pcs affected", fmt(sum(rows, "affected_qty"), 0));
    static tiles = [
        { key: "all", label: _t("All alerts"), icon: "fa-bell", tone: "ink" },
        { key: "open", label: _t("Open"), icon: "fa-folder-open-o", tone: "info", domain: () => [["done", "=", false]], test: (r) => !r.done },
        {
            key: "critical",
            label: _t("Critical"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: () => [["done", "=", false], ["severity", "=", "critical"]],
            test: (r) => !r.done && r.severity === "critical",
        },
        {
            key: "late",
            label: _t("Past deadline"),
            icon: "fa-clock-o",
            tone: "warning",
            domain: (now) => [["done", "=", false], ["date_deadline", "<", day(now)]],
            test: (r, now) => !r.done && r.date_deadline && r.date_deadline < day(now),
        },
        { key: "closed", label: _t("Closed"), icon: "fa-check-circle-o", tone: "success", domain: () => [["done", "=", true]], test: (r) => r.done },
    ];
    get baseDomain() {
        return [];
    }
}

// --------------------------------------------------------------------------- control points

class PointsPage extends ListPage {
    static title = _t("Control Points");
    static subtitle = _t("What to check, on which operations and products, and how often");
    static icon = "fa-crosshairs";
    static newLabel = _t("New control point");
    static emptyTitle = _t("No control point yet");
    static emptyText = _t('E.g. "GSM check" on fabric receipts or "Metal detection" before delivery.');
    static resModel = "qm.point";
    static prefix = "point";
    static types = ["list"];
    static cssPrefix = PAGE.cssPrefix;
    static storagePrefix = PAGE.storagePrefix;
}

// --------------------------------------------------------------------------- floor QC

const today = (now) => day(now);

class TlsPage extends QualitySummaryPage {
    static title = _t("Traffic Light");
    static subtitle = _t("Inline QC per operator: green, yellow, red — red twice in a row raises an alert");
    static icon = "fa-circle";
    static newLabel = _t("New round");
    static emptyTitle = _t("No traffic light round yet");
    static emptyText = _t("Walk the line, check 7 pieces of every operator and give each a colour.");
    static resModel = "qm.tls.round";
    static prefix = "tls";
    static types = ["list", "pivot"];
    static states = ["draft", "done"];
    static statFields = ["date", "line_color", "red_count", "repeat_red_count", "operator_count", "total_defects", "checked_qty"];
    static tileNote = (rows) => {
        const checked = sum(rows, "checked_qty");
        return checked ? _t("%s red · DHU %s", sum(rows, "red_count"), fmt((sum(rows, "total_defects") * 100) / checked)) : _t("No piece checked");
    };
    static tiles = [
        { key: "all", label: _t("All rounds"), icon: "fa-circle", tone: "ink" },
        { key: "today", label: _t("Today"), icon: "fa-calendar-check-o", tone: "info", domain: (now) => [["date", "=", today(now)]], test: (r, now) => r.date === today(now) },
        { key: "red", label: _t("Red line"), icon: "fa-exclamation-circle", tone: "danger", domain: () => [["line_color", "=", "red"]], test: (r) => r.line_color === "red" },
        { key: "repeat", label: _t("Red again"), icon: "fa-exclamation-triangle", tone: "warning", domain: () => [["repeat_red_count", ">", 0]], test: (r) => r.repeat_red_count > 0 },
        { key: "green", label: _t("All green"), icon: "fa-check-circle-o", tone: "success", domain: () => [["line_color", "=", "green"]], test: (r) => r.line_color === "green" },
    ];
}

class EndlinePage extends QualitySummaryPage {
    static title = _t("Hourly End-line");
    static subtitle = _t("Every hour: pieces checked, defects, rework and rejects — DHU and first pass yield per line");
    static icon = "fa-clock-o";
    static newLabel = _t("New end-line sheet");
    static emptyTitle = _t("No end-line sheet yet");
    static emptyText = _t("One sheet per line and day: the end-line checker fills one row every hour.");
    static resModel = "qm.endline.sheet";
    static prefix = "endline";
    static types = ["list", "pivot", "graph"];
    static states = ["draft", "done"];
    static statFields = ["date", "result", "checked_qty", "defect_count", "defective_qty", "reject_qty"];
    static tileNote = (rows) => {
        const checked = sum(rows, "checked_qty");
        if (!checked) {
            return _t("No piece checked");
        }
        return _t("DHU %s · FPY %s", fmt((sum(rows, "defect_count") * 100) / checked), `${fmt(((checked - sum(rows, "defective_qty")) * 100) / checked, 1)}%`);
    };
    static tiles = [
        { key: "all", label: _t("All sheets"), icon: "fa-clock-o", tone: "ink" },
        { key: "today", label: _t("Today"), icon: "fa-calendar-check-o", tone: "info", domain: (now) => [["date", "=", today(now)]], test: (r, now) => r.date === today(now) },
        { key: "pass", label: _t("Within target"), icon: "fa-check-circle-o", tone: "success", domain: () => [["result", "=", "pass"]], test: (r) => r.result === "pass" },
        { key: "fail", label: _t("Over target"), icon: "fa-times-circle-o", tone: "danger", domain: () => [["result", "=", "fail"]], test: (r) => r.result === "fail" },
    ];
}

class NeedlePage extends QualitySummaryPage {
    static title = _t("Needle Register");
    static subtitle = _t("Needle policy: every broken needle, its parts, the garment and who verified it");
    static icon = "fa-thumb-tack";
    static newLabel = _t("Record broken needle");
    static emptyTitle = _t("No broken needle recorded");
    static emptyText = _t("A new needle is issued only against all the parts of the broken one.");
    static resModel = "qm.needle.log";
    static prefix = "needle";
    static types = ["list", "pivot"];
    static states = ["open", "closed"];
    static statFields = ["parts_found", "date"];
    static tileNote = (rows) => _t("%s with a part missing", rows.filter((r) => r.parts_found === "missing").length);
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-thumb-tack", tone: "ink" },
        { key: "open", label: _t("Open"), icon: "fa-folder-open-o", tone: "info", domain: () => [["state", "=", "open"]], test: (r) => r.state === "open" },
        { key: "missing", label: _t("Part missing"), icon: "fa-exclamation-triangle", tone: "danger", domain: () => [["parts_found", "=", "missing"]], test: (r) => r.parts_found === "missing" },
        { key: "closed", label: _t("Verified"), icon: "fa-check-circle-o", tone: "success", domain: () => [["state", "=", "closed"]], test: (r) => r.state === "closed" },
    ];
}

class MetalPage extends QualitySummaryPage {
    static title = _t("Metal Detection");
    static subtitle = _t("Detector calibration with test cards and every batch of finished garments");
    static icon = "fa-magnet";
    static newLabel = _t("New metal check");
    static emptyTitle = _t("No metal detection yet");
    static emptyText = _t("Test the detector with the Fe, non-Fe and stainless cards, then pass the garments.");
    static resModel = "qm.metal.check";
    static prefix = "metal";
    static types = ["list"];
    static states = ["draft", "done"];
    static statFields = ["result", "checked_qty", "detected_qty"];
    static tileNote = (rows) => _t("%s pcs · %s detected", sum(rows, "checked_qty"), sum(rows, "detected_qty"));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-magnet", tone: "ink" },
        { key: "pass", label: _t("Passed"), icon: "fa-check-circle-o", tone: "success", domain: () => [["result", "=", "pass"]], test: (r) => r.result === "pass" },
        { key: "fail", label: _t("Failed"), icon: "fa-times-circle-o", tone: "danger", domain: () => [["result", "=", "fail"]], test: (r) => r.result === "fail" },
    ];
}

const actions = registry.category("actions");
actions.add("quality_modern.inspections", InspectionsPage);
actions.add("quality_modern.fabric", FabricPage);
actions.add("quality_modern.checks", ChecksPage);
actions.add("quality_modern.alerts", AlertsPage);
actions.add("quality_modern.points", PointsPage);
actions.add("quality_modern.tls", TlsPage);
actions.add("quality_modern.endline", EndlinePage);
actions.add("quality_modern.needle", NeedlePage);
actions.add("quality_modern.metal", MetalPage);
