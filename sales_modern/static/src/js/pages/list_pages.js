import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { ListPage as KitListPage, loadViewIds as kitLoadViewIds, openFullForm } from "@modern_theme/js/app_kit/list_page";
import { SaleOrdersPage, SaleQuotationsPage } from "@modern_theme/js/app_kit/sale_pages";
import { SummaryListPage, m2oId } from "@modern_theme/js/app_kit/summary_page";

export { openFullForm };

const VIEW_IDS = { model: "sale.order", method: "sales_modern_view_ids" };
/** View ids of this app's pages (fetched once per page load). */
export function loadViewIds(orm) {
    return kitLoadViewIds(orm, VIEW_IDS);
}

/**
 * Pick one or more records of `resModel`, then open Odoo's standard activity
 * scheduler on those records so activities are always attached properly.
 */
export function scheduleActivityOnModel(dialog, action, { resModel, title, domain = [], onDone } = {}) {
    return new Promise((resolve) => {
        let picked = false;
        dialog.add(
            SelectCreateDialog,
            {
                resModel,
                title,
                multiSelect: true,
                noCreate: true,
                domain,
                onSelected: (resIds) => {
                    if (!resIds?.length) {
                        return;
                    }
                    picked = true;
                    action.doAction(
                        {
                            type: "ir.actions.act_window",
                            name: _t("Schedule Activity"),
                            res_model: "mail.activity.schedule",
                            views: [[false, "form"]],
                            target: "new",
                            context: {
                                active_model: resModel,
                                active_ids: resIds,
                                active_id: resIds[0],
                                dialog_size: "large",
                            },
                        },
                        {
                            onClose: () => {
                                onDone?.();
                                resolve();
                            },
                        }
                    );
                },
            },
            {
                onClose: () => {
                    if (!picked) {
                        resolve();
                    }
                },
            }
        );
    });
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

// --------------------------------------------------------------------------- helpers

/** Opened from a team card: only that team's records, and new ones belong to it. */
function teamDomain(ctx) {
    return ctx.sales_modern_team_id ? [["team_id", "=", Number(ctx.sales_modern_team_id)]] : [];
}
function teamContext(ctx) {
    return ctx.sales_modern_team_id ? { default_team_id: Number(ctx.sales_modern_team_id) } : {};
}

const { DateTime } = luxon;
// Datetime fields (date_order, scheduled_date, commitment_date) are UTC: compare in local days.
const day = (dt) => serializeDate(dt);
const startOf = (dt) => serializeDateTime(dt.startOf("day"));
const endOf = (dt) => serializeDateTime(dt.endOf("day"));
const onDay = (value) => (value ? day(DateTime.fromSQL(value, { zone: "utc" }).toLocal()) : "");

const WAITING_PICKING = ["waiting", "confirmed"];
const ACTIVE_PICKING = ["waiting", "confirmed", "assigned"];
const OPEN_PICKING = ["draft", "waiting", "confirmed", "assigned"];

// --------------------------------------------------------------------------- 1. Overview (activities)

/**
 * Shared summary list over Odoo's mail.activity (filters by stored date_deadline
 * because mail.activity.state is a non-stored computed field).
 */
export class BaseActivitiesPage extends SummaryListPage {
    static template = "sales_modern.ActivitiesPage";
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static resModel = "mail.activity";
    static prefix = "activity";
    static types = ["list", "kanban", "calendar"];
    static newLabel = _t("Schedule activity");
    static amountField = "";
    static stateField = "date_deadline";
    static statFields = ["date_deadline", "user_id"];
    static tileNote = () => "";
    static targetModel = "sale.order";
    static pickerTitle = _t("Select quotation or sales order");
    static pickerDomain = [["state", "!=", "cancel"]];

    get scopeDomain() {
        return [["res_model", "=", this.constructor.targetModel]];
    }
    get baseDomain() {
        return this.scopeDomain;
    }
    get context() {
        return { create: false };
    }
    async open(resId) {
        const [act] = await this.orm.read("mail.activity", [resId], ["res_model", "res_id"]);
        if (act?.res_model && act?.res_id) {
            let viewId = false;
            if (act.res_model === "sale.order") {
                viewId = this.state.viewIds.order_form || false;
            } else if (act.res_model === "res.partner") {
                viewId = this.state.viewIds.credit_form || false;
            }
            return openFullForm(this.action, act.res_model, act.res_id, { viewId });
        }
        return openFullForm(this.action, "mail.activity", resId);
    }
    create() {
        const C = this.constructor;
        return scheduleActivityOnModel(this.dialog, this.action, {
            resModel: C.targetModel,
            title: C.pickerTitle,
            domain: C.pickerDomain,
            onDone: () => this.refresh(),
        });
    }
}

class SalesActivitiesPage extends BaseActivitiesPage {
    static title = _t("Sales Activities");
    static subtitle = _t("Calls, emails, meetings and to-dos on quotations and sales orders");
    static icon = "fa-clock-o";
    static emptyTitle = _t("No open sales activity");
    static emptyText = _t("Schedule a follow-up on a quotation or order to keep it moving.");
    static viewKey = "sales_modern.view.activities";
    static tiles = [
        { key: "all", label: _t("All open"), icon: "fa-clock-o", tone: "ink" },
        {
            key: "mine",
            label: _t("My activities"),
            icon: "fa-user",
            tone: "info",
            domain: () => [["user_id", "=", user.userId]],
            test: (r) => m2oId(r.user_id) === user.userId,
        },
        {
            key: "overdue",
            label: _t("Overdue"),
            icon: "fa-exclamation-circle",
            tone: "danger",
            domain: (now) => [["date_deadline", "!=", false], ["date_deadline", "<", day(now)]],
            test: (r, now) => Boolean(r.date_deadline) && r.date_deadline < day(now),
        },
        {
            key: "today",
            label: _t("Due today"),
            icon: "fa-calendar-check-o",
            tone: "warning",
            domain: (now) => [["date_deadline", "=", day(now)]],
            test: (r, now) => r.date_deadline === day(now),
        },
        {
            key: "upcoming",
            label: _t("Next 7 days"),
            icon: "fa-calendar",
            tone: "success",
            domain: (now) => [
                ["date_deadline", ">", day(now)],
                ["date_deadline", "<=", day(now.plus({ days: 7 }))],
            ],
            test: (r, now) => r.date_deadline > day(now) && r.date_deadline <= day(now.plus({ days: 7 })),
        },
    ];
}

class TeamActivitiesPage extends BaseActivitiesPage {
    static title = _t("Team Sales Activities");
    static subtitle = _t("Open quotation and order activities across your sales team");
    static icon = "fa-tasks";
    static emptyTitle = _t("No open team activity");
    static emptyText = _t("Activities scheduled across quotations and orders appear here.");
    static viewKey = "sales_modern.view.team_activities";
    static tiles = [
        { key: "all", label: _t("All team"), icon: "fa-tasks", tone: "ink" },
        {
            key: "overdue",
            label: _t("Overdue"),
            icon: "fa-exclamation-circle",
            tone: "danger",
            domain: (now) => [["date_deadline", "!=", false], ["date_deadline", "<", day(now)]],
            test: (r, now) => Boolean(r.date_deadline) && r.date_deadline < day(now),
        },
        {
            key: "today",
            label: _t("Due today"),
            icon: "fa-calendar-check-o",
            tone: "warning",
            domain: (now) => [["date_deadline", "=", day(now)]],
            test: (r, now) => r.date_deadline === day(now),
        },
        {
            key: "week",
            label: _t("This week"),
            icon: "fa-calendar",
            tone: "info",
            domain: (now) => [
                ["date_deadline", ">=", day(now.startOf("week"))],
                ["date_deadline", "<=", day(now.endOf("week"))],
            ],
            test: (r, now) => r.date_deadline >= day(now.startOf("week")) && r.date_deadline <= day(now.endOf("week")),
        },
        {
            key: "upcoming",
            label: _t("Upcoming"),
            icon: "fa-calendar-o",
            tone: "success",
            domain: (now) => [["date_deadline", ">", day(now)]],
            test: (r, now) => r.date_deadline > day(now),
        },
    ];
}

// --------------------------------------------------------------------------- 2. Sales Operations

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
            domain: (now) => [["date_order", "!=", false], ["date_order", "<", startOf(now.minus({ days: 30 }))]],
            test: (r, now) => Boolean(r.date_order) && onDay(r.date_order) < day(now.minus({ days: 30 })),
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

// --------------------------------------------------------------------------- 3. Delivery & Fulfillment

/**
 * Customer-facing stock pickings (scoped by customer location usage so outgoing
 * vendor returns never mix into customer deliveries, and vice versa).
 */
class SalesPickingPage extends SummaryListPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static resModel = "stock.picking";
    static prefix = "delivery";
    static types = ["list", "kanban", "calendar", "activity"];
    static amountField = "";
    static statFields = ["scheduled_date", "backorder_id"];
    static tileNote = () => "";
    static code = "outgoing";
    static locationField = "location_dest_id.usage";

    get scopeDomain() {
        const C = this.constructor;
        return [
            ["picking_type_code", "=", C.code],
            [C.locationField, "=", "customer"],
        ];
    }
    get context() {
        const C = this.constructor;
        return {
            contact_display: "partner_address",
            restricted_picking_type_code: C.code,
            ...(C.allowCreate ? {} : { create: false }),
        };
    }
}

