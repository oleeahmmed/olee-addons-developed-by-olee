import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { money, moneyShort } from "@modern_theme/js/app_kit/utils";
import { openFullForm } from "@modern_theme/js/app_kit/list_page";

const { DateTime } = luxon;

export class PurchaseOverview extends Component {
    static template = "purchase_modern.Overview";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ loading: true, refreshing: false, error: false, data: null });
        onWillStart(() => this.load());
    }

    async load() {
        try {
            const [orders, bills, receipts, returns, company] = await Promise.all([
                this.orm.searchRead("purchase.order", [], [
                    "name", "partner_id", "state", "amount_total", "date_order", "date_approve",
                    "invoice_status", "receipt_status",
                ], { order: "date_order desc", limit: 500 }),
                this.orm.searchRead("account.move", [
                    "|", "|",
                    ["move_type", "=", "in_invoice"],
                    ["move_type", "=", "in_refund"],
                    ["move_type", "=", "in_receipt"],
                ], ["state", "move_type", "amount_total", "invoice_date_due", "payment_state"], {
                    order: "invoice_date desc", limit: 500,
                }),
                this.orm.searchRead("stock.picking", [
                    ["picking_type_code", "=", "incoming"],
                ], ["state", "scheduled_date", "return_id"], { order: "scheduled_date desc", limit: 500 }),
                this.orm.searchRead("stock.picking", [
                    ["return_id", "!=", false],
                ], ["state", "scheduled_date"], { order: "scheduled_date desc", limit: 500 }),
                this.orm.read("res.company", [user.activeCompany.id], ["currency_id"]),
            ]);
            const openOrders = orders.filter((row) => row.state === "purchase");
            const rfqs = orders.filter((row) => ["draft", "sent", "to approve"].includes(row.state));
            const openBills = bills.filter((row) => row.state !== "cancel");
            const openReceipts = receipts.filter((row) => ["draft", "waiting", "confirmed", "assigned"].includes(row.state));
            const sum = (rows, field) => rows.reduce((total, row) => total + (Number(row[field]) || 0), 0);
            const readyToBill = openOrders.filter((row) => row.invoice_status === "to invoice");
            const fullyReceived = openOrders.filter((row) => row.receipt_status === "full");
            const healthRate = openOrders.length
                ? Math.round((fullyReceived.length * 100) / openOrders.length)
                : 0;
            const vendorMap = new Map();
            for (const order of openOrders) {
                const id = order.partner_id?.[0] || 0;
                if (!vendorMap.has(id)) {
                    vendorMap.set(id, { id, name: order.partner_id?.[1] || _t("No vendor"), amount: 0, count: 0 });
                }
                const vendor = vendorMap.get(id);
                vendor.amount += Number(order.amount_total) || 0;
                vendor.count += 1;
            }
            const topVendors = [...vendorMap.values()].sort((a, b) => b.amount - a.amount).slice(0, 5);
            const monthMap = new Map();
            for (const order of openOrders) {
                const date = order.date_approve || order.date_order;
                if (!date) continue;
                const key = date.slice(0, 7);
                monthMap.set(key, (monthMap.get(key) || 0) + (Number(order.amount_total) || 0));
            }
            const months = [];
            const now = DateTime.now();
            for (let i = 5; i >= 0; i--) {
                const date = now.minus({ months: i });
                const key = date.toFormat("yyyy-MM");
                months.push({
                    key,
                    label: date.toFormat("LLL"),
                    amount: monthMap.get(key) || 0,
                });
            }
            const maxMonth = Math.max(1, ...months.map((month) => month.amount));
            months.forEach((month) => {
                month.height = month.amount > 0 ? Math.max(5, Math.round((month.amount * 100) / maxMonth)) : 0;
            });
            this.state.data = {
                currencyId: company[0].currency_id[0],
                rfqs: rfqs.length,
                orders: openOrders.length,
                bills: openBills.length,
                receipts: openReceipts.length,
                returns: returns.length,
                purchaseValue: sum(openOrders, "amount_total"),
                billValue: sum(openBills, "amount_total"),
                toReceive: receipts.filter((row) => ["waiting", "confirmed", "assigned"].includes(row.state)).length,
                toBill: readyToBill.length,
                overdueBills: bills.filter((row) => row.state === "posted" && row.payment_state !== "paid" && row.invoice_date_due && row.invoice_date_due < new Date().toISOString().slice(0, 10)).length,
                healthRate,
                healthTitle: healthRate >= 75 ? _t("Strong purchasing flow") : healthRate >= 50 ? _t("Healthy purchasing flow") : _t("Needs attention"),
                recentOrders: openOrders.slice(0, 5).map((row) => ({
                    id: row.id,
                    name: row.name,
                    partner: row.partner_id?.[1] || _t("No vendor"),
                    date: row.date_approve || row.date_order,
                    amount: row.amount_total,
                    state: row.state,
                    receiptStatus: row.receipt_status,
                    invoiceStatus: row.invoice_status,
                })),
                topVendors,
                months,
            };
            this.state.error = false;
        } catch {
            this.state.error = true;
        } finally {
            this.state.loading = false;
        }
    }

    async refresh() {
        this.state.refreshing = true;
        await this.load();
        this.state.refreshing = false;
    }

    open(xmlid) {
        return this.action.doAction(xmlid);
    }

    openOrder(id) {
        return openFullForm(this.action, "purchase.order", id);
    }

    get firstName() {
        return (user.name || "").split(" ")[0];
    }

    get greeting() {
        const hour = DateTime.now().hour;
        return hour < 12 ? _t("Good morning") : hour < 17 ? _t("Good afternoon") : _t("Good evening");
    }

    get todayLabel() {
        return DateTime.now().toFormat("cccc, d LLLL");
    }

    money(value) {
        return money(value, this.state.data?.currencyId);
    }

    compactMoney(value) {
        return moneyShort(value, this.state.data?.currencyId);
    }
}

registry.category("actions").add("purchase_modern.overview", PurchaseOverview);
