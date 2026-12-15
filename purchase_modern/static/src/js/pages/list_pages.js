import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { ListPage as KitListPage, loadViewIds as kitLoadViewIds, openFullForm } from "@modern_theme/js/app_kit/list_page";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

export { openFullForm };

const VIEW_IDS = { model: "purchase.order", method: "purchase_modern_view_ids" };
/** View ids of this app's pages (fetched once per page load). */
export function loadViewIds(orm) {
    return kitLoadViewIds(orm, VIEW_IDS);
}

/**
 * Pages of this app: Odoo's own views (search, filters, group by, pager, export,
 * view switcher) in the shared modern page of modern_theme (js/app_kit/list_page.js).
 * Subclasses only describe the model, views, domain, context and open / new.
 */
export class ListPage extends KitListPage {
    static cssPrefix = "mp";
    static storagePrefix = "purchase_modern";
    static viewIds = VIEW_IDS;
}

// --------------------------------------------------------------------------- pages

const ORDER_VIEWS = ["list", "kanban", "calendar", "pivot", "graph", "activity"];

const { DateTime } = luxon;

// Datetimes are stored in UTC: tiles compare (and filter on) the user's local days.
const day = (dt) => serializeDate(dt);
const startOf = (dt) => serializeDateTime(dt.startOf("day"));
const endOf = (dt) => serializeDateTime(dt.endOf("day"));
const onDay = (value) => (value ? day(DateTime.fromSQL(value, { zone: "utc" }).toLocal()) : "");

/**
 * RFQs / Purchase Orders: the same page as Sales' Quotations / Sales Orders
 * (modern_theme/js/app_kit/summary_page.js): icon, title and purpose, then summary
 * tiles (count + amount) that are also filters, over Odoo's own views.
 */
class PurchaseSummaryPage extends SummaryListPage {
    static cssPrefix = "mp";
    static storagePrefix = "purchase_modern";
    static viewIds = VIEW_IDS;
    static resModel = "purchase.order";
    static types = ORDER_VIEWS;
    static pro = true;
}

const isDeadlineSoon = (r, now) => {
    const d = onDay(r.date_order);
    return d >= day(now) && d <= day(now.plus({ days: 7 }));
};