class DeliveryOrdersPage extends SalesPickingPage {
    static title = _t("Delivery Orders");
    static subtitle = _t("Customer shipments - prepare, dispatch and track completed deliveries");
    static icon = "fa-truck";
    static newLabel = _t("New delivery");
    static emptyTitle = _t("No delivery order yet");
    static emptyText = _t("Confirmed sales orders with physical goods generate delivery orders here.");
    static states = [...OPEN_PICKING, "done"];
    static statFields = ["scheduled_date", "backorder_id", "sale_id"];
    static tiles = [
        { key: "all", label: _t("All deliveries"), icon: "fa-truck", tone: "ink" },
        {
            key: "ready",
            label: _t("Ready"),
            icon: "fa-check-circle-o",
            tone: "info",
            domain: () => [["state", "=", "assigned"]],
            test: (r) => r.state === "assigned",
        },
        {
            key: "partial",
            label: _t("Partial"),
            icon: "fa-adjust",
            tone: "warning",
            domain: () => [["sale_id.delivery_status", "=", "partial"]],
            test: (r) => Boolean(r._sm_partial),
        },
        {
            key: "waiting",
            label: _t("Waiting stock"),
            icon: "fa-hourglass-half",
            tone: "muted",
            domain: () => [["state", "in", WAITING_PICKING]],
            test: (r) => WAITING_PICKING.includes(r.state),
        },
        {
            key: "late",
            label: _t("Late"),
            icon: "fa-clock-o",
            tone: "danger",
            domain: (now) => [
                ["state", "in", ACTIVE_PICKING],
                ["scheduled_date", "!=", false],
                ["scheduled_date", "<", startOf(now)],
            ],
            test: (r, now) => ACTIVE_PICKING.includes(r.state) && Boolean(r.scheduled_date) && onDay(r.scheduled_date) < day(now),
        },
        {
            key: "done",
            label: _t("Delivered"),
            icon: "fa-check",
            tone: "success",
            domain: () => [["state", "=", "done"]],
            test: (r) => r.state === "done",
        },
    ];

