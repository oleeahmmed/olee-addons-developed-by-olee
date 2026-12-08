import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";

const { DateTime } = luxon;

const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

const STAGES = [
    { key: "delivered", label: _t("Delivered") },
    { key: "ready", label: _t("Ready to deliver") },
    { key: "work", label: _t("In sections") },
    { key: "todo", label: _t("Not started") },
];

/**
 * Order Tracking: the open orders with their status at a glance; an order no, a buyer PO or
 * a production no opens one: each item as delivered / ready / in sections / not started, the
 * sections its goods are in now, its production orders, deliveries and moves.
 * Everything is read from Odoo's own records (sales order, manufacturing orders, transfers).
 */
export class FloorTracking extends Component {
    static template = "mrp_modern.Tracking";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.input = useRef("input");
        this.root = useRef("root");
        this.state = useState({
            query: "",
            suggestions: [],
            open: false,
            active: -1,
            recent: [],
            data: null,
            loading: false,
            notFound: "",
            historyFilter: "all",
            filter: "all",
            open_items: {},
            showHistory: false,
        });
        this.suggestDebounced = useDebounced(() => this.suggest(), 180);
        onWillStart(async () => {
            const params = this.props.action?.params || {};
            if (params.kind && params.id) {
                await this.load(params.kind, Number(params.id));
            } else {
                await this.loadOverview();
            }
        });
    }

    // ------------------------------------------------------------------ helpers
    fmt(value) {
        return numberFormat.format(value || 0);
    }
    pct(value) {
        return `${Math.round(value || 0)}%`;
    }
    isZero(value) {
        return Math.abs(value || 0) < 0.00001;
    }
    get data() {
        return this.state.data;
    }
    get stageList() {
        return STAGES;
    }
    /** The ship date as a tile: today + days left (the server says how many). */
    dateTile(order) {
        if (!order || order.days === false || order.days === undefined) {
            return null;
        }
        const date = DateTime.now().plus({ days: order.days });
        return { day: date.toFormat("d"), month: date.toFormat("LLL"), late: order.late };
    }
    /** One item as a production line: store, the sections its goods are in now, ready, shipped. */
    stations(item) {
        const shipped = this.stageQty(item, "delivered");
        return [
            { key: "store", label: _t("Not started"), qty: item.todo || 0, tone: "todo" },
            ...item.sections.map((s) => ({ key: `s-${s.name}`, label: s.name, qty: s.qty, tone: "work" })),
            ...(item.sections.length ? [] : [{ key: "floor", label: _t("Sections"), qty: 0, tone: "work" }]),
            { key: "ready", label: _t("Ready"), qty: item.ready || 0, tone: "ready" },
            { key: "shipped", label: _t("Delivered"), qty: shipped, tone: "delivered" },
        ];
    }
    /** The same line for an order on the follow-up list, in shares of what was ordered. */
    miniStations(row) {
        const pct = (key) => row.stages.find((s) => s.key === key)?.pct || 0;
        return [
            { key: "todo", label: _t("Not started"), pct: pct("todo") },
            { key: "work", label: _t("In sections"), pct: pct("work") },
            { key: "ready", label: _t("Ready"), pct: pct("ready") },
            { key: "delivered", label: _t("Delivered"), pct: pct("delivered") },
        ];
    }
    headline(summary) {
        const pct = (key) => `${Math.round(summary.stages.find((s) => s.key === key)?.pct || 0)}%`;
        return _t("%(shipped)s delivered, %(ready)s ready to deliver, %(work)s in the sections", {
            ready: pct("ready"),
            shipped: pct("delivered"),
            work: pct("work"),
        });
    }
    pctLabel(value) {
        return `${Math.round(value || 0)}%`;
    }
    stageQty(item, key) {
        return item.stages.find((s) => s.key === key)?.qty || 0;
    }
    /** Bar segments worth drawing (a zero share draws nothing). */
    segments(stages) {
        return stages.filter((s) => s.pct > 0.05);
    }
    dueLabel(order) {
        if (!order || order.days === false || order.days === undefined) {
            return "";
        }
        if (order.status === "delivered") {
            return "";
        }
        if (order.days === 0) {
            return _t("due today");
        }
        if (order.days > 0) {
            return order.days === 1 ? _t("in 1 day") : _t("in %s days", order.days);
        }
        return order.days === -1 ? _t("1 day late") : _t("%s days late", -order.days);
    }
    get filters() {
        const rows = this.state.recent;
        const count = (f) => rows.filter((r) => this.matches(r, f)).length;
        return [
            ["all", _t("All open orders")],
            ["late", _t("Late")],
            ["work", _t("In production")],
            ["ready", _t("Ready to deliver")],
            ["todo", _t("Not started")],
        ]
            .map(([key, label]) => ({ key, label, count: count(key) }))
            .filter((f) => f.key === "all" || f.count);
    }
    matches(row, filter) {
        if (filter === "all") {
            return true;
        }
        if (filter === "late") {
            return row.late;
        }
        if (filter === "work") {
            return row.status === "work" || row.status === "partial";
        }
        return row.status === filter;
    }
    get rows() {
        return this.state.recent.filter((r) => this.matches(r, this.state.filter));
    }
    toggleItem(key) {
        this.state.open_items[key] = !this.state.open_items[key];
    }
    get kindLabel() {
        return this.data?.kind === "order" ? _t("Order") : _t("Production No");
    }
    get history() {
        const rows = this.data?.history || [];
        const f = this.state.historyFilter;
        return f === "all" ? rows : rows.filter((r) => r.kind === f);
    }
    get historyFilters() {
        const rows = this.data?.history || [];
        const kinds = [
            ["all", _t("All")],
            ["start", _t("Raw materials")],
            ["move", _t("Section transfers")],
            ["finish", _t("Produced")],
            ["reject", _t("Scrapped")],
            ["back", _t("Back")],
        ];
        return kinds.filter(([k]) => k === "all" || rows.some((r) => r.kind === k));
    }
    /** Where each part of an item is: waiting for raw materials, per section, finished. */
    itemChips(item) {
        const chips = [];
        if (!this.isZero(item.waiting)) {
            chips.push({ key: "wait", label: _t("Not started"), qty: item.waiting, tone: "new" });
        }
        for (const s of item.sections) {
            chips.push({ key: `s${s.name}`, label: s.name, qty: s.qty, tone: "work" });
        }
        chips.push({ key: "fin", label: _t("Finished"), qty: item.finished, tone: this.isZero(item.finished) ? "zero" : "finished" });
        if (!this.isZero(item.rejected)) {
            chips.push({ key: "rej", label: _t("Scrapped"), qty: item.rejected, tone: "reject" });
        }
        return chips;
    }

    // ------------------------------------------------------------------ search
    async loadOverview() {
        this.state.recent = await this.orm.call("mrp.production", "floor_tracking_overview", []);
    }
    async loadRecent() {
        await this.loadOverview();
    }
    openOverviewRow(row) {
        return this.load("order", row.id);
    }
    async openOrderTracking() {
        if (this.data?.order) {
            await this.load("order", this.data.order.id);
        }
    }
    onInput(ev) {
        this.state.query = ev.target.value;
        this.state.notFound = "";
        this.suggestDebounced();
    }
    async suggest() {
        const query = this.state.query.trim();
        if (!query) {
            this.state.suggestions = [];
            this.state.open = false;
            return;
        }
        const results = await this.orm.call("mrp.production", "floor_tracking_search", [query]);
        if (query !== this.state.query.trim()) {
            return; // typed on meanwhile
        }
        this.state.suggestions = results;
        this.state.active = results.length ? 0 : -1;
        this.state.open = true;
    }
    onKeydown(ev) {
        const list = this.state.suggestions;
        if (ev.key === "ArrowDown" && list.length) {
            ev.preventDefault();
            this.state.open = true;
            this.state.active = (this.state.active + 1) % list.length;
        } else if (ev.key === "ArrowUp" && list.length) {
            ev.preventDefault();
            this.state.active = (this.state.active - 1 + list.length) % list.length;
        } else if (ev.key === "Enter") {
            ev.preventDefault();
            const pick = this.state.open && list[this.state.active];
            if (pick) {
                this.pick(pick);
            } else {
                this.find();
            }
        } else if (ev.key === "Escape") {
            this.state.open = false;
        }
    }
    onBlur() {
        // let a click on a suggestion land first
        setTimeout(() => (this.state.open = false), 150);
    }
    onFocus() {
        if (this.state.suggestions.length) {
            this.state.open = true;
        }
    }
    async find() {
        const query = this.state.query.trim();
        if (!query) {
            return;
        }
        const found = await this.orm.call("mrp.production", "floor_tracking_find", [query]);
        if (!found) {
            this.state.notFound = query;
            this.state.data = null;
            return;
        }
        await this.load(found.kind, found.id);
    }
    async pick(suggestion) {
        this.state.open = false;
        this.state.query = suggestion.name;
        await this.load(suggestion.kind, suggestion.id);
    }
    async load(kind, id) {
        this.state.loading = true;
        try {
            const data = await this.orm.call("mrp.production", "floor_tracking_data", [kind, id]);
            this.state.data = data || null;
            this.state.notFound = data ? "" : String(id);
            this.state.historyFilter = "all";
            this.state.showHistory = false;
            this.state.open_items = {};
            if (data) {
                if (data.items.length === 1) {
                    this.state.open_items[data.items[0].key] = true;
                }
                this.state.query = data.title;
                this.props.updateActionState?.({ kind, id });
                this.root?.el?.scrollTo?.({ top: 0 });
            }
        } finally {
            this.state.loading = false;
        }
    }
    async clear() {
        this.state.data = null;
        this.state.query = "";
        this.state.suggestions = [];
        this.state.notFound = "";
        await this.loadRecent();
        this.input.el?.focus();
    }
    async refresh() {
        if (this.data) {
            const kind = this.data.kind;
            const id = kind === "order" ? this.data.order.id : this.data.production.id;
            await this.load(kind, id);
        }
    }

    // ------------------------------------------------------------------ open / print
    openRecord(model, id) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: id,
            views: [[false, "form"]],
            target: "current",
        });
    }
    openOrder() {
        return this.openRecord("sale.order", this.data.order.id);
    }
    openProduction(id) {
        return this.openRecord("mrp.production", id);
    }
    openHistory(row) {
        return this.openRecord(row.model, row.id);
    }
    openPicking(id) {
        return id && this.openRecord("stock.picking", id);
    }
    async moveGoods(productionId) {
        const action = await this.orm.call("mrp.production", "action_floor_transfer", [[productionId]]);
        return this.action.doAction(action);
    }
    print() {
        const isOrder = this.data.kind === "order";
        const id = isOrder ? this.data.order.id : this.data.production.id;
        return this.action.doAction(
            isOrder ? "mrp_modern.action_report_order_tracking" : "mrp_modern.action_report_production_tracking",
            { additionalContext: { active_model: isOrder ? "sale.order" : "mrp.production", active_id: id, active_ids: [id] } }
        );
    }
}

registry.category("actions").add("mrp_modern.tracking", FloorTracking);
