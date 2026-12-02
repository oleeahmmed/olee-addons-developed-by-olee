import { onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { ListPage as KitListPage, loadViewIds as kitLoadViewIds, openFullForm } from "@modern_theme/js/app_kit/list_page";

export { openFullForm };

const VIEW_IDS = { model: "res.partner", method: "customer_modern_view_ids" };
/** View ids of this app's pages (fetched once per page load). */
export function loadViewIds(orm) {
    return kitLoadViewIds(orm, VIEW_IDS);
}

/** The pages of the directory, in the order of the header tabs. */
const DIRECTORY_TABS = [
    { prefix: "contact", label: _t("All"), icon: "fa-address-book-o", action: "customer_modern.action_contacts" },
    { prefix: "company", label: _t("Companies"), icon: "fa-building-o", action: "customer_modern.action_companies" },
    { prefix: "person", label: _t("People"), icon: "fa-user-o", action: "customer_modern.action_people" },
    { prefix: "customer", label: _t("Customers"), icon: "fa-handshake-o", action: "customer_modern.action_customers" },
    { prefix: "vendor", label: _t("Vendors"), icon: "fa-truck", action: "customer_modern.action_vendors" },
];

/**
 * Pages of Modern Contacts: a directory header (title, purpose, one tab per page
 * with its count) above Odoo's own contact views (search, filters, group by,
 * pager, export, view switcher) in the shared modern page of modern_theme.
 * Adding, viewing and editing use Odoo's own contact form, laid out as a profile.
 */
export class ListPage extends KitListPage {
    static template = "customer_modern.DirectoryPage";
    static cssPrefix = "cu";
    static storagePrefix = "customer_modern";
    static viewIds = VIEW_IDS;
    static resModel = "res.partner";
    static types = ["kanban", "list", "activity"];
    static eyebrow = _t("People & Companies");
    static subtitle = "";

    setup() {
        super.setup();
        this.directory = useState({ counts: {} });
        onWillStart(() => this.loadCounts());
    }

    async loadCounts() {
        try {
            this.directory.counts = await this.orm.call("res.partner", "customer_modern_directory_counts", []);
        } catch {
            this.directory.counts = {};
        }
    }

    /** Tabs of the pages the user can open (Customers / Vendors need Invoicing). */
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

class ContactsPage extends ListPage {
    static title = _t("Contact Directory");
    static subtitle = _t("Every customer, vendor and colleague you work with, in one searchable place.");
    static emptyTitle = _t("Create a contact in your address book");
    static emptyText = _t("Customers, vendors, colleagues: everyone you work with, in one place.");
    static icon = "fa-address-card-o";
    static newLabel = _t("New contact");
    static prefix = "contact";
    get context() {
        return { default_is_company: true }; // as Odoo's Contacts menu
    }
}

class CompaniesPage extends ListPage {
    static title = _t("Companies");
    static subtitle = _t("The businesses you work with, with their people and addresses.");
    static emptyTitle = _t("No company yet");
    static emptyText = _t("Add the businesses you work with; their people are added inside them.");
    static icon = "fa-building-o";
    static newLabel = _t("New company");
    static prefix = "company";
    get domain() {
        return [["is_company", "=", true]];
    }
    get context() {
        return { default_is_company: true };
    }
}

class PeoplePage extends ListPage {
    static title = _t("People");
    static subtitle = _t("Individuals, on their own or working for one of your companies.");
    static emptyTitle = _t("No person yet");
    static emptyText = _t("Individuals, on their own or working for one of your companies.");
    static icon = "fa-user-o";
    static newLabel = _t("New person");
    static prefix = "person";
    get domain() {
        return [["is_company", "=", false]];
    }
    get context() {
        return { default_is_company: false };
    }
}

class CustomersPage extends ListPage {
    static title = _t("Customers");
    static subtitle = _t("Contacts you have sold to, the most active first.");
    static emptyTitle = _t("No customer yet");
    static emptyText = _t("A contact becomes a customer with its first invoice or sales order.");
    static icon = "fa-handshake-o";
    static newLabel = _t("New customer");
    static prefix = "customer";
    get domain() {
        return [["customer_rank", ">", 0]];
    }
    get context() {
        // Odoo's own customer mode: sorted by customer rank, new ones are customers
        return { res_partner_search_mode: "customer", default_is_company: true, default_customer_rank: 1 };
    }
}

class VendorsPage extends ListPage {
    static title = _t("Vendors");
    static subtitle = _t("Suppliers you buy from, the most active first.");
    static emptyTitle = _t("No vendor yet");
    static emptyText = _t("A contact becomes a vendor with its first bill or purchase order.");
    static icon = "fa-truck";
    static newLabel = _t("New vendor");
    static prefix = "vendor";
    get domain() {
        return [["supplier_rank", ">", 0]];
    }
    get context() {
        return { res_partner_search_mode: "supplier", default_is_company: true, default_supplier_rank: 1 };
    }
}

const actions = registry.category("actions");
actions.add("customer_modern.contacts", ContactsPage);
actions.add("customer_modern.companies", CompaniesPage);
actions.add("customer_modern.people", PeoplePage);
actions.add("customer_modern.customers", CustomersPage);
actions.add("customer_modern.vendors", VendorsPage);
