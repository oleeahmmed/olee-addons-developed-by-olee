import { serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

/**
 * Pages of the Garment Production app: the shared full page design of modern_theme (`.mt-pro`).
 */
const day = (dt) => serializeDate(dt);
const sum = (rows, field) => rows.reduce((s, r) => s + (r[field] || 0), 0);

class ProductionPage extends SummaryListPage {
    static cssPrefix = "gp";
    static storagePrefix = "production_modern";
    static pro = true;
}

class RequisitionsPage extends ProductionPage {
    static title = _t("Requisitions");
    static subtitle = _t("Floors ask the store for fabric and trims: approve, then issue (an internal transfer)");
    static icon = "fa-hand-paper-o";
    static newLabel = _t("New requisition");
    static emptyTitle = _t("No requisition yet");
    static emptyText = _t('Pick the style and the section, press "Load from Bookings": what is in-house and not issued comes in.');
    static resModel = "gp.requisition";
    static prefix = "requisition";
    static types = ["list"];
    static states = ["draft", "requested", "approved", "issued"];
    static statFields = ["date"];
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-hand-paper-o", tone: "ink" },
        {
            key: "requested",
            label: _t("To approve"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: () => [["state", "=", "requested"]],
            test: (r) => r.state === "requested",
        },
        {
            key: "approved",
            label: _t("To issue"),
            icon: "fa-truck",
            tone: "info",
            domain: () => [["state", "=", "approved"]],
            test: (r) => r.state === "approved",
        },
        {
            key: "issued",
            label: _t("Issued"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "issued"]],
            test: (r) => r.state === "issued",
        },
    ];
}

class CuttingsPage extends ProductionPage {
    static title = _t("Cutting");
    static subtitle = _t("Marker, size ratio and lay roll by roll: cut quantity, fabric consumption and numbered bundles");
    static icon = "fa-scissors";
    static newLabel = _t("New cutting");
    static emptyTitle = _t("No cutting yet");
    static emptyText = _t("Pick the style and colour: the size ratio comes from the tech pack. Lay the rolls, cut, make bundles.");
    static resModel = "gp.cutting";
    static prefix = "cutting";
    static types = ["list", "kanban"];
    static states = ["draft", "laying", "cut", "bundled", "done"];
    static statFields = ["date", "cut_qty"];
    static tileNote = (rows) => _t("%s pcs", sum(rows, "cut_qty"));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-scissors", tone: "ink" },
        {
            key: "today",
            label: _t("Today"),
            icon: "fa-calendar-o",
            tone: "info",
            domain: (now) => [["date", "=", day(now)]],
            test: (r, now) => r.date === day(now),
        },
        {
            key: "table",
            label: _t("On the table"),
            icon: "fa-th-large",
            tone: "warning",
            domain: () => [["state", "in", ["draft", "laying", "cut"]]],
            test: (r) => ["draft", "laying", "cut"].includes(r.state),
        },
        {
            key: "bundled",
            label: _t("Bundled, not sent"),
            icon: "fa-tags",
            tone: "danger",
            domain: () => [["state", "=", "bundled"]],
            test: (r) => r.state === "bundled",
        },
        {
            key: "done",
            label: _t("Sent to sewing"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "done"]],
            test: (r) => r.state === "done",
        },
    ];
}

registry.category("actions").add("production_modern.requisitions", RequisitionsPage);
registry.category("actions").add("production_modern.cuttings", CuttingsPage);

class LineBoardsPage extends ProductionPage {
    static title = _t("Line Boards");
    static subtitle = _t("Every line, every day: target per hour against the output — scanned and written");
    static icon = "fa-tachometer";
    static newLabel = _t("New board");
    static emptyTitle = _t("No line board yet");
    static emptyText = _t("The first bundle scanned out opens today's board; or make one here to write the hourly output.");
    static resModel = "gp.sewing.board";
    static prefix = "board";
    static types = ["list", "pivot", "graph"];
    static states = ["open", "closed"];
    static statFields = ["date", "output_qty", "target_qty", "variance_qty", "worked_hours", "efficiency"];
    static tileNote = (rows) => _t("%s pcs out", sum(rows, "output_qty"));
    static tiles = [
        { key: "all", label: _t("All boards"), icon: "fa-tachometer", tone: "ink" },
        {
            key: "today",
            label: _t("Today"),
            icon: "fa-calendar-o",
            tone: "info",
            domain: (now) => [["date", "=", day(now)]],
            test: (r, now) => r.date === day(now),
        },
        {
            key: "behind",
            label: _t("Behind target"),
            icon: "fa-arrow-down",
            tone: "danger",
            domain: () => [["variance_qty", "<", 0], ["worked_hours", ">", 0]],
            test: (r) => r.variance_qty < 0 && r.worked_hours > 0,
        },
        {
            key: "ahead",
            label: _t("On / above target"),
            icon: "fa-arrow-up",
            tone: "success",
            domain: () => [["variance_qty", ">=", 0], ["worked_hours", ">", 0]],
            test: (r) => r.variance_qty >= 0 && r.worked_hours > 0,
        },
    ];
}

