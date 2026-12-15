import { Component, onWillStart, useState, xml } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { ListPage as KitListPage, loadViewIds as kitLoadViewIds, openFullForm } from "@modern_theme/js/app_kit/list_page";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";
import { serializeDate, serializeDateTime } from "@web/core/l10n/dates";

export { openFullForm };

const VIEW_IDS = { model: "stock.picking", method: "inventory_modern_view_ids" };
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
    static cssPrefix = "im";
    static storagePrefix = "inventory_modern";
    static viewIds = VIEW_IDS;
}

// --------------------------------------------------------------------------- pages

const PICKING_VIEWS = ["list", "kanban", "calendar", "activity"];

/** Receipts, deliveries and internal transfers: Odoo's own transfer views, one type each. */
class TransferPage extends ListPage {
    static resModel = "stock.picking";
    static types = PICKING_VIEWS;
    static code = "";
    get domain() {
        const wh = this.ctx.inventory_modern_warehouse_id;
        return [["picking_type_code", "=", this.constructor.code], ...(wh ? [["picking_type_id.warehouse_id", "=", Number(wh)]] : [])];
    }
    get context() {
        // same context as Odoo's Inventory ▸ Operations menus: "New" creates the right type
        return { contact_display: "partner_address", restricted_picking_type_code: this.constructor.code };
    }
}

// scheduled_date is a UTC datetime: tiles compare (and filter on) the user's local days
const { DateTime } = luxon;
const day = (dt) => serializeDate(dt);
const startOf = (dt) => serializeDateTime(dt.startOf("day"));
const endOf = (dt) => serializeDateTime(dt.endOf("day"));
const onDay = (value) => (value ? day(DateTime.fromSQL(value, { zone: "utc" }).toLocal()) : "");
const WAITING = ["waiting", "confirmed"];

/**
 * Receipts / Deliveries: the full page design over Odoo's own transfer views. The
 * tiles count the open transfers (ready, waiting, draft, today, late) and are filters.
 */
class TransferSummaryPage extends SummaryListPage {
    static cssPrefix = "im";
    static storagePrefix = "inventory_modern";
    static viewIds = VIEW_IDS;
    static resModel = "stock.picking";
    static types = PICKING_VIEWS;
    static pro = true;
    static code = "";
    static states = ["draft", "waiting", "confirmed", "assigned"];
    static statFields = ["scheduled_date"];
    static tileNote = () => "";
    static tiles = [
        { key: "all", label: _t("All open"), icon: "fa-list-ul", tone: "ink" },
        { key: "ready", label: _t("Ready"), icon: "fa-check-circle-o", tone: "success", domain: () => [["state", "=", "assigned"]], test: (r) => r.state === "assigned" },
        {
            key: "waiting",
            label: _t("Waiting"),
            icon: "fa-hourglass-half",
            tone: "info",
            domain: () => [["state", "in", WAITING]],
            test: (r) => WAITING.includes(r.state),
        },
        { key: "draft", label: _t("Draft"), icon: "fa-pencil", tone: "muted", domain: () => [["state", "=", "draft"]], test: (r) => r.state === "draft" },
        {
            key: "today",
            label: _t("Scheduled today"),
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
            domain: (now) => [["state", "!=", "draft"], ["scheduled_date", "<", startOf(now)]],
            test: (r, now) => r.state !== "draft" && onDay(r.scheduled_date) < day(now),
        },
    ];
    get scopeDomain() {
        const wh = this.ctx.inventory_modern_warehouse_id;
        return [["picking_type_code", "=", this.constructor.code], ...(wh ? [["picking_type_id.warehouse_id", "=", Number(wh)]] : [])];
    }
    get context() {
        // same context as Odoo's Inventory ▸ Operations menus: "New" creates the right type
        return { contact_display: "partner_address", restricted_picking_type_code: this.constructor.code };
    }
}

class ReceiptsPage extends TransferSummaryPage {
    static title = _t("Receipts");
    static subtitle = _t("Goods coming in from vendors — check, receive, validate");
    static icon = "fa-download";
    static newLabel = _t("New receipt");
    static prefix = "receipt";
    static code = "incoming";
    static emptyTitle = _t("No open receipt");
    static emptyText = _t("Receipts from your vendors (or purchase orders) show up here.");
}

class DeliveriesPage extends TransferSummaryPage {
    static title = _t("Deliveries");
    static subtitle = _t("Goods going out to customers — pick, pack, deliver");
    static icon = "fa-truck";
    static newLabel = _t("New delivery");
    static prefix = "delivery";
    static code = "outgoing";
    static emptyTitle = _t("No open delivery");
    static emptyText = _t("Deliveries to your customers (or from sales orders) show up here.");
}

/**
 * Internal transfers: stock moving between your own places (stores, floors, lines).
 * Odoo only allows them with "Storage Locations" (stock.group_stock_multi_locations);
 * without it the page shows how to turn it on instead of an empty, unusable list.
 */