    async loadSummary() {
        await super.loadSummary();
        const rows = this.summary.rows || [];
        const saleIds = rows.map((r) => m2oId(r.sale_id)).filter(Boolean);
        if (!saleIds.length) return;
        try {
            const sales = await this.orm.searchRead("sale.order", [["id", "in", [...new Set(saleIds)]], ["delivery_status", "=", "partial"]], ["id"]);
            const partial = new Set(sales.map((s) => s.id));
            for (const r of rows) r._sm_partial = partial.has(m2oId(r.sale_id));
        } catch {
            // sale_id/delivery_status unavailable: Partial tile falls back to domain-only filtering.
        }
    }
}

class PendingDeliveriesPage extends SalesPickingPage {
    static title = _t("Pending Deliveries");
    static subtitle = _t("Open customer deliveries waiting to be picked, packed or dispatched");
    static icon = "fa-hourglass-half";
    static emptyTitle = _t("No pending delivery");
    static emptyText = _t("Every scheduled customer delivery has been completed.");
    static viewKey = "sales_modern.view.pending_delivery";
    static allowCreate = false;
    static states = OPEN_PICKING;
    static tiles = [
        { key: "all", label: _t("All pending"), icon: "fa-hourglass-half", tone: "ink" },
        {
            key: "ready",
            label: _t("Ready to ship"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["state", "=", "assigned"]],
            test: (r) => r.state === "assigned",
        },
        {
            key: "waiting",
            label: _t("Waiting stock"),
            icon: "fa-pause-circle-o",
            tone: "info",
            domain: () => [["state", "in", WAITING_PICKING]],
            test: (r) => WAITING_PICKING.includes(r.state),
        },
        {
            key: "today",
            label: _t("Due today"),
            icon: "fa-calendar",
            tone: "warning",
            domain: (now) => [["scheduled_date", ">=", startOf(now)], ["scheduled_date", "<=", endOf(now)]],
            test: (r, now) => onDay(r.scheduled_date) === day(now),
        },
        {
            key: "late",
            label: _t("Late"),
            icon: "fa-clock-o",
            tone: "danger",
            domain: (now) => [
                ["state", "in", ACTIVE_PICKING],
                ["scheduled_date", "!=", false],
                ["scheduled_date", "<", startOf(now)],
            ],
            test: (r, now) => ACTIVE_PICKING.includes(r.state) && Boolean(r.scheduled_date) && onDay(r.scheduled_date) < day(now),
        },
        {
            key: "backorder",
            label: _t("Backorders"),
            icon: "fa-repeat",
            tone: "muted",
            field: "backorder_id",
            domain: () => [["backorder_id", "!=", false]],
            test: (r) => Boolean(m2oId(r.backorder_id)),
        },
    ];
}