class LinePlansPage extends ProductionPage {
    static title = _t("Line Plan");
    static subtitle = _t("Which style on which line, how many pieces a day, and when it ends");
    static icon = "fa-calendar";
    static newLabel = _t("Plan a style");
    static emptyTitle = _t("No line plan yet");
    static emptyText = _t("Load a style on a line: the target per hour and the end date come from SMV, manpower and efficiency.");
    static resModel = "gp.line.plan";
    static prefix = "line_plan";
    static types = ["list", "calendar", "pivot"];
    static states = ["draft", "running", "done"];
    static statFields = ["plan_qty", "sewn_qty", "date_end"];
    static tileNote = (rows) => _t("%s of %s pcs sewn", sum(rows, "sewn_qty"), sum(rows, "plan_qty"));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-calendar", tone: "ink" },
        { key: "running", label: _t("Running"), icon: "fa-play-circle", tone: "info", domain: () => [["state", "=", "running"]], test: (r) => r.state === "running" },
        { key: "planned", label: _t("Planned"), icon: "fa-clock-o", tone: "warning", domain: () => [["state", "=", "draft"]], test: (r) => r.state === "draft" },
        {
            key: "late",
            label: _t("Past end date"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: (now) => [["state", "in", ["draft", "running"]], ["date_end", "<", day(now)]],
            test: (r, now) => ["draft", "running"].includes(r.state) && r.date_end && r.date_end < day(now),
        },
        { key: "done", label: _t("Done"), icon: "fa-check-circle-o", tone: "success", domain: () => [["state", "=", "done"]], test: (r) => r.state === "done" },
    ];
}

registry.category("actions").add("production_modern.line_boards", LineBoardsPage);
registry.category("actions").add("production_modern.line_plans", LinePlansPage);

class FinishingPage extends ProductionPage {
    static title = _t("Finishing Output");
    static subtitle = _t("Received from sewing, then trimming, ironing, folding and polybag — with rejects and alters");
    static icon = "fa-magic";
    static newLabel = _t("New entry");
    static emptyTitle = _t("No finishing output yet");
    static emptyText = _t("Sewn bundles scanned at finishing come in by themselves; write each process's output here.");
    static resModel = "gp.finishing.entry";
    static prefix = "finishing";
    static types = ["list", "pivot", "graph"];
    static stateField = "process";
    static states = ["receive", "trim", "iron", "fold", "poly"];
    static statFields = ["date", "qty", "reject_qty"];
    static tileNote = (rows) => _t("%s good · %s rejected", sum(rows, "qty"), sum(rows, "reject_qty"));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-magic", tone: "ink" },
        {
            key: "today",
            label: _t("Today"),
            icon: "fa-calendar-o",
            tone: "info",
            domain: (now) => [["date", "=", day(now)]],
            test: (r, now) => r.date === day(now),
        },
        { key: "iron", label: _t("Ironing"), icon: "fa-fire", tone: "warning", domain: () => [["process", "=", "iron"]], test: (r) => r.process === "iron" },
        { key: "poly", label: _t("Polybag"), icon: "fa-shopping-bag", tone: "success", domain: () => [["process", "=", "poly"]], test: (r) => r.process === "poly" },
        { key: "reject", label: _t("With rejects"), icon: "fa-times-circle", tone: "danger", domain: () => [["reject_qty", ">", 0]], test: (r) => r.reject_qty > 0 },
    ];
}

class PackingListsPage extends ProductionPage {
    static title = _t("Packing Lists");
    static subtitle = _t("Cartons per buyer order and style: assortment, labels, packed, shipped");
    static icon = "fa-list-alt";
    static newLabel = _t("New packing list");
    static emptyTitle = _t("No packing list yet");
    static emptyText = _t('Pick the buyer order and the style, press "Make Cartons": the cartons come from what is left to pack.');
    static resModel = "gp.packing.list";
    static prefix = "packing";
    static types = ["list"];
    static states = ["draft", "packing", "packed", "shipped"];
    static statFields = ["ship_date", "carton_count", "total_qty", "packed_qty"];
    static tileNote = (rows) => _t("%s cartons · %s pcs", sum(rows, "carton_count"), sum(rows, "total_qty"));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-list-alt", tone: "ink" },
        { key: "packing", label: _t("Packing"), icon: "fa-archive", tone: "info", domain: () => [["state", "=", "packing"]], test: (r) => r.state === "packing" },
        { key: "ready", label: _t("Ready to ship"), icon: "fa-truck", tone: "warning", domain: () => [["state", "=", "packed"]], test: (r) => r.state === "packed" },
        {
            key: "late",
            label: _t("Ship date passed"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: (now) => [["state", "in", ["draft", "packing", "packed"]], ["ship_date", "<", day(now)]],
            test: (r, now) => ["draft", "packing", "packed"].includes(r.state) && r.ship_date && r.ship_date < day(now),
        },
        { key: "shipped", label: _t("Shipped"), icon: "fa-check-circle-o", tone: "success", domain: () => [["state", "=", "shipped"]], test: (r) => r.state === "shipped" },
    ];
}

registry.category("actions").add("production_modern.finishing", FinishingPage);
registry.category("actions").add("production_modern.packing_lists", PackingListsPage);
