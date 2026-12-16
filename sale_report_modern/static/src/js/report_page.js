import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { formatFloat } from "@web/core/utils/numbers";
import { download } from "@web/core/network/download";
import { MultiRecordSelector } from "@web/core/record_selectors/multi_record_selector";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { MtDateInput } from "@modern_theme/js/app_kit/date_input";

const { DateTime } = luxon;
const DAY = "yyyy-MM-dd";
const NUMERIC = new Set(["money", "qty", "count", "percent", "rate", "share"]);
const ORDER_STATE_KINDS = new Set(["order", "delivery", "return", "profitability"]);
const PAGE_SIZE = 200;
const STORAGE_KEY = "sale_report_modern.last";

/** Date ranges of the quick buttons above the dates. */
function presets() {
    const today = DateTime.now().startOf("day");
    const quarterStart = today.startOf("quarter");
    const nextMonth = today.plus({ months: 1 });
    return [
        { key: "today", label: _t("Today"), from: today, to: today },
        { key: "yesterday", label: _t("Yesterday"), from: today.minus({ days: 1 }), to: today.minus({ days: 1 }) },
        { key: "week", label: _t("This week"), from: today.startOf("week"), to: today },
        { key: "month", label: _t("This month"), from: today.startOf("month"), to: today },
        {
            key: "next_month",
            label: _t("Next month"),
            from: nextMonth.startOf("month"),
            to: nextMonth.endOf("month").startOf("day"),
        },
        {
            key: "last_month",
            label: _t("Last month"),
            from: today.minus({ months: 1 }).startOf("month"),
            to: today.minus({ months: 1 }).endOf("month").startOf("day"),
        },
        { key: "quarter", label: _t("This quarter"), from: quarterStart, to: today },
        { key: "year", label: _t("This year"), from: today.startOf("year"), to: today },
        {
            key: "last_year",
            label: _t("Last year"),
            from: today.minus({ years: 1 }).startOf("year"),
            to: today.minus({ years: 1 }).endOf("year").startOf("day"),
        },
        { key: "all", label: _t("All dates"), from: false, to: false },
    ];
}

function emptyFilters() {
    const today = DateTime.now().startOf("day");
    return {
        date_from: today.startOf("month").toFormat(DAY),
        date_to: today.toFormat(DAY),
        partner_ids: [],
        user_ids: [],
        team_ids: [],
        product_ids: [],
        categ_ids: [],
        warehouse_ids: [],
        order_ids: [],
        order_state: "sale",
        invoice_state: "posted",
        group_by: "partner",
    };
}

/**
 * Sales Reports: Sales Orders, Deliveries, Returns and Invoices of sales orders, in
 * details (line by line) or summary (totalled by customer, product, month...).
 * Pick the report, the dates and the filters, press "Show report": the table comes from
 * sale.report.modern get_report. Export to Excel, print, click a document to open it.
 */