class RfqPage extends PurchaseSummaryPage {
    static title = _t("Requests for Quotation");
    static emptyTitle = _t("No request for quotation");
    static emptyText = _t("Create one in a few seconds: pick the vendor, add products, send it.");
    static subtitle = _t("Offers waiting for a vendor reply — send, follow up, confirm");
    static icon = "fa-file-text-o";
    static newLabel = _t("New RFQ");
    static prefix = "rfq";
    static states = ["draft", "sent", "to approve"];
    static statFields = ["date_order"];
    static tiles = [
        { key: "all", label: _t("All open"), icon: "fa-file-text-o", tone: "ink" },
        { key: "draft", label: _t("To send"), icon: "fa-pencil", tone: "muted", domain: () => [["state", "=", "draft"]], test: (r) => r.state === "draft" },
        { key: "sent", label: _t("Waiting for vendor"), icon: "fa-paper-plane-o", tone: "info", domain: () => [["state", "=", "sent"]], test: (r) => r.state === "sent" },
        {
            key: "approve",
            label: _t("To approve"),
            icon: "fa-check-square-o",
            tone: "success",
            domain: () => [["state", "=", "to approve"]],
            test: (r) => r.state === "to approve",
        },
        {
            key: "soon",
            label: _t("Deadline in 7 days"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: (now) => [["date_order", ">=", startOf(now)], ["date_order", "<=", endOf(now.plus({ days: 7 }))]],
            test: isDeadlineSoon,
        },
        {
            key: "late",
            label: _t("Deadline passed"),
            icon: "fa-calendar-times-o",
            tone: "danger",
            domain: (now) => [["date_order", "<", startOf(now)]],
            test: (r, now) => onDay(r.date_order) < day(now),
        },
    ];
    get context() {
        return { quotation_only: true }; // as Odoo's own RFQ menu
    }
}

class OrdersPage extends PurchaseSummaryPage {
    static title = _t("Purchase Orders");
    static emptyTitle = _t("No purchase order yet");
    static emptyText = _t("Confirmed RFQs become purchase orders and show up here.");
    static subtitle = _t("Confirmed orders — receive, bill and follow payment");
    static icon = "fa-shopping-cart";
    static newLabel = _t("New order");
    static prefix = "order";
    static states = ["purchase"];
    static statFields = ["date_approve", "date_planned", "invoice_status", "receipt_status"];
    static tiles = [
        { key: "all", label: _t("All orders"), icon: "fa-shopping-cart", tone: "ink" },
        {
            key: "month",
            label: _t("This month"),
            icon: "fa-calendar",
            tone: "info",
            domain: (now) => [["date_approve", ">=", startOf(now.startOf("month"))]],
            test: (r, now) => onDay(r.date_approve) >= day(now.startOf("month")),
        },
        {
            key: "to_receive",
            label: _t("To receive"),
            icon: "fa-truck",
            tone: "muted",
            field: "receipt_status",
            domain: () => [["receipt_status", "in", ["pending", "partial"]]],
            test: (r) => ["pending", "partial"].includes(r.receipt_status),
        },
        {
            key: "late",
            label: _t("Late receipt"),
            icon: "fa-clock-o",
            tone: "danger",
            field: "receipt_status",
            domain: (now) => [["receipt_status", "in", ["pending", "partial"]], ["date_planned", "<", startOf(now)]],
            test: (r, now) => ["pending", "partial"].includes(r.receipt_status) && r.date_planned && onDay(r.date_planned) < day(now),
        },
        { key: "to_bill", label: _t("To bill"), icon: "fa-file-text", tone: "warning", domain: () => [["invoice_status", "=", "to invoice"]], test: (r) => r.invoice_status === "to invoice" },
        { key: "billed", label: _t("Fully billed"), icon: "fa-check-circle-o", tone: "success", domain: () => [["invoice_status", "=", "invoiced"]], test: (r) => r.invoice_status === "invoiced" },
    ];
}

/** Orders with a vendor bill still expected: how much is left to bill, and what is ready. */
class ToBillPage extends PurchaseSummaryPage {
    static title = _t("To Bill");
    static emptyTitle = _t("Nothing to bill");
    static emptyText = _t("Orders appear here as soon as a vendor bill is expected.");
    static subtitle = _t("Orders with a vendor bill still expected — receive, then bill");
    static icon = "fa-file-text";
    static prefix = "bill";
    static types = ["list", "kanban", "pivot", "graph"];
    static allowCreate = false;
    static states = ["purchase"];
    static statFields = ["date_approve", "receipt_status"];
    static tiles = [
        { key: "all", label: _t("All to bill"), icon: "fa-file-text", tone: "ink" },
        {
            key: "received",
            label: _t("Fully received"),
            icon: "fa-check-circle-o",
            tone: "success",
            field: "receipt_status",
            domain: () => [["receipt_status", "=", "full"]],
            test: (r) => r.receipt_status === "full",
        },
        {
            key: "waiting",
            label: _t("Waiting for goods"),
            icon: "fa-truck",
            tone: "info",
            field: "receipt_status",
            domain: () => [["receipt_status", "in", ["pending", "partial"]]],
            test: (r) => ["pending", "partial"].includes(r.receipt_status),
        },
        {
            key: "month",
            label: _t("Ordered this month"),
            icon: "fa-calendar",
            tone: "muted",
            domain: (now) => [["date_approve", ">=", startOf(now.startOf("month"))]],
            test: (r, now) => onDay(r.date_approve) >= day(now.startOf("month")),
        },
        {
            key: "old",
            label: _t("Older than 30 days"),
            icon: "fa-clock-o",
            tone: "danger",
            domain: (now) => [["date_approve", "<", startOf(now.minus({ days: 30 }))]],
            test: (r, now) => r.date_approve && onDay(r.date_approve) < day(now.minus({ days: 30 })),
        },
    ];
    get scopeDomain() {
        return [["invoice_status", "=", "to invoice"]];
    }
    get context() {
        return { create: false };
    }
}

class ProductsPage extends ListPage {
    static title = _t("Products");
    static emptyTitle = _t("No product to buy yet");
    static emptyText = _t("Add what you purchase, with its cost and vendor.");
    static subtitle = _t("What you buy, with cost, vendor pricing and variants");
    static icon = "fa-cube";
    static newLabel = _t("New product");
    static resModel = "product.template";
    static prefix = "product";
    static types = ["kanban", "list"];
    get context() {
        return { search_default_filter_to_purchase: 1, default_purchase_ok: true };
    }
}

const actions = registry.category("actions");
actions.add("purchase_modern.rfqs", RfqPage);
actions.add("purchase_modern.orders", OrdersPage);
actions.add("purchase_modern.to_bill", ToBillPage);
actions.add("purchase_modern.products", ProductsPage);