/** Confirmed orders whose delivery_status is 'partial' (includes no-backorder partials). */
class PartialDeliveriesPage extends SummaryListPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static title = _t("Partial Deliveries");
    static subtitle = _t("Confirmed sales orders partly delivered with remaining quantity still open");
    static icon = "fa-adjust";
    static emptyTitle = _t("No partial delivery");
    static emptyText = _t("Orders appear here when some items are delivered and a balance remains.");
    static resModel = "sale.order";
    static prefix = "order";
    static viewKey = "sales_modern.view.partial_delivery";
    static types = ["list", "kanban", "calendar", "pivot", "graph", "activity"];
    static allowCreate = false;
    static states = ["sale"];
    static amountField = "amount_total";
    static statFields = ["date_order", "commitment_date"];
    static tiles = [
        { key: "all", label: _t("All partial"), icon: "fa-adjust", tone: "ink" },
        {
            key: "late",
            label: _t("Past delivery date"),
            icon: "fa-clock-o",
            tone: "danger",
            field: "commitment_date",
            domain: (now) => [["commitment_date", "!=", false], ["commitment_date", "<", startOf(now)]],
            test: (r, now) => Boolean(r.commitment_date) && onDay(r.commitment_date) < day(now),
        },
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
            label: _t("Open over 14 days"),
            icon: "fa-exclamation-circle",
            tone: "warning",
            domain: (now) => [["date_order", "!=", false], ["date_order", "<", startOf(now.minus({ days: 14 }))]],
            test: (r, now) => Boolean(r.date_order) && onDay(r.date_order) < day(now.minus({ days: 14 })),
        },
    ];
    get scopeDomain() {
        return [["delivery_status", "=", "partial"], ...teamDomain(this.ctx)];
    }
    get context() {
        return { ...teamContext(this.ctx), create: false };
    }
}

class ReturnsPage extends SalesPickingPage {
    static title = _t("Returns");
    static subtitle = _t("Returned goods from customers — open a completed delivery and click Return to create one");
    static icon = "fa-undo";
    static emptyTitle = _t("No sales return");
    static emptyText = _t("Returned products from customers will appear here.");
    static viewKey = "sales_modern.view.return";
    static allowCreate = false;
    static code = "incoming";
    static locationField = "location_id.usage";
    static states = [...OPEN_PICKING, "done"];
    static tiles = [
        { key: "all", label: _t("All returns"), icon: "fa-undo", tone: "ink" },
        {
            key: "ready",
            label: _t("Ready to receive"),
            icon: "fa-check-circle-o",
            tone: "info",
            domain: () => [["state", "=", "assigned"]],
            test: (r) => r.state === "assigned",
        },
        {
            key: "waiting",
            label: _t("Waiting"),
            icon: "fa-hourglass-half",
            tone: "muted",
            domain: () => [["state", "in", WAITING_PICKING]],
            test: (r) => WAITING_PICKING.includes(r.state),
        },
        {
            key: "late",
            label: _t("Late"),
            icon: "fa-clock-o",
            tone: "danger",
            domain: (now) => [
                ["state", "in", ACTIVE_PICKING],
                ["scheduled_date", "!=", false],
                ["scheduled_date", "<", startOf(now)],
            ],
            test: (r, now) => ACTIVE_PICKING.includes(r.state) && Boolean(r.scheduled_date) && onDay(r.scheduled_date) < day(now),
        },
        {
            key: "done",
            label: _t("Received"),
            icon: "fa-check",
            tone: "success",
            domain: () => [["state", "=", "done"]],
            test: (r) => r.state === "done",
        },
    ];
}