export class SalesReportPage extends Component {
    static template = "sale_report_modern.ReportPage";
    static components = { MtDateInput, MultiRecordSelector };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.notification = useService("notification");
        const context = this.props.action?.context || {};
        const saved = this.loadSaved();
        this.presets = presets();
        const initialFilters = { ...emptyFilters(), ...(saved.filters || {}) };
        if (context.report_group) {
            initialFilters.group_by = context.report_group;
        }
        const initialPreset = context.report_preset || saved.preset || "month";
        this.state = useState({
            kind: context.report_kind || saved.kind || "order",
            mode: context.report_mode || saved.mode || "details",
            filters: initialFilters,
            preset: initialPreset,
            moreFilters: false,
            options: null,
            report: null,
            loading: false,
            error: null,
            search: "",
            sort: null,
            limit: PAGE_SIZE,
        });
        if (initialPreset && initialPreset !== "custom") {
            this.applyPreset(initialPreset); // "This month" is this month again today
        }
        onWillStart(async () => {
            this.state.options = await this.orm.call("sale.report.modern", "get_options", []);
            const allowed = new Set((this.state.options?.kinds || []).map((k) => k.key));
            if (allowed.size && !allowed.has(this.state.kind)) {
                this.state.kind = "order";
            }
        });
    }

    // ------------------------------------------------------------ memory

    loadSaved() {
        try {
            return JSON.parse(window.localStorage.getItem(STORAGE_KEY) || "{}") || {};
        } catch {
            return {};
        }
    }
    save() {
        const { kind, mode, filters, preset } = this.state;
        try {
            window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ kind, mode, filters, preset }));
        } catch {
            // private mode: no memory, nothing else changes
        }
    }

    // ------------------------------------------------------------ choices

    get kinds() {
        return this.state.options?.kinds || [];
    }
    get kindInfo() {
        return this.kinds.find((k) => k.key === this.state.kind) || {};
    }
    get groups() {
        return this.state.options?.groups || [];
    }
    get dateLabel() {
        return {
            order: _t("Order date from"),
            performance: _t("Order date from"),
            profitability: _t("Order date from"),
            delivery: _t("Delivery date from"),
            return: _t("Return date from"),
            invoice: _t("Invoice date from"),
            outstanding: _t("Invoice date from"),
            forecast: _t("Expected date from"),
        }[this.state.kind] || _t("Date from");
    }
    get showOrderState() {
        return ORDER_STATE_KINDS.has(this.state.kind);
    }
    get showInvoiceState() {
        return this.state.kind === "invoice";
    }
    get modeLabel() {
        return this.state.mode === "summary" ? _t("Summary") : _t("Details");
    }
    get orderStates() {
        return this.state.options?.order_states || [];
    }
    get invoiceStates() {
        return this.state.options?.invoice_states || [];
    }
    get multiTeam() {
        return Boolean(this.state.options?.multi_team);
    }
    get multiWarehouse() {
        return Boolean(this.state.options?.multi_warehouse);
    }
    get activeFilterCount() {
        const f = this.state.filters;
        return ["partner_ids", "user_ids", "team_ids", "product_ids", "categ_ids", "warehouse_ids", "order_ids"].filter(
            (key) => f[key].length
        ).length;
    }

    setKind(kind) {
        if (kind !== this.state.kind) {
            this.state.kind = kind;
            this.state.report = null;
            this.state.error = null;
        }
    }
    setMode(mode) {
        if (mode !== this.state.mode) {
            this.state.mode = mode;
            this.state.report = null;
        }
    }
    applyPreset(key) {
        const preset = this.presets.find((p) => p.key === key);
        if (preset) {
            this.state.filters.date_from = preset.from ? preset.from.toFormat(DAY) : false;
            this.state.filters.date_to = preset.to ? preset.to.toFormat(DAY) : false;
            this.state.preset = key;
        }
    }
    setDate(field, value) {
        this.state.filters[field] = value || false;
        this.state.preset = "custom";
    }
    setIds(field, ids) {
        this.state.filters[field] = ids;
    }
    reset() {
        this.state.filters = emptyFilters();
        this.state.preset = "month";
        this.state.report = null;
        this.state.error = null;
        this.save();
    }

    // ------------------------------------------------------------ report

    async submit() {
        const { filters } = this.state;
        if (filters.date_from && filters.date_to && filters.date_from > filters.date_to) {
            this.notification.add(_t("The start date is after the end date."), { type: "warning" });
            return;
        }
        this.state.loading = true;
        this.state.error = null;
        this.save();
        try {
            this.state.report = await this.orm.call("sale.report.modern", "get_report", [
                this.state.kind,
                this.state.mode,
                filters,
            ]);
            this.state.search = "";
            this.state.sort = null;
            this.state.limit = PAGE_SIZE;
        } catch (error) {
            this.state.report = null;
            this.state.error = error?.data?.message || error?.message || _t("The report could not be made.");
        } finally {
            this.state.loading = false;
        }
    }

    exportXlsx() {
        if (!this.state.report) {
            return;
        }
        return download({
            url: "/sale_report_modern/xlsx",
            data: {
                data: JSON.stringify({
                    kind: this.state.report.kind,
                    mode: this.state.report.mode,
                    filters: this.state.filters,
                    company_ids: user.context.allowed_company_ids || [],
                }),
            },
        });
    }

    print() {
        window.print();
    }

    // ------------------------------------------------------------ table

    get columns() {
        return this.state.report?.columns || [];
    }
    get filteredRows() {
        const report = this.state.report;
        if (!report) {
            return [];
        }
        let rows = report.rows;
        const term = this.state.search.trim().toLowerCase();
        if (term) {
            const textKeys = this.columns.filter((c) => !NUMERIC.has(c.type)).map((c) => c.key);
            rows = rows.filter((row) => textKeys.some((key) => String(row[key] ?? "").toLowerCase().includes(term)));
        }
        const sort = this.state.sort;
        if (sort) {
            const col = this.columns.find((c) => c.key === sort.key);
            const numeric = col && NUMERIC.has(col.type);
            rows = [...rows].sort((a, b) => {
                const x = a[sort.key] ?? (numeric ? 0 : "");
                const y = b[sort.key] ?? (numeric ? 0 : "");
                const cmp = numeric ? x - y : String(x).localeCompare(String(y));
                return sort.asc ? cmp : -cmp;
            });
        }
        return rows;
    }
    get visibleRows() {
        return this.filteredRows.slice(0, this.state.limit);
    }
    get hiddenCount() {
        return Math.max(this.filteredRows.length - this.state.limit, 0);
    }
    /** Totals of the report, or of the rows found when searching. */
    get totals() {
        const report = this.state.report;
        if (!report) {
            return {};
        }
        if (!this.state.search.trim()) {
            return report.totals;
        }
        const totals = {};
        const rows = this.filteredRows;
        for (const col of this.columns) {
            if (col.total) {
                totals[col.key] = rows.reduce((sum, row) => sum + (row[col.key] || 0), 0);
            }
        }
        if (report.kind === "profitability") {
            totals.margin_pct = totals.untaxed ? (totals.margin / totals.untaxed) * 100 : 0;
        } else if (report.kind === "performance") {
            totals.collection_pct = totals.invoiced_amt > 0.005 ? (totals.collected / totals.invoiced_amt) * 100 : 0;
            if ("target" in totals) {
                totals.target_pct = totals.target > 0 ? (Math.max(totals.sold || 0, 0) / totals.target) * 100 : 0;
            }
        } else if (report.kind === "forecast") {
            totals.probability = totals.expected ? (totals.weighted / totals.expected) * 100 : 0;
        }
        return totals;
    }
    /** Up to four headline figures of the report, above the table. */
    get kpis() {
        const report = this.state.report;
        if (!report) {
            return [];
        }
        const byKind = {
            order: ["total", "untaxed", "orders", "qty"],
            performance: ["sold", "invoiced_amt", "collected", "target"],
            profitability: ["untaxed", "cost", "margin", "margin_pct"],
            delivery: ["value", "qty", "pickings", "orders"],
            return: ["value", "qty", "pickings", "orders"],
            invoice: ["total", "paid", "due", "invoices"],
            outstanding: ["due", "total", "paid", "invoices"],
            forecast: ["weighted", "expected", "probability", "items"],
        };
        const order = byKind[report.kind] || ["total", "value", "untaxed", "orders", "qty"];
        const byKey = Object.fromEntries(this.columns.map((c) => [c.key, c]));
        const kpis = [];
        for (const key of order) {
            if (byKey[key] && key in this.totals && kpis.length < 4) {
                kpis.push({ key, label: byKey[key].label, type: byKey[key].type, value: this.totals[key] });
            }
        }
        if (kpis.length < 4) {
            kpis.push({
                key: "rows",
                label: report.mode === "summary" ? _t("Groups") : _t("Lines"),
                type: "count",
                value: this.filteredRows.length,
            });
        }
        return kpis;
    }

    sortBy(col) {
        const sort = this.state.sort;
        if (sort?.key === col.key) {
            this.state.sort = sort.asc ? { key: col.key, asc: false } : null;
        } else {
            this.state.sort = { key: col.key, asc: !NUMERIC.has(col.type) };
        }
    }
    sortIcon(col) {
        const sort = this.state.sort;
        if (sort?.key !== col.key) {
            return "fa-sort srm-sort-idle";
        }
        return sort.asc ? "fa-sort-asc" : "fa-sort-desc";
    }
    showMore() {
        this.state.limit += PAGE_SIZE * 5;
    }

    isNumeric(col) {
        return NUMERIC.has(col.type);
    }
    format(col, value) {
        if (value === undefined || value === null || value === false || value === "") {
            return NUMERIC.has(col.type) ? this.formatNumber(col.type, 0) : "";
        }
        if (col.type === "date") {
            return DateTime.fromISO(value).toFormat("dd LLL yyyy");
        }
        if (NUMERIC.has(col.type)) {
            return this.formatNumber(col.type, value);
        }
        return value;
    }
    formatNumber(type, value) {
        const digits = this.state.report?.currency?.digits ?? 2;
        if (type === "money") {
            return formatFloat(value, { digits: [69, digits] });
        }
        if (type === "count") {
            return formatFloat(value, { digits: [69, 0] });
        }
        if (type === "share" || type === "rate") {
            return `${formatFloat(value, { digits: [69, 1] })}%`;
        }
        if (type === "percent") {
            return value ? formatFloat(value, { digits: [69, 2] }) : "";
        }
        // quantities: no trailing zeros
        return formatFloat(value, { digits: [69, 2], trailingZeros: false });
    }
    formatKpi(kpi) {
        const text = this.formatNumber(kpi.type, kpi.value);
        const currency = this.state.report?.currency;
        if (kpi.type !== "money" || !currency) {
            return text;
        }
        return currency.position === "after" ? `${text} ${currency.symbol}` : `${currency.symbol} ${text}`;
    }
    isNegative(col, value) {
        return NUMERIC.has(col.type) && value < 0;
    }
    shareWidth(value) {
        return `${Math.max(0, Math.min(100, value || 0))}%`;
    }

    openLink(link) {
        if (!link) {
            return;
        }
        const [resModel, resId] = link;
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: resModel,
            res_id: resId,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("sale_report_modern.report", SalesReportPage);
