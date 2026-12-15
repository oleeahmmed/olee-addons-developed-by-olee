import { serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

/**
 * Pages of the Tech Pack app: the shared full page design of modern_theme (`.mt-pro`: header,
 * stat tiles that are also filters, one card with Odoo's own control panel and views).
 */
const day = (dt) => serializeDate(dt);
const sum = (rows, field) => rows.reduce((s, r) => s + (r[field] || 0), 0);

class TechPackPage extends SummaryListPage {
    static cssPrefix = "tp";
    static storagePrefix = "techpack_modern";
    static pro = true;
}

class TechPacksPage extends TechPackPage {
    static title = _t("Tech Packs");
    static subtitle = _t("Every style for every buyer: sketch, spec sheet, fabric & trims, construction, colours, packing and FOB");
    static icon = "fa-file-text-o";
    static newLabel = _t("New tech pack");
    static emptyTitle = _t("No tech pack yet");
    static emptyText = _t("Pick the buyer and the garment type: the points of measure, operations with SMV and materials come in by themselves.");
    static resModel = "tp.techpack";
    static prefix = "techpack";
    static types = ["list", "kanban"];
    static states = ["draft", "review", "sent", "approved", "production"];
    static amountField = "order_value";
    static statFields = ["completeness", "pending_approvals", "ex_factory_date", "order_qty"];
    static tiles = [
        { key: "all", label: _t("All styles"), icon: "fa-file-text-o", tone: "ink" },
        {
            key: "development",
            label: _t("Development"),
            icon: "fa-pencil",
            tone: "info",
            domain: () => [["state", "in", ["draft", "review"]]],
            test: (r) => ["draft", "review"].includes(r.state),
        },
        {
            key: "sent",
            label: _t("With buyer"),
            icon: "fa-paper-plane-o",
            tone: "warning",
            domain: () => [["state", "=", "sent"]],
            test: (r) => r.state === "sent",
        },
        {
            key: "approved",
            label: _t("Approved"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "approved"]],
            test: (r) => r.state === "approved",
        },
        {
            key: "production",
            label: _t("In production"),
            icon: "fa-industry",
            tone: "success",
            domain: () => [["state", "=", "production"]],
            test: (r) => r.state === "production",
        },
        {
            key: "pending",
            label: _t("Approvals pending"),
            icon: "fa-hourglass-half",
            tone: "danger",
            domain: () => [["pending_approvals", ">", 0]],
            test: (r) => r.pending_approvals > 0,
        },
    ];
}

class SamplesPage extends TechPackPage {
    static title = _t("Samples");
    static subtitle = _t("Proto, fit, size set, SMS, PP and TOP samples: due dates, courier and the buyer's comments");
    static icon = "fa-cubes";
    static newLabel = _t("New sample");
    static emptyTitle = _t("No sample yet");
    static emptyText = _t('Open a tech pack and press "New Sample": the next sample type comes by itself.');
    static resModel = "tp.sample";
    static prefix = "sample";
    static types = ["list", "kanban"];
    static states = ["plan", "making", "sent", "approved", "approved_comments", "rejected"];
    static statFields = ["due_date", "qty"];
    static tileNote = (rows) => _t("%s pcs", sum(rows, "qty"));
    static tiles = [
        { key: "all", label: _t("All samples"), icon: "fa-cubes", tone: "ink" },
        {
            key: "open",
            label: _t("To make"),
            icon: "fa-scissors",
            tone: "info",
            domain: () => [["state", "in", ["plan", "making"]]],
            test: (r) => ["plan", "making"].includes(r.state),
        },
        {
            key: "overdue",
            label: _t("Overdue"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: (now) => [["state", "in", ["plan", "making"]], ["due_date", "<", day(now)]],
            test: (r, now) => ["plan", "making"].includes(r.state) && r.due_date && r.due_date < day(now),
        },
        {
            key: "sent",
            label: _t("Awaiting comments"),
            icon: "fa-paper-plane-o",
            tone: "warning",
            domain: () => [["state", "=", "sent"]],
            test: (r) => r.state === "sent",
        },
        {
            key: "approved",
            label: _t("Approved"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "in", ["approved", "approved_comments"]]],
            test: (r) => ["approved", "approved_comments"].includes(r.state),
        },
        {
            key: "rejected",
            label: _t("Rejected"),
            icon: "fa-times-circle-o",
            tone: "danger",
            domain: () => [["state", "=", "rejected"]],
            test: (r) => r.state === "rejected",
        },
    ];
}

class BookingsPage extends TechPackPage {
    static title = _t("Material Bookings");
    static subtitle = _t("Fabric, trims, yarn and subcontract bookings of every style, then their purchase orders");
    static icon = "fa-cubes";
    static newLabel = _t("New booking");
    static emptyTitle = _t("No booking yet");
    static emptyText = _t('Open an approved tech pack and press "Book Materials": the BOM × colour breakdown is booked per supplier.');
    static resModel = "tp.booking";
    static prefix = "booking";
    static types = ["list", "kanban"];
    static states = ["draft", "confirmed", "ordered"];
    static statFields = ["inhouse_date", "booking_kind"];
    static tiles = [
        { key: "all", label: _t("All bookings"), icon: "fa-cubes", tone: "ink" },
        {
            key: "to_order",
            label: _t("No purchase order"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: () => [["state", "in", ["draft", "confirmed"]]],
            test: (r) => ["draft", "confirmed"].includes(r.state),
        },
        {
            key: "late",
            label: _t("In-house date passed"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: (now) => [["state", "in", ["draft", "confirmed"]], ["inhouse_date", "<", day(now)]],
            test: (r, now) => ["draft", "confirmed"].includes(r.state) && r.inhouse_date && r.inhouse_date < day(now),
        },
        {
            key: "short",
            label: _t("Short bookings"),
            icon: "fa-plus-circle",
            tone: "info",
            domain: () => [["booking_kind", "=", "short"]],
            test: (r) => r.booking_kind === "short",
        },
        {
            key: "ordered",
            label: _t("Ordered"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "ordered"]],
            test: (r) => r.state === "ordered",
        },
    ];
}

registry.category("actions").add("techpack_modern.techpacks", TechPacksPage);
registry.category("actions").add("techpack_modern.bookings", BookingsPage);
registry.category("actions").add("techpack_modern.samples", SamplesPage);