// --------------------------------------------------------------------------- 4. Sales Team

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
    static title = _t("Salespersons");
    static subtitle = _t("Team members with live monthly sales, targets, pending commissions and open activities");
    static icon = "fa-user";
    static newLabel = _t("Add salesperson");
    static emptyTitle = _t("No salesperson yet");
    static emptyText = _t("Add users to a sales team to make them salespeople.");
    static resModel = "crm.team.member";
    static prefix = "member";
    static types = ["list", "kanban"];
}

class SalesTargetsPage extends SummaryListPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static title = _t("Sales Targets");
    static subtitle = _t("Period quotas per salesperson or team with live achievement against orders, invoices or collections");
    static icon = "fa-bullseye";
    static emptyTitle = _t("No sales target yet");
    static emptyText = _t("Set monthly, quarterly or yearly targets to track sales pacing.");
    static resModel = "sm.sales.target";
    static prefix = "target";
    static types = ["list", "kanban", "pivot", "graph"];
    static amountField = "target_amount";
    static statFields = ["achieved_amount", "date_from", "date_to", "user_id", "progress_status"];
    static states = ["draft", "active", "closed"];
    static tiles = [
        { key: "all", label: _t("All targets"), icon: "fa-bullseye", tone: "ink" },
        {
            key: "current",
            label: _t("Current period"),
            icon: "fa-calendar",
            tone: "info",
            domain: (now) => [
                ["state", "=", "active"],
                ["date_from", "!=", false],
                ["date_from", "<=", day(now)],
                ["date_to", "!=", false],
                ["date_to", ">=", day(now)],
            ],
            test: (r, now) =>
                r.state === "active" &&
                Boolean(r.date_from) &&
                Boolean(r.date_to) &&
                r.date_from <= day(now) &&
                r.date_to >= day(now),
        },
        {
            key: "achieved",
            label: _t("Achieved"),
            icon: "fa-check-circle",
            tone: "success",
            amountField: "achieved_amount",
            domain: () => [["progress_status", "=", "achieved"]],
            test: (r) => r.progress_status === "achieved",
        },
        {
            key: "behind",
            label: _t("At risk / Behind"),
            icon: "fa-exclamation-circle",
            tone: "danger",
            domain: () => [
                ["state", "=", "active"],
                ["progress_status", "in", ["at_risk", "behind"]],
            ],
            test: (r) => r.state === "active" && (r.progress_status === "at_risk" || r.progress_status === "behind"),
        },
        {
            key: "mine",
            label: _t("My targets"),
            icon: "fa-user",
            tone: "warning",
            domain: () => [["user_id", "=", user.userId]],
            test: (r) => m2oId(r.user_id) === user.userId,
        },
    ];
}

class CommissionsPage extends SummaryListPage {
    static template = "sales_modern.CommissionsPage";
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static title = _t("Commissions");
    static subtitle = _t("Period commission statements generated from flat or tiered plans, with approval and payout tracking");
    static icon = "fa-percent";
    static emptyTitle = _t("No commission statement yet");
    static emptyText = _t("Configure a commission plan and click Generate to calculate statements for a period.");
    static resModel = "sm.commission";
    static prefix = "comm";
    static types = ["list", "pivot", "graph"];
    static amountField = "commission_amount";
    static statFields = ["user_id"];
    static states = ["draft", "approved", "paid", "cancel"];
    static tiles = [
        { key: "all", label: _t("All statements"), icon: "fa-percent", tone: "ink" },
        {
            key: "draft",
            label: _t("Draft"),
            icon: "fa-pencil",
            tone: "warning",
            domain: () => [["state", "=", "draft"]],
            test: (r) => r.state === "draft",
        },
        {
            key: "approved",
            label: _t("Approved"),
            icon: "fa-check",
            tone: "info",
            domain: () => [["state", "=", "approved"]],
            test: (r) => r.state === "approved",
        },
        {
            key: "paid",
            label: _t("Paid"),
            icon: "fa-money",
            tone: "success",
            domain: () => [["state", "=", "paid"]],
            test: (r) => r.state === "paid",
        },
        {
            key: "mine",
            label: _t("My commissions"),
            icon: "fa-user",
            tone: "muted",
            domain: () => [["user_id", "=", user.userId]],
            test: (r) => m2oId(r.user_id) === user.userId,
        },
    ];
    openPlans() {
        return this.action.doAction("sales_modern.action_commission_plans");
    }
    openGenerate() {
        return this.action.doAction("sales_modern.action_sm_commission_generate", {
            onClose: () => this.refresh(),
        });
    }
}

