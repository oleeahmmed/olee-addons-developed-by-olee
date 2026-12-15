import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { SummaryListPage } from "./summary_page";

const { DateTime } = luxon;

/**
 * The one Quotations page and the one Sales Orders page.
 *
 * Sales Modern and Modern CRM both list sale.order: they subclass these pages and
 * only set their class prefix (cssPrefix) and storage key. Records always open in
 * Odoo's own quotation form (modern_theme/models/shared_views.py), so add, view and
 * edit look the same from every app.
 *
 * Over Odoo's own views, a header with the page's purpose and a row of summary tiles
 * (how many, and for how much). A tile is also a filter: tap "Sent" to see only the
 * quotations waiting for the customer; tap it again for all of them.
 */
const ORDER_VIEWS = ["list", "kanban", "calendar", "pivot", "graph", "activity"];
export const SHARED_VIEW_IDS = { model: "res.users", method: "modern_theme_shared_view_ids" };
const STAT_FIELDS = ["validity_date", "invoice_status", "date_order"];

/** Opened from a sales-team card: only that team's records, and new ones belong to it. */
function teamId(ctx) {
    return Number(ctx.sales_modern_team_id || ctx.modern_team_id || 0);
}

class SaleOrderPage extends SummaryListPage {
    static resModel = "sale.order";
    static types = ORDER_VIEWS;
    static viewIds = SHARED_VIEW_IDS;
    static statFields = STAT_FIELDS;

    get scopeDomain() {
        const team = teamId(this.ctx);
        return team ? [["team_id", "=", team]] : [];
    }
    get context() {
        const team = teamId(this.ctx);
        return team ? { default_team_id: team } : {};
    }
}

const day = (dt) => serializeDate(dt);
/** The user's local day of a UTC datetime value ("2026-12-01 03:00:00" → "2026-12-01" in +06). */
const onLocalDay = (value) => (value ? day(DateTime.fromSQL(value, { zone: "utc" }).toLocal()) : "");
const isSoon = (r, now) => r.validity_date && r.validity_date >= day(now) && r.validity_date <= day(now.plus({ days: 7 }));
const isExpired = (r, now) => r.validity_date && r.validity_date < day(now);

export class SaleQuotationsPage extends SaleOrderPage {
    static title = _t("Quotations");
    static subtitle = _t("Offers waiting for the customer — send, follow up, confirm");
    static icon = "fa-file-text-o";
    static newLabel = _t("New quotation");
    static emptyTitle = _t("No open quotation");
    static emptyText = _t("Create one in a few seconds: pick the customer, add products, send it.");
    static prefix = "quotation";
    static states = ["draft", "sent"];
    static tiles = [
        { key: "all", label: _t("All open"), icon: "fa-file-text-o", tone: "ink" },
        { key: "draft", label: _t("To send"), icon: "fa-pencil", tone: "muted", domain: () => [["state", "=", "draft"]], test: (r) => r.state === "draft" },
        { key: "sent", label: _t("Waiting for reply"), icon: "fa-paper-plane-o", tone: "info", domain: () => [["state", "=", "sent"]], test: (r) => r.state === "sent" },
        {
            key: "soon",
            label: _t("Expire in 7 days"),
            icon: "fa-hourglass-half",
            tone: "warning",
            domain: (now) => [["validity_date", ">=", day(now)], ["validity_date", "<=", day(now.plus({ days: 7 }))]],
            test: isSoon,
        },
        { key: "expired", label: _t("Expired"), icon: "fa-calendar-times-o", tone: "danger", domain: (now) => [["validity_date", "<", day(now)]], test: isExpired },
    ];
}

export class SaleOrdersPage extends SaleOrderPage {
    static title = _t("Sales Orders");
    static subtitle = _t("Confirmed orders — deliver, invoice and follow payment");
    static icon = "fa-shopping-cart";
    static newLabel = _t("New order");
    static emptyTitle = _t("No sales order yet");
    static emptyText = _t("Confirmed quotations become sales orders and show up here.");
    static prefix = "order";
    static states = ["sale"];
    static tiles = [
        { key: "all", label: _t("All orders"), icon: "fa-shopping-cart", tone: "ink" },
        {
            key: "month",
            label: _t("This month"),
            icon: "fa-calendar",
            tone: "info",
            // date_order is UTC: the month starts at the user's local midnight
            domain: (now) => [["date_order", ">=", serializeDateTime(now.startOf("month"))]],
            test: (r, now) => onLocalDay(r.date_order) >= day(now.startOf("month")),
        },
        { key: "to_invoice", label: _t("To invoice"), icon: "fa-file-text", tone: "warning", domain: () => [["invoice_status", "=", "to invoice"]], test: (r) => r.invoice_status === "to invoice" },
        { key: "invoiced", label: _t("Fully invoiced"), icon: "fa-check-circle-o", tone: "success", domain: () => [["invoice_status", "=", "invoiced"]], test: (r) => r.invoice_status === "invoiced" },
    ];
}
