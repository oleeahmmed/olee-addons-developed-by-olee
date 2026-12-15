import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { ListPage as KitListPage, loadViewIds as kitLoadViewIds, openFullForm } from "@modern_theme/js/app_kit/list_page";
import { SaleOrdersPage, SaleQuotationsPage } from "@modern_theme/js/app_kit/sale_pages";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";
import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";

export { openFullForm };

const VIEW_IDS = { model: "sale.order", method: "sales_modern_view_ids" };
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
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
}

// --------------------------------------------------------------------------- pages

/** Opened from a team card: only that team's records, and new ones belong to it. */
function teamDomain(ctx) {
    return ctx.sales_modern_team_id ? [["team_id", "=", Number(ctx.sales_modern_team_id)]] : [];
}
function teamContext(ctx) {
    return ctx.sales_modern_team_id ? { default_team_id: Number(ctx.sales_modern_team_id) } : {};
}

// Quotations / Sales Orders: the shared pages of modern_theme (also used by Modern CRM)
class QuotationsPage extends SaleQuotationsPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static pro = true;
}

class OrdersPage extends SaleOrdersPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static pro = true;
    static viewKey = "sales_modern.view.order.list";
}

const { DateTime } = luxon;
// date_order is a UTC datetime: tiles compare (and filter on) the user's local days
const day = (dt) => serializeDate(dt);
const startOf = (dt) => serializeDateTime(dt.startOf("day"));
const onDay = (value) => (value ? day(DateTime.fromSQL(value, { zone: "utc" }).toLocal()) : "");

/** Orders with something left to invoice: how much, and how long it has been waiting. */
class ToInvoicePage extends SummaryListPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static title = _t("To Invoice");
    static emptyTitle = _t("Nothing to invoice");
    static emptyText = _t("Orders appear here as soon as something can be invoiced.");
    static subtitle = _t("Orders with something left to invoice — select them, then Actions ▸ Create invoices");
    static icon = "fa-file-text";
    static resModel = "sale.order";
    static prefix = "invoice";
    static types = ["list", "kanban", "pivot", "graph"];
    static allowCreate = false;
    static states = ["sale"];
    static amountField = "amount_to_invoice";
    static statFields = ["date_order"];
    static tiles = [
        { key: "all", label: _t("All to invoice"), icon: "fa-file-text", tone: "ink" },
        {
            key: "week",
            label: _t("Ordered this week"),
            icon: "fa-calendar-check-o",
            tone: "info",
            domain: (now) => [["date_order", ">=", startOf(now.startOf("week"))]],
            test: (r, now) => onDay(r.date_order) >= day(now.startOf("week")),
        },
        {
            key: "month",
            label: _t("Ordered this month"),
            icon: "fa-calendar",
            tone: "muted",
            domain: (now) => [["date_order", ">=", startOf(now.startOf("month"))]],
            test: (r, now) => onDay(r.date_order) >= day(now.startOf("month")),
        },
        {
            key: "old",
            label: _t("Waiting over 30 days"),
            icon: "fa-clock-o",
            tone: "danger",
            domain: (now) => [["date_order", "<", startOf(now.minus({ days: 30 }))]],
            test: (r, now) => onDay(r.date_order) < day(now.minus({ days: 30 })),
        },
    ];
    get scopeDomain() {
        return [["invoice_status", "=", "to invoice"], ...teamDomain(this.ctx)];
    }
    get context() {
        return { ...teamContext(this.ctx), create: false };
    }
}

class ProductsPage extends ListPage {
    static title = _t("Products");
    static emptyTitle = _t("No product to sell yet");
    static emptyText = _t("Add what you sell, with its price and taxes.");
    static subtitle = _t("What you sell, with prices, taxes and variants");
    static icon = "fa-cube";
    static newLabel = _t("New product");
    static resModel = "product.template";
    static prefix = "product";
    static types = ["kanban", "list"];
    get context() {
        return { search_default_filter_to_sell: 1, default_sale_ok: true, sale_multi_pricelist_product_template: 1 };
    }
}

class TeamsPage extends ListPage {
    static title = _t("Sales Teams");
    static subtitle = _t("Leaders, salespeople, quotations and what each team sold this month");
    static icon = "fa-users";
    static newLabel = _t("New team");
    static emptyTitle = _t("No sales team yet");
    static emptyText = _t("Group your salespeople into teams to follow their quotations and orders.");
    static resModel = "crm.team";
    static prefix = "team";
    static types = ["kanban", "list"];
    // Modern CRM's Sales Teams page look (cm-tc-* cards and its cm page styles)
    static cssPrefix = "cm";
}

class SalespeoplePage extends ListPage {
    static title = _t("Salespeople");
    static subtitle = _t("Who sells in which team");
    static icon = "fa-user";
    static newLabel = _t("Add salesperson");
    static emptyTitle = _t("No salesperson yet");
    static emptyText = _t("Add users to a sales team to make them salespeople.");
    static resModel = "crm.team.member";
    static prefix = "member";
    static types = ["kanban", "list"];
}

const actions = registry.category("actions");
actions.add("sales_modern.quotations", QuotationsPage);
actions.add("sales_modern.orders", OrdersPage);
actions.add("sales_modern.to_invoice", ToInvoicePage);
actions.add("sales_modern.products", ProductsPage);
actions.add("sales_modern.teams", TeamsPage);
actions.add("sales_modern.salespeople", SalespeoplePage);
