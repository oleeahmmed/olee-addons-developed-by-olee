import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

/**
 * Pages of Modern Quality: the shared full page design of modern_theme (`.mt-pro`: header,
 * stat tiles that are also filters, one card with Odoo's own control panel and views).
 * Step 1 is the Quality Plans page; steps 2-9 are one page per inspection stage, each with
 * its own list columns (qm.inspection get_page_view_ids) and summary line.
 */
const sum = (rows, field) => rows.reduce((s, r) => s + (r[field] || 0), 0);
const fmt = (value, digits = 2) => (Number(value) || 0).toFixed(digits);
const day = (dt) => serializeDate(dt);
const startOfToday = (now) => serializeDateTime(now.startOf("day"));

class QualityPage extends SummaryListPage {
    static cssPrefix = "qm";
    static storagePrefix = "quality_modern";
    static pro = true;
}

// --------------------------------------------------------------------------- 1. plans

class PlansPage extends QualityPage {
    static title = _t("Quality Plans");
    static subtitle = _t("Step 1 · the buyer's requirements per order, and where every order stands from fabric to shipment");
    static icon = "fa-file-text-o";
    static newLabel = _t("New plan");
    static emptyTitle = _t("No quality plan yet");
    static emptyText = _t("Open a plan from a sales order (Plan Quality) or here: it copies the buyer's standard.");
    static resModel = "qm.plan";
    static prefix = "plan";
    static types = ["list", "kanban"];
    static states = ["draft", "approved", "running", "done"];
    static statFields = ["ship_date", "has_failure", "shipment_status", "order_qty"];
    static tileNote = (rows) => _t("%s pcs", sum(rows, "order_qty").toLocaleString());
    static tiles = [
        { key: "all", label: _t("All plans"), icon: "fa-file-text-o", tone: "ink" },
        {
            key: "draft",
            label: _t("To approve"),
            icon: "fa-pencil",
            tone: "muted",
            domain: () => [["state", "=", "draft"]],
            test: (r) => r.state === "draft",
        },
        {
            key: "running",
            label: _t("In production"),
            icon: "fa-industry",
            tone: "info",
            domain: () => [["state", "in", ["approved", "running"]]],
            test: (r) => ["approved", "running"].includes(r.state),
        },
        {
            key: "risk",
            label: _t("Failing stage"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: () => [["state", "in", ["approved", "running"]], ["has_failure", "=", true]],
            test: (r) => ["approved", "running"].includes(r.state) && r.has_failure,
        },
        {
            key: "soon",
            label: _t("Ships ≤ 14 days"),
            icon: "fa-calendar",
            tone: "warning",
            domain: (now) => [["state", "in", ["approved", "running"]], ["ship_date", "<=", day(now.plus({ days: 14 }))]],
            test: (r, now) => ["approved", "running"].includes(r.state) && r.ship_date && r.ship_date <= day(now.plus({ days: 14 })),
        },
        {
            key: "cleared",
            label: _t("Cleared to ship"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "in", ["approved", "running"]], ["shipment_status", "=", "cleared"]],
            test: (r) => ["approved", "running"].includes(r.state) && r.shipment_status === "cleared",
        },
    ];
}

// --------------------------------------------------------------------------- 2-9. stages

const dhuNote = (rows) => {
    const checked = sum(rows, "total_checked");
    return checked ? _t("DHU %s · %s pcs", fmt((sum(rows, "total_defects") * 100) / checked), checked) : _t("No piece checked");
};
const NOTES = {
    incoming: (rows) => _t("%s materials · %s rejected", sum(rows, "item_count"), sum(rows, "item_rejected")),
    fabric: (rows) => _t("%s rolls · %s yd", sum(rows, "roll_count"), fmt(sum(rows, "total_length"), 0)),
    cutting: (rows) => {
        const checked = sum(rows, "total_checked");
        return checked ? _t("Defective %s %% · %s panels", fmt((sum(rows, "total_defective") * 100) / checked, 1), checked) : _t("No panel checked");
    },
    inline: (rows) => _t("%s red · ", sum(rows, "red_count")) + dhuNote(rows),
    endline: dhuNote,
    finishing: dhuNote,
    final: (rows) => _t("%s pcs sampled · %s defects", sum(rows, "total_checked"), sum(rows, "total_defects")),
    packing: (rows) => _t("%s cartons · %s not OK", sum(rows, "cartons_checked"), sum(rows, "cartons_failed")),
};
const STAT_FIELDS = [
    "result", "date", "total_checked", "total_defects", "total_defective", "item_count", "item_rejected",
    "roll_count", "total_length", "red_count", "cartons_checked", "cartons_failed",
];

function stageTiles(stage) {
    const tiles = [
        { key: "all", label: _t("All"), icon: "fa-list", tone: "ink" },
        {
            key: "open",
            label: _t("To do"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: () => [["state", "in", ["draft", "progress"]]],
            test: (r) => ["draft", "progress"].includes(r.state),
        },
        {
            key: "today",
            label: _t("Today"),
            icon: "fa-calendar-check-o",
            tone: "info",
            domain: (now) => [["date", ">=", startOfToday(now)]],
            test: (r, now) => r.date && r.date >= startOfToday(now),
        },
        {
            key: "pass",
            label: _t("Passed"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "done"], ["result", "=", "pass"]],
            test: (r) => r.state === "done" && r.result === "pass",
        },
        {
            key: "fail",
            label: _t("Failed"),
            icon: "fa-times-circle-o",
            tone: "danger",
            domain: () => [["state", "=", "done"], ["result", "=", "fail"]],
            test: (r) => r.state === "done" && r.result === "fail",
        },
    ];
    if (stage === "inline") {
        tiles.splice(3, 0, {
            key: "red",
            label: _t("Red operators"),
            icon: "fa-circle",
            tone: "danger",
            domain: () => [["red_count", ">", 0]],
            test: (r) => r.red_count > 0,
        });
    }
    return tiles;
}