// --------------------------------------------------------------------------- 5. Customer Management

const OPEN_COMPLAINT = ["new", "investigating"];
const CLOSED_COMPLAINT = ["resolved", "closed"];
const HIGH_PRIORITY = ["2", "3"];

class CustomerFollowupsPage extends BaseActivitiesPage {
    static title = _t("Customer Follow-ups");
    static subtitle = _t("Calls, emails, meetings and reminders scheduled directly on customers");
    static icon = "fa-phone";
    static newLabel = _t("Schedule follow-up");
    static emptyTitle = _t("No open customer follow-up");
    static emptyText = _t("Schedule a follow-up on a customer so no dealer or buyer is missed.");
    static viewKey = "sales_modern.view.customer_followups";
    static targetModel = "res.partner";
    static pickerTitle = _t("Select customer");
    static pickerDomain = [["type", "=", "contact"]];
    static tiles = SalesActivitiesPage.tiles;
}

class CustomerVisitsPage extends SummaryListPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static title = _t("Customer Visits");
    static subtitle = _t("Plan and log field visits, online meetings and dealer check-ins");
    static icon = "fa-map-marker";
    static emptyTitle = _t("No customer visit logged");
    static emptyText = _t("Create a visit to record planned meetings, outcomes and linked quotations.");
    static resModel = "sm.customer.visit";
    static prefix = "visit";
    static types = ["list", "kanban", "calendar"];
    static amountField = "";
    static statFields = ["visit_date"];
    static tileNote = () => "";
    static states = ["planned", "done", "cancel"];
    static tiles = [
        { key: "all", label: _t("All visits"), icon: "fa-map-marker", tone: "ink" },
        {
            key: "planned",
            label: _t("Planned"),
            icon: "fa-clock-o",
            tone: "info",
            domain: () => [["state", "=", "planned"]],
            test: (r) => r.state === "planned",
        },
        {
            key: "today",
            label: _t("Today"),
            icon: "fa-calendar-check-o",
            tone: "warning",
            domain: (now) => [
                ["state", "=", "planned"],
                ["visit_date", ">=", startOf(now)],
                ["visit_date", "<=", endOf(now)],
            ],
            test: (r, now) => r.state === "planned" && onDay(r.visit_date) === day(now),
        },
        {
            key: "overdue",
            label: _t("Overdue"),
            icon: "fa-exclamation-circle",
            tone: "danger",
            domain: (now) => [
                ["state", "=", "planned"],
                ["visit_date", "!=", false],
                ["visit_date", "<", startOf(now)],
            ],
            test: (r, now) => r.state === "planned" && Boolean(r.visit_date) && onDay(r.visit_date) < day(now),
        },
        {
            key: "done",
            label: _t("Completed"),
            icon: "fa-check",
            tone: "success",
            domain: () => [["state", "=", "done"]],
            test: (r) => r.state === "done",
        },
    ];
}

