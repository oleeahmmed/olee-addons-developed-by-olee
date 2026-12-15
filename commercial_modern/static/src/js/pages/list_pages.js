import { serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

/**
 * Pages of the Commercial app: the shared full page design of modern_theme (`.mt-pro`: header,
 * stat tiles that are also filters, one card with Odoo's own control panel and views).
 */
const day = (dt) => serializeDate(dt);
const soon = (now, days) => serializeDate(now.plus({ days }));

class CommercialPage extends SummaryListPage {
    static cssPrefix = "cm";
    static storagePrefix = "commercial_modern";
    static pro = true;
}

class ExportLcsPage extends CommercialPage {
    static title = _t("Export LCs & Contracts");
    static subtitle = _t("Master LCs and sales contracts: value, back-to-back limit, shipped and balance");
    static icon = "fa-university";
    static newLabel = _t("New export LC");
    static emptyTitle = _t("No export LC yet");
    static emptyText = _t("Enter the buyer's master LC or sales contract, then link the buyer orders to it.");
    static resModel = "cm.export.lc";
    static prefix = "export_lc";
    static types = ["list", "kanban"];
    static states = ["draft", "open", "closed"];
    static amountField = "lc_value";
    static statFields = ["expiry_date", "btb_available", "balance_value"];
    static tiles = [
        { key: "all", label: _t("All LCs"), icon: "fa-university", tone: "ink" },
        {
            key: "open",
            label: _t("Running"),
            icon: "fa-play-circle-o",
            tone: "success",
            domain: () => [["state", "=", "open"]],
            test: (r) => r.state === "open",
        },
        {
            key: "expiring",
            label: _t("Expiring in 30 days"),
            icon: "fa-clock-o",
            tone: "warning",
            domain: (now) => [["state", "=", "open"], ["expiry_date", "<=", soon(now, 30)]],
            test: (r, now) => r.state === "open" && r.expiry_date && r.expiry_date <= soon(now, 30),
        },
        {
            key: "btb_over",
            label: _t("BTB limit passed"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            amountField: "btb_available",
            domain: () => [["state", "=", "open"], ["btb_available", "<", 0]],
            test: (r) => r.state === "open" && r.btb_available < 0,
        },
        {
            key: "to_ship",
            label: _t("Balance to ship"),
            icon: "fa-ship",
            tone: "info",
            amountField: "balance_value",
            domain: () => [["state", "=", "open"], ["balance_value", ">", 0]],
            test: (r) => r.state === "open" && r.balance_value > 0,
        },
        {
            key: "draft",
            label: _t("Draft"),
            icon: "fa-pencil",
            tone: "info",
            domain: () => [["state", "=", "draft"]],
            test: (r) => r.state === "draft",
        },
    ];
}

class ShipmentsPage extends CommercialPage {
    static title = _t("Export Invoices");
    static subtitle = _t("Every shipment: commercial invoice, packing, EXP, B/L, bank submission and realization");
    static icon = "fa-ship";
    static newLabel = _t("New export invoice");
    static emptyTitle = _t("No export invoice yet");
    static emptyText = _t('Pick the buyer and the LC, press "Load from Orders": the goods come from the buyer orders.');
    static resModel = "cm.export.invoice";
    static prefix = "export_invoice";
    static types = ["list", "kanban"];
    static states = ["draft", "shipped", "submitted", "accepted", "realized"];
    static statFields = ["maturity_date", "realized_amount", "discrepancy"];
    static tiles = [
        { key: "all", label: _t("All invoices"), icon: "fa-file-text-o", tone: "ink" },
        {
            key: "draft",
            label: _t("To ship"),
            icon: "fa-cube",
            tone: "info",
            domain: () => [["state", "=", "draft"]],
            test: (r) => r.state === "draft",
        },
        {
            key: "shipped",
            label: _t("Docs to submit"),
            icon: "fa-paper-plane-o",
            tone: "warning",
            domain: () => [["state", "=", "shipped"]],
            test: (r) => r.state === "shipped",
        },
        {
            key: "bank",
            label: _t("At bank"),
            icon: "fa-bank",
            tone: "info",
            domain: () => [["state", "in", ["submitted", "accepted"]]],
            test: (r) => ["submitted", "accepted"].includes(r.state),
        },
        {
            key: "overdue",
            label: _t("Matured, not realized"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: (now) => [["state", "=", "accepted"], ["maturity_date", "<", day(now)]],
            test: (r, now) => r.state === "accepted" && r.maturity_date && r.maturity_date < day(now),
        },
        {
            key: "realized",
            label: _t("Realized"),
            icon: "fa-check-circle-o",
            tone: "success",
            amountField: "realized_amount",
            domain: () => [["state", "=", "realized"]],
            test: (r) => r.state === "realized",
        },
    ];
}

class IncentivesPage extends CommercialPage {
    static title = _t("Cash Incentive");
    static subtitle = _t("Claims on realized export proceeds: eligible net FOB × rate, audit and receipt");
    static icon = "fa-gift";
    static newLabel = _t("New claim");
    static emptyTitle = _t("No claim yet");
    static emptyText = _t('Create a claim and press "Add Realized Invoices".');
    static resModel = "cm.incentive.claim";
    static prefix = "incentive";
    static types = ["list"];
    static states = ["draft", "submitted", "audit", "received", "rejected"];
    static amountField = "claim_amount";
    static tiles = [
        { key: "all", label: _t("All claims"), icon: "fa-gift", tone: "ink" },
        {
            key: "draft",
            label: _t("Draft"),
            icon: "fa-pencil",
            tone: "info",
            domain: () => [["state", "=", "draft"]],
            test: (r) => r.state === "draft",
        },
        {
            key: "pending",
            label: _t("Pending"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: () => [["state", "in", ["submitted", "audit"]]],
            test: (r) => ["submitted", "audit"].includes(r.state),
        },
        {
            key: "received",
            label: _t("Received"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "received"]],
            test: (r) => r.state === "received",
        },
    ];
}

class PisPage extends CommercialPage {
    static title = _t("Proforma Invoices");
    static subtitle = _t("Supplier PIs for fabric, yarn and trims: checked against the purchase orders, then a back-to-back LC");
    static icon = "fa-file-o";
    static newLabel = _t("New PI");
    static emptyTitle = _t("No PI yet");
    static emptyText = _t('Open a confirmed purchase order and press "Register PI", or create one here.');
    static resModel = "cm.pi";
    static prefix = "pi";
    static types = ["list"];
    static states = ["draft", "confirmed", "lc_opened"];
    static amountField = "amount";
    static tiles = [
        { key: "all", label: _t("All PIs"), icon: "fa-file-o", tone: "ink" },
        {
            key: "draft",
            label: _t("To check"),
            icon: "fa-search",
            tone: "warning",
            domain: () => [["state", "=", "draft"]],
            test: (r) => r.state === "draft",
        },
        {
            key: "confirmed",
            label: _t("Waiting for LC"),
            icon: "fa-hourglass-half",
            tone: "info",
            domain: () => [["state", "=", "confirmed"]],
            test: (r) => r.state === "confirmed",
        },
        {
            key: "lc_opened",
            label: _t("LC opened"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "lc_opened"]],
            test: (r) => r.state === "lc_opened",
        },
    ];
}

class BtbLcsPage extends CommercialPage {
    static title = _t("Back-to-Back LCs");
    static subtitle = _t("Import LCs against export LCs: opening, acceptance and payment at maturity");
    static icon = "fa-retweet";
    static newLabel = _t("New BTB LC");
    static emptyTitle = _t("No back-to-back LC yet");
    static emptyText = _t('Select the checked PIs of one supplier and press "Open BTB LC".');
    static resModel = "cm.btb.lc";
    static prefix = "btb";
    static types = ["list", "kanban"];
    static states = ["draft", "open", "accepted", "paid"];
    static amountField = "amount";
    static statFields = ["maturity_date"];
    static tiles = [
        { key: "all", label: _t("All BTB LCs"), icon: "fa-retweet", tone: "ink" },
        {
            key: "open",
            label: _t("Opened"),
            icon: "fa-folder-open-o",
            tone: "info",
            domain: () => [["state", "=", "open"]],
            test: (r) => r.state === "open",
        },
        {
            key: "accepted",
            label: _t("Accepted, to pay"),
            icon: "fa-calendar",
            tone: "warning",
            domain: () => [["state", "=", "accepted"]],
            test: (r) => r.state === "accepted",
        },
        {
            key: "due",
            label: _t("Due in 15 days"),
            icon: "fa-exclamation-triangle",
            tone: "danger",
            domain: (now) => [["state", "=", "accepted"], ["maturity_date", "<=", soon(now, 15)]],
            test: (r, now) => r.state === "accepted" && r.maturity_date && r.maturity_date <= soon(now, 15),
        },
        {
            key: "paid",
            label: _t("Paid"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "paid"]],
            test: (r) => r.state === "paid",
        },
    ];
}

class UdsPage extends CommercialPage {
    static title = _t("UD / UP");
    static subtitle = _t("Utilization declarations and permissions from BGMEA / BKMEA, with amendments");
    static icon = "fa-certificate";
    static newLabel = _t("New UD");
    static emptyTitle = _t("No UD yet");
    static emptyText = _t("Pick the export LC and its back-to-back LCs, then apply to the association.");
    static resModel = "cm.ud";
    static prefix = "ud";
    static types = ["list"];
    static states = ["draft", "applied", "approved", "rejected"];
    static amountField = "import_value";
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-certificate", tone: "ink" },
        {
            key: "draft",
            label: _t("To apply"),
            icon: "fa-pencil",
            tone: "info",
            domain: () => [["state", "=", "draft"]],
            test: (r) => r.state === "draft",
        },
        {
            key: "applied",
            label: _t("Waiting approval"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: () => [["state", "=", "applied"]],
            test: (r) => r.state === "applied",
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
            key: "rejected",
            label: _t("Rejected"),
            icon: "fa-times-circle-o",
            tone: "danger",
            domain: () => [["state", "=", "rejected"]],
            test: (r) => r.state === "rejected",
        },
    ];
}

registry.category("actions").add("commercial_modern.export_lcs", ExportLcsPage);
registry.category("actions").add("commercial_modern.shipments", ShipmentsPage);
registry.category("actions").add("commercial_modern.incentives", IncentivesPage);
registry.category("actions").add("commercial_modern.pis", PisPage);
registry.category("actions").add("commercial_modern.btb_lcs", BtbLcsPage);
registry.category("actions").add("commercial_modern.uds", UdsPage);
