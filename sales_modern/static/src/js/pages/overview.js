import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";

const { DateTime } = luxon;
const PERIODS = [7, 30, 90];

/**
 * Sales Overview: bookings and quotation conversion, the sales pipeline, recent
 * orders, work that needs attention, and a six-month / top-performer analysis.
 * The backend returns every dataset together from sm.overview.get_data.
 */
export class SalesOverview extends Component {
    static template = "sales_modern.Overview";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            loading: true,
            refreshing: false,
            data: null,
            error: false,
            canCreate: false,
            days: 30,
        });
        onWillStart(async () => {
            const [canCreate] = await Promise.all([
                user.checkAccessRight("sale.order", "create").catch(() => false),
                this.load(),
            ]);
            this.state.canCreate = canCreate;
        });
    }

    get periods() {
        return PERIODS.map((days) => ({ days, label: _t("%s days", days) }));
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

    get periodLabel() {
        return _t("Last %s days", this.state.days);
    }

    get health() {
        const rate = this.state.data?.kpis?.conversion;
        if (rate === null || rate === undefined) {
            return { tone: "is-none", title: _t("No closed quotes yet"), rate: 0 };
        }
        if (rate >= 45) {
            return { tone: "is-good", title: _t("Strong momentum"), rate };
        }
        if (rate >= 30) {
            return { tone: "is-good", title: _t("Healthy conversion"), rate };
        }
        if (rate >= 15) {
            return { tone: "is-warn", title: _t("Room to improve"), rate };
        }
        return { tone: "is-bad", title: _t("Needs a closer look"), rate };
    }

    async load() {
        try {
            const data = await this.orm.call("sm.overview", "get_data", [this.state.days]);

            const cashflow = data.cashflow || [];
            const maxMonth = Math.max(
                1,
                ...data.months.map((m) => Number(m.amount) || 0),
                ...cashflow.map((m) => Math.max(Number(m.sold) || 0, Number(m.collected) || 0))
            );
            data.months = data.months.map((month, index, months) => {
                const date = DateTime.fromISO(month.date);
                const amount = Number(month.amount) || 0;
                const cf = cashflow[index] || {};
                const invoiced = Number(cf.invoiced) || 0;
                const collected = Number(cf.collected) || 0;
                return {
                    ...month,
                    amount,
                    invoiced,
                    collected,
                    label: date.toFormat("LLL"),
                    year: date.toFormat("yyyy"),
                    height: amount > 0 ? Math.max(5, Math.round((amount * 100) / maxMonth)) : 0,
                    collectedHeight: collected > 0 ? Math.max(5, Math.round((collected * 100) / maxMonth)) : 0,
                    current: index === months.length - 1,
                };
            });
            data.hasRevenue = data.months.some((m) => m.amount > 0 || m.collected > 0);

            const prepareRanks = (rows) => {
                const list = rows || [];
                const max = Math.max(1, ...list.map((row) => Math.abs(Number(row.amount) || 0)));
                return list.map((row) => ({
                    ...row,
                    width: Math.max(0, Math.round((Math.abs(Number(row.amount) || 0) * 100) / max)),
                }));
            };
            data.products = prepareRanks(data.products);
            data.customers = prepareRanks(data.customers);
            data.teams = prepareRanks(data.teams);
            data.salespersons = prepareRanks(data.salespersons);
            data.receivables = prepareRanks(data.receivables);
            data.loss_orders = data.loss_orders || [];
            data.flags = data.flags || {};

            this.state.data = data;
            this.state.error = false;
        } catch {
            this.state.error = true;
            if (!this.state.data) {
                this.state.data = null;
            }
        }
        this.state.loading = false;
    }

    async refresh() {
        this.state.refreshing = true;
        await this.load();
        this.state.refreshing = false;
    }

    async setPeriod(days) {
        if (!PERIODS.includes(days) || days === this.state.days) {
            return;
        }
        this.state.days = days;
        this.state.refreshing = true;
        await this.load();
        this.state.refreshing = false;
    }

    money(value) {
        const currency = this.state.data?.currency || {};
        const decimals = Number.isInteger(currency.decimals) ? currency.decimals : 2;
        const formatted = new Intl.NumberFormat(undefined, {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        }).format(Number(value) || 0);
        const symbol = currency.symbol || currency.code || "";
        return currency.position === "before"
            ? `${symbol}\u00a0${formatted}`
            : `${formatted}\u00a0${symbol}`;
    }

    initials(text) {
        const words = (text || "").replace(/[^\p{L}\p{N} ]/gu, " ").split(" ").filter(Boolean);
        return ((words[0] || "?")[0] + (words[1] ? words[1][0] : (words[0] || "")[1] || "")).toUpperCase();
    }

    stateLabel(state) {
        return {
            draft: _t("Draft"),
            sent: _t("Sent"),
            sale: _t("Confirmed"),
            done: _t("Confirmed"),
        }[state] || state;
    }

    dateLabel(date) {
        return date ? DateTime.fromISO(date).toFormat("d LLL") : "";
    }

    relativeDate(date) {
        return date ? DateTime.fromISO(date).toRelative() : "";
    }

    attentionLabel(kind) {
        return {
            overdue: _t("Quote expired"),
            to_invoice: _t("Waiting to invoice"),
            expiring: _t("Quote expiring"),
            idle: _t("Draft needs follow-up"),
        }[kind] || _t("Follow up");
    }

    attentionAge(row) {
        if (row.kind === "overdue") {
            return _t("%s days overdue", row.days);
        }
        if (row.kind === "expiring") {
            return row.days === 0 ? _t("Expires today") : _t("Expires in %s days", row.days);
        }
        if (row.kind === "to_invoice") {
            return _t("%s days waiting", row.days);
        }
        return _t("%s days idle", row.days);
    }

    openStage(key) {
        const actionId = key === "draft" || key === "sent"
            ? "sales_modern.action_quotations"
            : key === "to_invoice"
                ? "sales_modern.action_to_invoice"
                : "sales_modern.action_orders";
        return this.action.doAction(actionId);
    }

    open(xmlid) {
        return this.action.doAction(xmlid);
    }

    openReport(reportXmlid, fallbackXmlid) {
        const target = this.state.data?.flags?.has_reports ? reportXmlid : fallbackXmlid;
        return this.action.doAction(target);
    }

    openDeliveries() {
        return this.open(
            this.state.data?.flags?.can_see_stock
                ? "sales_modern.action_pending_deliveries"
                : "sales_modern.action_partial_deliveries"
        );
    }

    openRecord(id) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sale.order",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    newQuotation() {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: _t("New quotation"),
            res_model: "sale.order",
            views: [[false, "form"]],
            context: { default_state: "draft" },
        });
    }
}

registry.category("actions").add("sales_modern.overview", SalesOverview);