class InternalPage extends TransferPage {
    // inline (no extra asset file): Odoo's own transfer views, or how to turn them on
    static template = xml`
    <t t-if="setupState.locations" t-call="modern_theme.AppListPage"/>
    <div t-else="" class="o_im im-setup">
        <section class="im-setup-card">
            <span class="im-setup-icon"><i class="fa fa-exchange" aria-hidden="true"/></span>
            <h1>Move stock between floors and stores</h1>
            <p class="im-setup-lead">
                Send accessories, fabric or semi-finished garments from one place to another, for example
                Accessories store to Sewing floor, or Cutting floor to Sewing floor. Every move is recorded,
                so Stock on Hand shows what is on which floor.
            </p>
            <ol class="im-setup-steps">
                <li><strong>Turn on Storage Locations</strong><span>One switch in Inventory settings.</span></li>
                <li><strong>Add your places</strong><span>One location per store or floor: Accessories store, Cutting, Sewing, Finishing.</span></li>
                <li><strong>Make a transfer</strong><span>New transfer, choose From and To, add products and quantities, then Validate.</span></li>
            </ol>
            <div class="im-setup-actions">
                <t t-if="setupState.admin">
                    <button type="button" class="btn btn-primary" t-att-disabled="setupState.busy" t-on-click="turnOnLocations">
                        <i t-if="setupState.busy" class="fa fa-spinner fa-spin me-1" aria-hidden="true"/>Turn on Storage Locations
                    </button>
                    <button type="button" class="btn btn-secondary" t-on-click="openSettings">Open Inventory settings</button>
                </t>
                <p t-else="" class="im-setup-note">Ask your administrator to turn on Storage Locations in Inventory settings.</p>
            </div>
        </section>
    </div>`;
    static title = _t("Internal Transfers");
    static subtitle = _t("Moves between your own locations and warehouses");
    static icon = "fa-exchange";
    static newLabel = _t("New transfer");
    static prefix = "internal";
    static code = "internal";
    static emptyTitle = _t("No internal transfer yet");
    static emptyText = _t(
        "Move accessories, fabric or semi-finished goods from one store or floor to another: New transfer, choose From and To, add the products, then Validate."
    );

    setup() {
        super.setup();
        this.setupState = useState({ locations: true, admin: false, busy: false });
        onWillStart(async () => {
            const [locations, admin] = await Promise.all([
                user.hasGroup("stock.group_stock_multi_locations"),
                user.hasGroup("base.group_system"),
            ]);
            Object.assign(this.setupState, { locations, admin });
        });
    }
    /** Same as ticking Inventory ▸ Settings ▸ Storage Locations and saving. */
    async turnOnLocations() {
        this.setupState.busy = true;
        try {
            const [id] = await this.orm.create("res.config.settings", [{ group_stock_multi_locations: true }]);
            await this.orm.call("res.config.settings", "execute", [[id]]);
            browser.location.reload();
        } catch (error) {
            this.setupState.busy = false;
            throw error;
        }
    }
    openSettings() {
        return this.action.doAction("stock.action_stock_config_settings");
    }
}

class ProductsPage extends ListPage {
    static title = _t("Products");
    static subtitle = _t("What you stock — on hand, forecast, routes and reordering");
    static icon = "fa-cube";
    static newLabel = _t("New product");
    static resModel = "product.template";
    static prefix = "product";
    static types = ["kanban", "list"];
    static emptyTitle = _t("No product yet");
    static emptyText = _t("Add the goods you buy, store and sell.");
    get context() {
        // Odoo's Inventory ▸ Products defaults
        return { search_default_goods: 1, default_is_storable: true };
    }
}

class StockPage extends ListPage {
    static title = _t("Stock on Hand");
    static subtitle = _t("What is on the shelves, per product and location");
    static icon = "fa-cubes";
    static resModel = "stock.quant";
    static prefix = "quant";
    static types = ["list", "pivot"];
    static allowCreate = false;
    static emptyTitle = _t("Nothing in stock");
    static emptyText = _t("Validate a receipt or an inventory adjustment to see stock here.");
    get domain() {
        return [["location_id.usage", "=", "internal"]];
    }
    get context() {
        return { create: false, search_default_productgroup: 1, pivot_measures: ["quantity"] };
    }
}

class MovesPage extends ListPage {
    static title = _t("Moves History");
    static subtitle = _t("Every unit that came in, went out or moved — who, when, where");
    static icon = "fa-history";
    static resModel = "stock.move.line";
    static prefix = "moveline";
    static types = ["list", "kanban", "pivot"];
    static allowCreate = false;
    static emptyTitle = _t("No move yet");
    static emptyText = _t("Validated receipts, deliveries and adjustments are listed here.");
    get domain() {
        return [["state", "=", "done"]];
    }
    get context() {
        return { create: false, pivot_measures: ["quantity_product_uom", "__count__"] };
    }
}

const actions = registry.category("actions");
actions.add("inventory_modern.receipts", ReceiptsPage);
actions.add("inventory_modern.deliveries", DeliveriesPage);
actions.add("inventory_modern.internal", InternalPage);
actions.add("inventory_modern.products", ProductsPage);
actions.add("inventory_modern.stock", StockPage);
actions.add("inventory_modern.moves", MovesPage);
