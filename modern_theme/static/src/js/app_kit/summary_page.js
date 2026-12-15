import { onWillStart, useState } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { ListPage } from "./list_page";

const { DateTime } = luxon;

const fieldsPromises = {};
/** Field names of a model (fetched once per page load), to skip tiles on missing fields. */
function loadFieldNames(orm, model) {
    fieldsPromises[model] ||= orm
        .call(model, "fields_get", [], { attributes: ["type"] })
        .then((fields) => new Set(Object.keys(fields)))
        .catch(() => {
            delete fieldsPromises[model];
            return null;
        });
    return fieldsPromises[model];
}

export function m2oId(value) {
    return Array.isArray(value) ? value[0] : value?.id || value || false;
}

/**
 * A document list page with a header (icon, title, purpose) and a row of summary
 * tiles over Odoo's own views: how many documents, and for how much. A tile is also
 * a filter: tap "Sent" to see only those; tap it again for all of them.
 *
 * Used by Quotations / Sales Orders (sale_pages.js, also in Modern CRM) and by the
 * RFQ / Purchase Orders pages of Modern Purchase. Subclasses describe:
 *   states      – values of `stateField` the page lists
 *   statFields  – fields read for the tiles (amount, currency and what the tests use)
 *   tiles       – [{ key, label, icon, tone, domain(now), test(row, now), field? }]
 *                 `field`: the tile only shows when the model has that field
 *                 (e.g. receipt_status comes with purchase_stock)
 *   tileNote(rows) – optional: the small line under the count, for pages without
 *                 amounts (e.g. "DHU 3.20" on inspections); default is the amount
 *   tile.amountField – optional: the amount a tile sums (e.g. amount_residual on
 *                 "Unpaid"); default is the page's amountField
 *   pro         – the page uses the full page design (stat strip, one list card;
 *                 modern_theme/static/src/scss/apps/sales.scss, `.mt-pro`)
 */
export class SummaryListPage extends ListPage {
    static template = "modern_theme.SaleListPage";
    static states = [];
    static stateField = "state";
    static amountField = "amount_total";
    static statFields = [];
    static tiles = [];
    static tileNote = null;
    static pro = false;

    setup() {
        super.setup();
        this.summary = useState({ tile: "all", rows: null, fields: null });
        // before the first render: a state change while Odoo's view is still mounting
        // would restart it
        onWillStart(() => this.loadSummary());
    }
    /** Extra domain of the whole page (e.g. a sales team), tiles excluded. */
    get scopeDomain() {
        return [];
    }
    get baseDomain() {
        const C = this.constructor;
        return [[C.stateField, "in", C.states], ...this.scopeDomain];
    }
    get availableTiles() {
        const fields = this.summary.fields;
        return this.constructor.tiles.filter((t) => !t.field || !fields || fields.has(t.field));
    }
    get tileSpec() {
        return this.availableTiles.find((t) => t.key === this.summary.tile) || this.availableTiles[0];
    }
    get domain() {
        const spec = this.tileSpec;
        return [...this.baseDomain, ...(spec?.domain ? spec.domain(DateTime.now()) : [])];
    }
    async loadSummary() {
        const C = this.constructor;
        try {
            const fields = await loadFieldNames(this.orm, C.resModel);
            this.summary.fields = fields;
            const tileAmounts = C.tiles.map((t) => t.amountField).filter(Boolean);
            const wanted = [C.amountField, ...tileAmounts, "currency_id", C.stateField, ...C.statFields];
            const names = [...new Set(wanted)].filter((f) => !fields || fields.has(f));
            this.summary.rows = await this.orm.searchRead(C.resModel, this.baseDomain, names, { limit: 5000 });
        } catch {
            this.summary.rows = [];
        }
    }
    /** The tiles with their count and amount (in the currency most documents use). */
    get tiles() {
        const C = this.constructor;
        const rows = this.summary.rows || [];
        const now = DateTime.now();
        const currencyCount = {};
        for (const r of rows) {
            const id = m2oId(r.currency_id);
            currencyCount[id] = (currencyCount[id] || 0) + 1;
        }
        const currencyId = Number(Object.entries(currencyCount).sort((a, b) => b[1] - a[1])[0]?.[0]) || false;
        return this.availableTiles.map((t) => {
            const hit = rows.filter((r) => !t.test || t.test(r, now));
            const amountField = t.amountField || C.amountField;
            const sum = hit
                .filter((r) => m2oId(r.currency_id) === currencyId)
                .reduce((s, r) => s + (r[amountField] || 0), 0);
            let amount = this.summary.rows && currencyId ? formatCurrency(sum, currencyId) : "";
            if (C.tileNote) {
                amount = this.summary.rows ? C.tileNote(hit) : "";
            }
            return {
                ...t,
                count: this.summary.rows ? hit.length : "–",
                amount,
                active: t.key === (this.tileSpec?.key || "all"),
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
