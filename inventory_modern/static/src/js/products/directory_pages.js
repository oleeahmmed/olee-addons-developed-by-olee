import { onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { ListPage as KitListPage, loadViewIds as kitLoadViewIds, openFullForm } from "@modern_theme/js/app_kit/list_page";

export { openFullForm };

const VIEW_IDS = { model: "product.template", method: "product_modern_view_ids" };
/** View ids of this app's pages (fetched once per page load). */
export function loadViewIds(orm) {
    return kitLoadViewIds(orm, VIEW_IDS);
}

/** The pages of the directory, in the order of the header tabs. */
const DIRECTORY_TABS = [
    { prefix: "all", label: _t("All"), icon: "fa-cubes", action: "inventory_modern.action_product_directory" },
    { prefix: "sale", label: _t("For Sale"), icon: "fa-tag", action: "inventory_modern.action_product_directory_sale" },
    { prefix: "purchase", label: _t("For Purchase"), icon: "fa-shopping-cart", action: "inventory_modern.action_product_directory_purchase" },
    { prefix: "goods", label: _t("Goods"), icon: "fa-cube", action: "inventory_modern.action_product_directory_goods" },
    { prefix: "services", label: _t("Services"), icon: "fa-life-ring", action: "inventory_modern.action_product_directory_services" },
    { prefix: "pos", label: _t("Point of Sale"), icon: "fa-calculator", action: "inventory_modern.action_product_directory_pos" },
];

/**
 * Pages of Modern Products: a directory header (title, purpose, one tab per page
 * with its count) above Odoo's own product views (search, filters, group by,
 * pager, export, view switcher) in the shared modern page of modern_theme.
 * Viewing and editing use Odoo's shared product form, laid out as a profile.
 */
export class ListPage extends KitListPage {
    static template = "inventory_modern.DirectoryPage";
    static cssPrefix = "pd";
    static storagePrefix = "product_modern";
    static viewIds = VIEW_IDS;
    static resModel = "product.template";
    static types = ["kanban", "list", "activity"];
    static eyebrow = _t("Catalog");
    static subtitle = "";

    setup() {
        super.setup();
        this.directory = useState({ counts: {} });
        onWillStart(() => this.loadCounts());
    }

    async loadCounts() {
        try {
            this.directory.counts = await this.orm.call("product.template", "product_modern_directory_counts", []);
        } catch {
            this.directory.counts = {};
        }
    }

    /** Tabs of the pages available on this database (Point of Sale needs the module). */
    get tabs() {
        const counts = this.directory.counts;
        return DIRECTORY_TABS.filter((tab) => tab.prefix in counts).map((tab) => ({
            ...tab,
            count: counts[tab.prefix],
            active: tab.prefix === this.constructor.prefix,
        }));
    }

    formatCount(n) {
        return new Intl.NumberFormat(undefined, { notation: n >= 10000 ? "compact" : "standard" }).format(n || 0);
    }

    openTab(tab) {
        if (tab.active) {
            return;
        }
        return this.action.doAction(tab.action, { clearBreadcrumbs: true });
    }

    refresh() {
        super.refresh();
        this.loadCounts();
    }
}

class AllProductsPage extends ListPage {
    static title = _t("Product Catalog");
    static subtitle = _t("Everything you sell, buy, stock and manufacture, in one searchable place.");
    static emptyTitle = _t("Create your first product");
    static emptyText = _t("Add what you sell or buy, with its price, category and unit.");
    static icon = "fa-cubes";
    static newLabel = _t("New product");
    static prefix = "all";
}

class SaleProductsPage extends ListPage {
    static title = _t("Products for Sale");
    static subtitle = _t("The products your sales team can quote and invoice.");
    static emptyTitle = _t("No product for sale yet");
    static emptyText = _t("Add a product and mark it for sale to quote it to your customers.");
    static icon = "fa-tag";
    static newLabel = _t("New product");
    static prefix = "sale";
    get domain() {
        return [["sale_ok", "=", true]];
    }
    get context() {
        return { default_sale_ok: true };
    }
}

class PurchaseProductsPage extends ListPage {
    static title = _t("Products for Purchase");
    static subtitle = _t("The products your buyers can order from vendors.");
    static emptyTitle = _t("No product for purchase yet");
    static emptyText = _t("Add a product and mark it for purchase to order it from vendors.");
    static icon = "fa-shopping-cart";
    static newLabel = _t("New product");
    static prefix = "purchase";
    get domain() {
        return [["purchase_ok", "=", true]];
    }
    get context() {
        return { default_purchase_ok: true };
    }
}

class GoodsProductsPage extends ListPage {
    static title = _t("Goods");
    static subtitle = _t("Physical products you stock, count and deliver.");
    static emptyTitle = _t("No goods yet");
    static emptyText = _t("Add the physical products you stock and deliver.");
    static icon = "fa-cube";
    static newLabel = _t("New product");
    static prefix = "goods";
    get domain() {
        return [["type", "=", "consu"]];
    }
    get context() {
        return { default_type: "consu" };
    }
}

class ServiceProductsPage extends ListPage {
    static title = _t("Services");
    static subtitle = _t("Time, advice and work you sell without stock.");
    static emptyTitle = _t("No service yet");
    static emptyText = _t("Add the services you sell; they are invoiced without stock.");
    static icon = "fa-life-ring";
    static newLabel = _t("New service");
    static prefix = "services";
    get domain() {
        return [["type", "=", "service"]];
    }
    get context() {
        return { default_type: "service" };
    }
}

class PosProductsPage extends ListPage {
    static title = _t("Point of Sale Products");
    static subtitle = _t("The products the cashier can sell at the register.");
    static emptyTitle = _t("No product in the Point of Sale yet");
    static emptyText = _t("Mark a product as available in the Point of Sale to sell it at the counter.");
    static icon = "fa-calculator";
    static newLabel = _t("New product");
    static prefix = "pos";
    get domain() {
        return [["available_in_pos", "=", true]];
    }
    get context() {
        return { default_available_in_pos: true };
    }
}

const actions = registry.category("actions");
actions.add("inventory_modern.product_directory", AllProductsPage);
actions.add("inventory_modern.product_directory_sale", SaleProductsPage);
actions.add("inventory_modern.product_directory_purchase", PurchaseProductsPage);
actions.add("inventory_modern.product_directory_goods", GoodsProductsPage);
actions.add("inventory_modern.product_directory_services", ServiceProductsPage);
actions.add("inventory_modern.product_directory_pos", PosProductsPage);