const STAGES = {
    incoming: {
        title: _t("Incoming Fabric & Trims"),
        subtitle: _t("Step 2 · fabric, thread, buttons, zippers, labels and packing material, each on its own AQL sample"),
        icon: "fa-sign-in",
        newLabel: _t("New incoming inspection"),
        emptyTitle: _t("Nothing inspected at the gate yet"),
        emptyText: _t('Open a receipt and press "Inspect Fabric & Trims": its materials come in by themselves.'),
    },
    fabric: {
        title: _t("Fabric Inspection & Testing"),
        subtitle: _t("Step 3 · 4-point system roll by roll; GSM, shrinkage, colour fastness and shade tests"),
        icon: "fa-th",
        newLabel: _t("New fabric inspection"),
        emptyTitle: _t("No fabric inspected yet"),
        emptyText: _t("Inspect the rolls (holes, slubs, shade…) and record the lab tests before the fabric goes to cutting."),
    },
    cutting: {
        title: _t("Cutting Inspection"),
        subtitle: _t("Step 4 · spreading, marker, panel cutting, numbering and bundling"),
        icon: "fa-scissors",
        newLabel: _t("New cutting inspection"),
        emptyTitle: _t("No cutting inspection yet"),
        emptyText: _t("Check each lay: spreading, marker, panel accuracy, numbering and bundles."),
    },
    inline: {
        title: _t("Sewing Inline"),
        subtitle: _t("Step 5 · Traffic Light rounds on the line: green, yellow, red per operator"),
        icon: "fa-random",
        newLabel: _t("New inline round"),
        emptyTitle: _t("No inline round yet"),
        emptyText: _t("Walk the line, check a few pieces of every operator and give each a colour."),
    },
    endline: {
        title: _t("End-line Inspection"),
        subtitle: _t("Step 6 · every garment leaving the line, hour by hour: DHU and first pass yield"),
        icon: "fa-flag-checkered",
        newLabel: _t("New end-line sheet"),
        emptyTitle: _t("No end-line sheet yet"),
        emptyText: _t("One sheet per line and day: pieces checked, defective, reworked and rejected every hour."),
    },
    finishing: {
        title: _t("Finishing Inspection"),
        subtitle: _t("Step 7 · thread trimming, ironing, measurement, stains and appearance"),
        icon: "fa-magic",
        newLabel: _t("New finishing inspection"),
        emptyTitle: _t("No finishing inspection yet"),
        emptyText: _t("Check garments after finishing: trimming, pressing, measurements, stains, labels."),
    },
    final: {
        title: _t("Final Inspection (AQL)"),
        subtitle: _t("Step 8 · the shipment's sample by ISO 2859-1, as the buyer's standard says"),
        icon: "fa-search",
        newLabel: _t("New final inspection"),
        emptyTitle: _t("No final inspection yet"),
        emptyText: _t("Enter the shipment quantity: the sample, Ac and Re come from the plan's AQL."),
    },
    packing: {
        title: _t("Packing & Shipment"),
        subtitle: _t("Step 9 · cartons: quantity, size / colour assortment, barcode, shipping marks"),
        icon: "fa-archive",
        newLabel: _t("New packing check"),
        emptyTitle: _t("No packing check yet"),
        emptyText: _t("Open √ of the cartons and check each one; the delivery waits until it passes."),
    },
};

export class StagePage extends QualityPage {
    static stage = "";
    static resModel = "qm.inspection";
    static viewIds = { model: "qm.inspection", method: "get_page_view_ids" };
    static types = ["list", "kanban", "pivot", "graph"];
    static states = ["draft", "progress", "done"];
    static statFields = STAT_FIELDS;

    get scopeDomain() {
        return [["stage", "=", this.constructor.stage]];
    }
    get context() {
        return { default_stage: this.constructor.stage };
    }
}

for (const [stage, info] of Object.entries(STAGES)) {
    const Page = class extends StagePage {
        static stage = stage;
        static prefix = stage;
        static title = info.title;
        static subtitle = info.subtitle;
        static icon = info.icon;
        static newLabel = info.newLabel;
        static emptyTitle = info.emptyTitle;
        static emptyText = info.emptyText;
        static tileNote = NOTES[stage];
        static tiles = stageTiles(stage);
    };
    registry.category("actions").add(`quality_modern.stage_${stage}`, Page);
}

// --------------------------------------------------------------------------- alerts

class AlertsPage extends QualityPage {
    static title = _t("Quality Alerts");
    static subtitle = _t("Failed inspections and problems: root cause, containment, corrective and preventive action");
    static icon = "fa-bell";
    static newLabel = _t("New alert");
    static emptyTitle = _t("No quality alert");
    static emptyText = _t("A failed inspection opens an alert by itself; you can also raise one here.");
    static resModel = "qm.alert";
    static prefix = "alert";
    static types = ["kanban", "list", "pivot", "graph", "activity"];
    static statFields = ["done", "severity", "date_deadline", "affected_qty"];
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

registry.category("actions").add("quality_modern.plans", PlansPage);
registry.category("actions").add("quality_modern.alerts", AlertsPage);