class CustomerComplaintsPage extends SummaryListPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static title = _t("Customer Complaints");
    static subtitle = _t("Track product, delivery, billing and service complaints through resolution");
    static icon = "fa-exclamation-triangle";
    static emptyTitle = _t("No customer complaint");
    static emptyText = _t("Record a complaint whenever a customer reports an issue so it is tracked to closure.");
    static resModel = "sm.customer.complaint";
    static prefix = "complaint";
    static types = ["list", "kanban"];
    static amountField = "";
    static statFields = ["priority", "date_deadline"];
    static tileNote = () => "";
    static states = ["new", "investigating", "resolved", "closed", "cancel"];
    static tiles = [
        { key: "all", label: _t("All complaints"), icon: "fa-exclamation-triangle", tone: "ink" },
        {
            key: "new",
            label: _t("New"),
            icon: "fa-circle-o",
            tone: "danger",
            domain: () => [["state", "=", "new"]],
            test: (r) => r.state === "new",
        },
        {
            key: "investigating",
            label: _t("Investigating"),
            icon: "fa-search",
            tone: "warning",
            domain: () => [["state", "=", "investigating"]],
            test: (r) => r.state === "investigating",
        },
        {
            key: "urgent",
            label: _t("High / Urgent"),
            icon: "fa-bolt",
            tone: "danger",
            domain: () => [["state", "in", OPEN_COMPLAINT], ["priority", "in", HIGH_PRIORITY]],
            test: (r) => OPEN_COMPLAINT.includes(r.state) && HIGH_PRIORITY.includes(r.priority),
        },
        {
            key: "overdue",
            label: _t("Overdue"),
            icon: "fa-clock-o",
            tone: "danger",
            domain: (now) => [
                ["state", "in", OPEN_COMPLAINT],
                ["date_deadline", "!=", false],
                ["date_deadline", "<", day(now)],
            ],
            test: (r, now) => OPEN_COMPLAINT.includes(r.state) && Boolean(r.date_deadline) && r.date_deadline < day(now),
        },
        {
            key: "resolved",
            label: _t("Resolved"),
            icon: "fa-check",
            tone: "success",
            domain: () => [["state", "in", CLOSED_COMPLAINT]],
            test: (r) => CLOSED_COMPLAINT.includes(r.state),
        },
    ];
}

class CustomerGroupsPage extends ListPage {
    static title = _t("Customer Groups");
    static subtitle = _t("Segment dealers, wholesale, retail and corporate buyers with default terms and credit limits");
    static icon = "fa-object-group";
    static newLabel = _t("New group");
    static emptyTitle = _t("No customer group yet");
    static emptyText = _t("Create groups such as Dealer, Wholesale or Retail to organize customers and defaults.");
    static resModel = "sm.customer.group";
    static prefix = "cgroup";
    static types = ["kanban", "list"];
}

class CustomerCreditOverviewPage extends SummaryListPage {
    static cssPrefix = "ss";
    static storagePrefix = "sales_modern";
    static viewIds = VIEW_IDS;
    static pro = true;
    static title = _t("Customer Credit Overview");
    static subtitle = _t("Credit limits, receivables, uninvoiced exposure, overdue balances and credit holds");
    static icon = "fa-credit-card";
    static emptyTitle = _t("No customer credit record");
    static emptyText = _t("Customers with invoices, a customer group or a credit hold appear here.");
    static resModel = "res.partner";
    static prefix = "credit";
    static viewKey = "sales_modern.view.customer_credit";
    static types = ["list"];
    static allowCreate = false;
    static amountField = "sm_credit_used";
    static stateField = "sm_credit_status";
    static statFields = ["sm_overdue_amount", "sm_credit_status", "sm_currency_id"];
    static tiles = [
        { key: "all", label: _t("All customers"), icon: "fa-credit-card", tone: "ink" },
        {
            key: "hold",
            label: _t("On hold"),
            icon: "fa-ban",
            tone: "danger",
            domain: () => [["sm_credit_hold", "=", true]],
            test: (r) => r.sm_credit_status === "hold",
        },
        {
            key: "over_limit",
            label: _t("Over limit"),
            icon: "fa-exclamation-circle",
            tone: "danger",
            domain: () => [["sm_credit_status", "=", "over_limit"]],
            test: (r) => r.sm_credit_status === "over_limit",
        },
        {
            key: "near_limit",
            label: _t("Near limit (80%+)"),
            icon: "fa-exclamation-triangle",
            tone: "warning",
            domain: () => [["sm_credit_status", "=", "near_limit"]],
            test: (r) => r.sm_credit_status === "near_limit",
        },
        {
            key: "overdue",
            label: _t("Has overdue"),
            icon: "fa-clock-o",
            tone: "danger",
            amountField: "sm_overdue_amount",
            domain: () => [["sm_overdue_amount", ">", 0]],
            test: (r) => (r.sm_overdue_amount || 0) > 0,
        },
        {
            key: "safe",
            label: _t("Within limit"),
            icon: "fa-check-circle-o",
            tone: "success",
            domain: () => [["sm_credit_status", "=", "safe"]],
            test: (r) => r.sm_credit_status === "safe",
        },
    ];
    get scopeDomain() {
        return [
            ["parent_id", "=", false],
            "|",
            "|",
            ["customer_rank", ">", 0],
            ["sm_customer_group_id", "!=", false],
            ["sm_credit_hold", "=", true],
        ];
    }
    get baseDomain() {
        return this.scopeDomain;
    }
    get context() {
        return { create: false };
    }
    async loadSummary() {
        await super.loadSummary();
        // sm_credit_* figures are always computed in the active company's currency.
        for (const row of this.summary.rows || []) {
            if (row.sm_currency_id) {
                row.currency_id = row.sm_currency_id;
            }
        }
    }
}

