import { onWillStart, useState } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ListPage } from "./list_page";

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
const STAT_FIELDS = ["state", "amount_total", "currency_id", "validity_date", "invoice_status", "date_order"];

/** Opened from a sales-team card: only that team's records, and new ones belong to it. */
function teamId(ctx) {
    return Number(ctx.sales_modern_team_id || ctx.modern_team_id || 0);
}
function m2oId(value) {
    return Array.isArray(value) ? value[0] : value?.id || value || false;
}

class SaleOrderPage extends ListPage {
    static template = "modern_theme.SaleListPage";
    static resModel = "sale.order";
    static types = ORDER_VIEWS;
    static viewIds = SHARED_VIEW_IDS;
    static states = [];
    /** Summary tiles: { key, label, icon, tone, domain(today), test(row, today) }. */
    static tiles = [];

    setup() {
        super.setup();
        this.summary = useState({ tile: "all", rows: null });
        // before the first render: a state change while Odoo's view is still mounting
        // would restart it
        onWillStart(() => this.loadSummary());
    }
    get baseDomain() {
        const team = teamId(this.ctx);
        return [["state", "in", this.constructor.states], ...(team ? [["team_id", "=", team]] : [])];
    }
    get tileSpec() {
        return this.constructor.tiles.find((t) => t.key === this.summary.tile) || this.constructor.tiles[0];
    }
    get domain() {
        const spec = this.tileSpec;
        return [...this.baseDomain, ...(spec?.domain ? spec.domain(DateTime.now()) : [])];
    }
    get context() {
        const team = teamId(this.ctx);
        return team ? { default_team_id: team } : {};
    }
    async loadSummary() {
        try {
            this.summary.rows = await this.orm.searchRead(this.constructor.resModel, this.baseDomain, STAT_FIELDS, { limit: 5000 });
        } catch {
            this.summary.rows = [];
        }
    }
    /** The tiles with their count and amount (in the currency most orders use). */
    get tiles() {
        const rows = this.summary.rows || [];
        const now = DateTime.now();
        const currencyCount = {};
        for (const r of rows) {
            const id = m2oId(r.currency_id);
            currencyCount[id] = (currencyCount[id] || 0) + 1;
        }
        const currencyId = Number(Object.entries(currencyCount).sort((a, b) => b[1] - a[1])[0]?.[0]) || false;
        return this.constructor.tiles.map((t) => {
            const hit = rows.filter((r) => !t.test || t.test(r, now));
            const sum = hit.filter((r) => m2oId(r.currency_id) === currencyId).reduce((s, r) => s + (r.amount_total || 0), 0);
            return {
                ...t,
                count: this.summary.rows ? hit.length : "–",
                amount: this.summary.rows && currencyId ? formatCurrency(sum, currencyId) : "",
                active: t.key === this.summary.tile,
            };
        });
    }
    setTile(key) {
        this.summary.tile = this.summary.tile === key && key !== "all" ? "all" : key;
        this.state.version++;
    }
    refresh() {
        super.refresh();
        this.loadSummary();
    }
}

const day = (dt) => serializeDate(dt);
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
            domain: (now) => [["date_order", ">=", `${day(now.startOf("month"))} 00:00:00`]],
            test: (r, now) => (r.date_order || "") >= day(now.startOf("month")),
        },
        { key: "to_invoice", label: _t("To invoice"), icon: "fa-file-text", tone: "warning", domain: () => [["invoice_status", "=", "to invoice"]], test: (r) => r.invoice_status === "to invoice" },
        { key: "invoiced", label: _t("Fully invoiced"), icon: "fa-check-circle-o", tone: "success", domain: () => [["invoice_status", "=", "invoiced"]], test: (r) => r.invoice_status === "invoiced" },
    ];
}