// --------------------------------------------------------------------------- 7. Configuration

class OrderTypesPage extends ListPage {
    static title = _t("Sales Order Types");
    static subtitle = _t("Classify orders (e.g. Wholesale, Retail, Export, Sample) with default warehouse, terms and numbering");
    static icon = "fa-sitemap";
    static newLabel = _t("New order type");
    static emptyTitle = _t("No sales order type yet");
    static emptyText = _t("Add order types to pre-fill order defaults and target approval rules.");
    static resModel = "sm.order.type";
    static prefix = "otype";
    static types = ["list"];
}

/** Links Sales Configuration ▸ Sales Stages directly to CRM's pipeline stages (crm.stage). */
class SalesStagesPage extends ListPage {
    static title = _t("Sales Stages");
    static subtitle = _t("CRM pipeline stages deals move through before becoming sales orders");
    static icon = "fa-list-ol";
    static newLabel = _t("New stage");
    static emptyTitle = _t("No sales stage yet");
    static emptyText = _t("Create stages to organize your sales pipeline.");
    static resModel = "crm.stage";
    static prefix = "stage";
    static types = ["list"];
}

class ApprovalRulesPage extends ListPage {
    static title = _t("Approval Rules");
    static subtitle = _t("Require approval before confirming orders based on amount, discount, credit limit or scope");
    static icon = "fa-check-square-o";
    static newLabel = _t("New approval rule");
    static emptyTitle = _t("No approval rule yet");
    static emptyText = _t("Without active rules, quotations confirm immediately as usual.");
    static resModel = "sm.approval.rule";
    static prefix = "arule";
    static types = ["list"];
}

class CommissionPlansPage extends ListPage {
    static title = _t("Commission Plans");
    static subtitle = _t("Flat or tiered commission structures calculated on confirmed, invoiced or collected sales");
    static icon = "fa-sliders";
    static newLabel = _t("New plan");
    static emptyTitle = _t("No commission plan yet");
    static emptyText = _t("Create a commission plan before generating commission statements.");
    static resModel = "sm.commission.plan";
    static prefix = "cplan";
    static types = ["list"];
}

const actions = registry.category("actions");
actions.add("sales_modern.activities", SalesActivitiesPage);
actions.add("sales_modern.team_activities", TeamActivitiesPage);
actions.add("sales_modern.quotations", QuotationsPage);
actions.add("sales_modern.orders", OrdersPage);
actions.add("sales_modern.to_invoice", ToInvoicePage);
actions.add("sales_modern.products", ProductsPage);
actions.add("sales_modern.deliveries", DeliveryOrdersPage);
actions.add("sales_modern.pending_deliveries", PendingDeliveriesPage);
actions.add("sales_modern.partial_deliveries", PartialDeliveriesPage);
actions.add("sales_modern.returns", ReturnsPage);
actions.add("sales_modern.teams", TeamsPage);
actions.add("sales_modern.salespeople", SalespeoplePage);
actions.add("sales_modern.sales_targets", SalesTargetsPage);
actions.add("sales_modern.commissions", CommissionsPage);
actions.add("sales_modern.customer_followups", CustomerFollowupsPage);
actions.add("sales_modern.customer_visits", CustomerVisitsPage);
actions.add("sales_modern.customer_complaints", CustomerComplaintsPage);
actions.add("sales_modern.customer_groups", CustomerGroupsPage);
actions.add("sales_modern.customer_credit", CustomerCreditOverviewPage);
actions.add("sales_modern.order_types", OrderTypesPage);
actions.add("sales_modern.sales_stages", SalesStagesPage);
actions.add("sales_modern.approval_rules", ApprovalRulesPage);
actions.add("sales_modern.commission_plans", CommissionPlansPage);
