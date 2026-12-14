import { Component, onMounted, onWillStart, onWillUnmount, useExternalListener, useRef, useState } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { usePinApp } from "./app_context";
import { ProductDrawer, openQuickDrawer } from "./drawer";
import { APP_XMLID } from "./pages";
import { PsCustomerPicker, PsDayEndDialog, PsHeldDialog, PsPinDialog } from "./counter/dialogs";
import { flushQueue, isConnectionError, queueOrder, readQueue } from "./counter/offline";
import { printReceipt, printTemplate } from "./counter/print";
import { PsBillPreview } from "./counter/bill_preview";
import { PsExpenseDialog, PsLabelsDialog, PsModifierDialog, PsQtyDialog, PsReturnDialog, PsStockToolDialog } from "./counter/tools";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { Dialog } from "@web/core/dialog/dialog";
import { PsAppBar, usePsFocus } from "./appbar";

/** Business types (pos_ui_pro's list) whose counter shows food tiles and kitchen tickets. */
const FOOD_BUSINESS = ["restaurant", "cafe", "fastfood", "bakery"];

const SHOP_KEY = "pos_modern.menu.shop";
// Counter layout per browser: "cart" (product grid + cart rail) or "bill" (bill table + product panel).
const LAYOUT_KEY = "pos_modern.menu.layout";
const CONFIRM_KEY = "pos_modern.menu.confirm"; // "1": confirm the payment before saving (default)
const GRID_KEY = "pos_modern.menu.bill_grid";
function readPref(key, fallback) {
    try {
        return window.localStorage.getItem(key) || fallback;
    } catch {
        return fallback;
    }
}
function storePref(key, value) {
    try {
        window.localStorage.setItem(key, value);
    } catch {
        // private window: not remembered
    }
}

function readShop() {
    try {
        return Number(window.localStorage.getItem(SHOP_KEY)) || false;
    } catch {
        return false;
    }
}
function storeShop(id) {
    try {
        window.localStorage.setItem(SHOP_KEY, String(id || ""));
    } catch {
        // private window: not remembered
    }
}
export function newUuid() {
    if (window.crypto?.randomUUID) {
        return window.crypto.randomUUID();
    }
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
        const r = (Math.random() * 16) | 0;
        return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
    });
}
const round2 = (v) => Math.round((Number(v) || 0) * 100) / 100;

/**
 * Menu: the counter of every shop. Pick a category or scan a barcode, adjust the cart
 * (quantity, line and bill discount, note), pick the customer by mobile number, hold the
 * bill, then Pay: split the bill over cash / card / mobile wallets with the change
 * computed, and print the 58 / 80 mm receipt.
 *
 * Prices, taxes, offers and the order itself are computed by the server
 * (pos.config.pos_modern_quote / pos_modern_create_order, saved like the register does).
 *
 * Shop addons extend this screen with patch(PosMenu.prototype, …) and t-inherit of
 * pos_modern.Menu (the empty .ps-hook-* elements are the stable places to add things).
 */
export class PosMenu extends Component {
    static template = "pos_modern.Menu";
    static components = { PsCustomerPicker, Dropdown, DropdownItem, PsAppBar };
    static props = ["*"];

    setup() {
        this.focus = usePsFocus();
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.searchRef = useRef("search");
        this.billRef = useRef("billadd");
        usePinApp(APP_XMLID);
        const ctx = this.props.action?.context || {};
        this.state = useState({
            loading: true,
            data: null,
            category: "all",
            search: "",
            cart: [], // [{ key, id, qty, discount, note, extra, label }]
            billDiscount: 0,
            partner: false, // { id, name, phone }
            note: "",
            holdId: false,
            tableId: ctx.pos_modern_table_id || false,
            tableName: ctx.pos_modern_table_name || "",
            floorId: false,
            mode: "cart", // cart | pay
            printNext: false,
            payments: [], // [{ uid, method_id, amount, ref, phone }]
            pin: "",
            quote: null,
            quoteKey: "",
            editKey: false,
            openingCash: "",
            busy: false,
            done: null, // the order just paid
            error: "",
            queue: readQueue().length,
            online: true,
            extra: {}, // order-level values of shop addons
            layout: readPref(LAYOUT_KEY, "cart") === "bill" ? "bill" : "cart",
            showGrid: readPref(GRID_KEY, "1") === "1", // bill layout: product panel on the right
            billQuery: "",
            billActive: 0,
            mobTab: "menu", // phone: menu | order
            showExtras: false, // cart: bill discount and order note
            openOrders: [], // restaurants: held bills / open tables (strip above the menu)
            orderFilter: "all",
            billMethodId: false, // billing layout: chosen payment method
            received: "", // billing layout: money handed over ("" = the whole bill)
            showKeys: false, // keyboard shortcuts panel (F1)
            restMethodId: false, // what pays the part not received (Due by default)
            billRef: "", // TrxID of the chosen method (bKash, card…)
            restRef: "", // TrxID of the method paying the rest
            confirm: null, // payment waiting for the cashier's OK: { print }
            askConfirm: true, // every bill is reviewed and confirmed before it is saved
            tenders: {}, // billing layout: { [method id]: { amount, ref } } typed in the tender table
        });
        this.orderUuid = newUuid();
        this.quoteTimer = null;
        this.quoteSeq = 0;
        this.lastReceipt = null;
        this.configId = ctx.pos_modern_config_id || readShop();
        this.startHold = ctx.pos_modern_hold_id || false;
        useExternalListener(window, "keydown", (ev) => this.onGlobalKey(ev));
        useExternalListener(window, "online", () => this.syncQueue());
        onWillStart(async () => {
            await this.load();
            if (this.startHold) {
                const row = await this.orm.call("pos.modern.hold", "pos_modern_take", [[this.startHold]]);
                this.takeHold(row);
            }
        });
        onMounted(() => {
            this.ordersTimer = setInterval(() => this.loadOpenOrders(), 20000);
            this.queueTimer = setInterval(() => this.state.queue && this.syncQueue(), 30000);
            if (this.state.queue) {
                this.syncQueue();
            }
        });
        onWillUnmount(() => {
            clearInterval(this.ordersTimer);
            clearInterval(this.queueTimer);
            clearTimeout(this.quoteTimer);
        });
    }

    async load(configId = this.configId) {
        this.state.loading = !this.state.data;
        const data = await this.orm.call("pos.config", "pos_modern_menu", [configId || false]);
        this.configId = data.config_id;
        storeShop(data.config_id);
        this.state.data = data;
        this.state.online = true;
        this.state.loading = false;
        this.loadOpenOrders();
        const floors = data.floors || [];
        if (floors.length && !floors.some((f) => f.id === this.state.floorId)) {
            this.state.floorId = floors[0].id;
        }
        this.scheduleQuote();
    }

    // ------------------------------------------------------------------ helpers
    get features() {
        return this.state.data?.features || {};
    }
    money(v) {
        const id = this.state.data?.currency_id;
        return id ? formatCurrency(v || 0, id) : String(round2(v));
    }
    price(p) {
        return this.state.data.tax_included ? p.incl : p.excl;
    }
    get methods() {
        return this.state.data?.payment_methods || [];
    }
    method(id) {
        return this.methods.find((m) => m.id === id);
    }
    /** Odoo's "Customer Account" method: what is not paid now is kept as the customer's due. */
    get dueMethod() {
        return this.methods.find((m) => m.kind === "later");
    }
    methodLabel(m) {
        return m.kind === "later" ? _t("Due") : m.name;
    }
    methodIcon(m) {
        return m.icon || (m.is_cash ? "fa-money" : m.kind === "later" ? "fa-book" : "fa-credit-card");
    }

    // ------------------------------------------------------------------ catalog
    get categories() {
        return this.state.data?.categories || [];
    }
    /** Name of a product's first category (food tiles). */
    categoryName(p) {
        const id = p.categ_ids?.[0];
        return id ? this.categories.find((c) => c.id === id)?.name || "" : "";
    }
    /** One less of a product, from its tile. */
    tileDecrease(p) {
        const line = this.cartLines.find((l) => l.product.id === p.id && l.qty > 0);
        if (line) {
            this.decrease(line);
        }
    }

    // ------------------------------------------------------------------ open orders (restaurants)
    async loadOpenOrders() {
        if (!this.configId || !this.sessionOpen) {
            this.state.openOrders = [];
            return;
        }
        try {
            this.state.openOrders = await this.orm.silent.call("pos.config", "pos_modern_holds", [[this.configId]]);
        } catch {
            // offline: keep the last list
        }
    }
    get openOrderRows() {
        return this.state.openOrders.map((row) => {
            const extra = row.payload?.extra || {};
            const sent = extra.sent && Object.keys(extra.sent).length;
            const minutes = row.date ? Math.max(0, Math.round((Date.now() - new Date(row.date.replace(" ", "T") + "Z").getTime()) / 60000)) : 0;
            const status = extra.bill_requested ? "bill" : sent ? "kitchen" : "waiting";
            return {
                id: row.id,
                row,
                name: row.label || row.name,
                table: row.table_name || "",
                items: row.items || 0,
                total: row.total || 0,
                type: extra.order_type || (row.table_name ? "dine_in" : "takeaway"),
                age: minutes < 1 ? _t("just now") : minutes < 60 ? _t("%s min", minutes) : _t("%s h", Math.floor(minutes / 60)),
                status,
                statusLabel: { bill: _t("Bill asked"), kitchen: _t("In kitchen"), waiting: _t("Not sent") }[status],
            };
        });
    }
    /** Open orders strip: always for food shops, for the others as soon as a bill is held. */
    get showOpenOrders() {
        return this.sessionOpen && this.state.mode !== "pay" && (this.isFood || this.state.openOrders.length > 0);
    }
    get openOrders() {
        const rows = this.openOrderRows;
        return this.state.orderFilter === "all" ? rows : rows.filter((o) => o.type === this.state.orderFilter);
    }
    get openOrderFilters() {
        const rows = this.openOrderRows;
        const count = (type) => rows.filter((o) => o.type === type).length;
        return [
            { key: "all", label: _t("All"), count: rows.length },
            { key: "dine_in", label: _t("Dine-in"), count: count("dine_in") },
            { key: "takeaway", label: _t("Takeaway"), count: count("takeaway") },
            { key: "delivery", label: _t("Delivery"), count: count("delivery") },
        ];
    }
    /** Carry on with an open order: the bill on screen is held first. */
    async resumeOrder(row) {
        if (row.id === this.state.holdId) {
            return;
        }
        if (this.state.cart.length) {
            await this.holdBill();
        }
        this.takeHold(row);
    }

    // ------------------------------------------------------------------ quick payment
    /** Restaurants: one tap on a payment method opens the payment with the whole amount on it. */
    quickPay(m) {
        this.pickBillMethod(m);
    }
    /** Billing layout: the method picked on the right (cash by default). */
    get billMethod() {
        return this.method(this.state.billMethodId) || this.methods.find((m) => m.is_cash) || this.methods[0] || {};
    }
    get billIsDue() {
        return this.billMethod.kind === "later";
    }
    get billReceivedSet() {
        return this.state.received !== "" && this.state.received !== null && this.state.received !== undefined;
    }
    get billReceived() {
        return Number(this.state.received) || 0;
    }
    /** Paid now with the chosen method: what was received (nothing typed = the whole bill). */
    get billPaidNow() {
        if (this.isRefund) {
            return this.payable;
        }
        if (this.billIsDue) {
            return 0;
        }
        if (!this.billReceivedSet) {
            return this.payable;
        }
        // only cash gives change: card / mobile money never take more than the bill
        return this.billMethod.is_cash ? this.billReceived : Math.min(this.billReceived, this.payable);
    }
    get billChange() {
        return this.billMethod.is_cash && !this.isRefund ? Math.max(0, round2(this.billPaidNow - this.payable)) : 0;
    }
    /** Not paid now: kept as the customer's due (partial or the whole bill). */
    get billDue() {
        return this.isRefund ? 0 : Math.max(0, round2(this.payable - this.billPaidNow));
    }
    /** What pays the part not received: the cashier's pick, else Due (customer account). */
    get restMethod() {
        const m = this.method(this.state.restMethodId);
        return m && m.id !== this.billMethod.id ? m : this.dueMethod && this.dueMethod.id !== this.billMethod.id ? this.dueMethod : null;
    }
    /** Methods that can pay the rest (all but the one already chosen). */
    get restMethods() {
        return this.methods.filter((m) => m.id !== this.billMethod.id);
    }
    get billRestIsDue() {
        return !!this.billDue && (this.billIsDue || this.restMethod?.kind === "later");
    }
    /** Why the bill cannot be paid as typed ("" when it can). */
    get billDueProblem() {
        if (!this.billDue) {
            return "";
        }
        const rest = this.billIsDue ? this.dueMethod : this.restMethod;
        if (!rest) {
            return this.dueMethod
                ? _t("Pick how the rest (%s) is paid.", this.money(this.billDue))
                : _t("%s is not paid: take the whole amount, or add Odoo's \"Customer Account\" method to keep dues.", this.money(this.billDue));
        }
        if (rest.kind === "later" && !this.state.partner) {
            return _t("Choose the customer to keep %s as due.", this.money(this.billDue));
        }
        return "";
    }
    // ------------------------------------------------------------------ tender table (billing layout)
    // Like a supermarket till: one row per card / mobile / bank / due method with its amount
    // and reference, then "Cash receive" for the rest; the change is worked out from the cash.
    get tenderMode() {
        return this.state.layout === "bill" && !this.isRefund;
    }
    get cashMethod() {
        return this.methods.find((m) => m.is_cash);
    }
    /** Every method but cash (cash is the "Cash receive" line under the table). */
    get tenderRows() {
        return this.methods.filter((m) => !m.is_cash);
    }
    tenderOf(m) {
        return this.state.tenders[m.id] || { amount: "", ref: "" };
    }
    tenderAmount(m) {
        return Number(this.tenderOf(m).amount) || 0;
    }
    setTender(m, field, value) {
        this.state.tenders = { ...this.state.tenders, [m.id]: { ...this.tenderOf(m), [field]: value } };
        this.state.error = "";
    }
    /** Tap a method's name: the rest of the bill goes on it. */
    fillTender(m) {
        const others = round2(this.tenderOthers - this.tenderAmount(m));
        const rest = Math.max(0, round2(this.payable - others));
        this.setTender(m, "amount", rest ? String(rest) : "");
        this.state.received = "";
        setTimeout(() => document.querySelector(`.o_ps .ps-tt-row[data-method="${m.id}"] .ps-tt-amount`)?.select?.(), 30);
    }
    get tenderOthers() {
        return round2(this.tenderRows.reduce((s, m) => s + this.tenderAmount(m), 0));
    }
    /** What is left for cash once the other rows are counted. */
    get cashNeed() {
        return this.cashMethod ? Math.max(0, round2(this.payable - this.tenderOthers)) : 0;
    }
    /** Cash handed over: what was typed, else exactly what is left. */
    get cashReceived() {
        if (!this.cashMethod) {
            return 0;
        }
        return this.billReceivedSet ? this.billReceived : this.cashNeed;
    }
    get tenderChange() {
        return Math.max(0, round2(this.cashReceived - this.cashNeed));
    }
    get tenderShort() {
        return Math.max(0, round2(this.payable - this.tenderOthers - this.cashReceived));
    }
    get tenderDue() {
        return this.dueMethod ? this.tenderAmount(this.dueMethod) : 0;
    }
    /** Why the tender table cannot be saved as typed ("" when it can). */
    get tenderProblem() {
        if (this.tenderOthers > this.payable + 0.004) {
            return _t("Card / mobile amounts (%s) are more than the bill.", this.money(this.tenderOthers));
        }
        if (this.tenderShort > 0.004) {
            return _t("%s still unpaid: type it in a row or in Cash receive.", this.money(this.tenderShort));
        }
        if (this.tenderDue > 0.004 && !this.state.partner) {
            return _t("Choose the customer to keep %s as due.", this.money(this.tenderDue));
        }
        return "";
    }
    tenderPayments() {
        const payments = [];
        for (const m of this.tenderRows) {
            const amount = this.tenderAmount(m);
            if (amount > 0.004) {
                payments.push({ ...this.tender(m, amount), ref: m.kind === "later" ? "" : this.tenderOf(m).ref || "" });
            }
        }
        if (this.cashMethod && this.cashReceived > 0.004) {
            payments.push({ ...this.tender(this.cashMethod, this.cashReceived), ref: "" });
        }
        return payments;
    }
    /** Review step: the change and the due, whichever layout took the payment. */
    get confirmChange() {
        return this.tenderMode ? this.tenderChange : this.billChange;
    }
    get confirmDue() {
        if (this.tenderMode) {
            return this.tenderDue;
        }
        return this.billDue && this.billRestIsDue ? this.billDue : 0;
    }
    setReceived(value) {
        this.state.received = value === "" || value === null ? "" : String(value);
    }
    pickBillMethod(m) {
        if (!m) {
            return;
        }
        this.state.billMethodId = m.id;
        this.state.billRef = "";
        this.state.error = "";
        if (m.kind === "later") {
            this.state.received = "";
        }
        if (this.state.restMethodId === m.id) {
            this.state.restMethodId = false;
        }
    }
    pickRestMethod(m) {
        this.state.restMethodId = m.id;
        this.state.restRef = "";
        this.state.error = "";
    }
    focusCustomer() {
        setTimeout(() => document.querySelector(".o_ps .ps-cust input")?.focus(), 30);
    }
    focusReceived() {
        setTimeout(() => {
            const input = document.querySelector(".o_ps .ps-bp-received input, .o_ps .ps-bp-ref input");
            input?.focus();
            input?.select?.();
        }, 30);
    }
    /** The tenders of the one-page payment: what was received + the rest (due or a 2nd method). */
    billPayments() {
        if (this.tenderMode) {
            return this.tenderPayments();
        }
        const payments = [];
        const m = this.billMethod;
        const now = round2(this.billPaidNow);
        if (!this.billIsDue && Math.abs(now) >= 0.005) {
            payments.push({ ...this.tender(m, now), ref: this.state.billRef || "" });
        }
        if (this.billDue) {
            const rest = this.billIsDue ? this.dueMethod : this.restMethod;
            payments.push({ ...this.tender(rest, this.billDue), ref: rest.kind === "later" ? "" : this.state.restRef || "" });
        }
        return payments;
    }
    /** Pay & print / Pay without printing: same page, the receipt prints, a new bill is ready. */
    async billPay(print = true) {
        if (!this.cartLines.length || this.state.busy || !this.sessionOpen) {
            return;
        }
        await this.fetchQuote();
        if (!this.billMethod.id || !this.cartLines.length || this.state.confirm) {
            return;
        }
        if (this.tenderMode && this.tenderProblem) {
            this.state.error = this.tenderProblem;
            return;
        }
        if (!this.tenderMode && this.billDueProblem) {
            // the hint above the button says what is missing
            if (this.dueMethod && !this.state.partner && this.billRestIsDue) {
                this.focusCustomer();
            }
            return;
        }
        this.state.payments = this.billPayments();
        const error = this.checkTenders();
        if (error) {
            this.state.error = error;
            this.focusReceived();
            return;
        }
        this.state.error = "";
        // always the review step: the bill is saved (and printed) only once it is confirmed
        this.state.confirm = { print };
        document.activeElement?.blur?.();
    }
    async saveBill(print) {
        if (this.saving) {
            return;
        }
        this.saving = true;
        this.state.confirm = null;
        this.state.printNext = print;
        try {
            await this.validate();
        } finally {
            this.saving = false;
        }
    }
    /** Enter in Received / TrxID: pay & print (the confirm step handles its own Enter). */
    onPayFieldKey(ev) {
        if (ev.key === "Enter" && !this.state.confirm) {
            ev.preventDefault();
            ev.stopPropagation();
            this.billPay(true);
        }
    }
    cancelConfirm() {
        this.state.confirm = null;
        this.state.payments = [];
        this.focusReceived();
    }
    /** Kept for shop addons: every bill is confirmed now, the review step cannot be turned off. */
    toggleAskConfirm() {
        this.state.askConfirm = true;
        storePref(CONFIRM_KEY, "1");
    }
    /** Confirm screen: the tenders with their method. */
    get confirmRows() {
        return this.state.payments.map((p) => ({ ...p, m: this.method(p.method_id) || {} }));
    }

    /** Products of a category (for the count on its chip). */
    categoryCount(c) {
        return (this.state.data?.products || []).filter((p) => p.categ_ids.includes(c.id)).length;
    }
    /**
     * Kind of shop, for the layout of the counter: the shop's Business type (pos_ui_pro)
     * if set, otherwise guessed from the shop addons switched on for this shop.
     */
    get business() {
        const f = this.features;
        const restaurant = f.rb || this.state.data?.restaurant;
        if (f.business && (!restaurant || FOOD_BUSINESS.includes(f.business))) {
            return f.business;
        }
        if (restaurant) {
            return "restaurant"; // table service: food layout whatever the default type says
        }
        if (f.pharmacy) {
            return "pharmacy";
        }
        if (f.clothes) {
            return "fashion";
        }
        if (f.bakery) {
            return "bakery";
        }
        return "retail";
    }
    get isFood() {
        return FOOD_BUSINESS.includes(this.business);
    }
    get products() {
        const all = this.state.data?.products || [];
        const q = this.state.search.trim().toLowerCase();
        return all.filter((p) => {
            if (this.state.category !== "all" && !p.categ_ids.includes(this.state.category)) {
                return false;
            }
            return !q || this.matches(p, q);
        });
    }
    /** Search hay of a product (shop addons add generic names, Bangla names…). */
    matches(p, q) {
        return (
            p.name.toLowerCase().includes(q) ||
            (p.code || "").toLowerCase().includes(q) ||
            p.barcode === q ||
            (p.search_extra || "").toLowerCase().includes(q)
        );
    }
    productImage(p) {
        return `/web/image/product.product/${p.id}/image_256`;
    }
    categoryImage(c) {
        return `/web/image/pos.category/${c.id}/image_128`;
    }
    initials(name) {
        const words = String(name || "?").replace(/\[[^\]]*\]/g, "").trim().split(/\s+/);
        return ((words[0] || "?")[0] + (words.length > 1 ? words[1][0] : "")).toUpperCase();
    }
    tone(id) {
        return ["blue", "teal", "violet", "amber", "rose", "sky"][(id || 0) % 6];
    }
    stockState(p) {
        if (!this.features.show_stock || p.stock === undefined) {
            return "";
        }
        if (p.stock <= 0) {
            return "out";
        }
        return p.stock <= (this.features.low_stock || 0) ? "low" : "ok";
    }
    stockLabel(p) {
        const q = Math.round((p.stock || 0) * 100) / 100;
        return p.stock <= 0 ? _t("Out of stock") : `${q} ${p.uom || ""}`.trim();
    }
    setCategory(id) {
        this.state.category = id;
    }

    // ------------------------------------------------------------------ layout: cart | bill
    setLayout(layout) {
        this.state.layout = layout === "bill" ? "bill" : "cart";
        storePref(LAYOUT_KEY, this.state.layout);
        if (this.state.layout === "bill") {
            setTimeout(() => this.billRef.el?.focus(), 50);
        }
    }
    toggleGrid() {
        this.state.showGrid = !this.state.showGrid;
        storePref(GRID_KEY, this.state.showGrid ? "1" : "0");
    }
    /** Bill add row: best matches for what was typed or scanned. */
    get billResults() {
        const q = this.state.billQuery.trim().toLowerCase();
        if (!q) {
            return [];
        }
        const all = this.state.data?.products || [];
        const exact = all.filter((p) => p.barcode === q || (p.code || "").toLowerCase() === q);
        const rest = all.filter((p) => !exact.includes(p) && this.matches(p, q));
        return [...exact, ...rest].slice(0, 8);
    }
    /** Scan box suggestions: the typed text split so the match can be highlighted. */
    hlParts(text) {
        const t = String(text || "");
        const q = this.state.billQuery.trim();
        const i = q ? t.toLowerCase().indexOf(q.toLowerCase()) : -1;
        if (i < 0) {
            return [{ t, on: false }];
        }
        return [
            { t: t.slice(0, i), on: false },
            { t: t.slice(i, i + q.length), on: true },
            { t: t.slice(i + q.length), on: false },
        ].filter((part) => part.t);
    }
    /** Billing design "Exit": an open bill is held first, then the shops page opens. */
    async exitCounter() {
        if (this.state.busy) {
            return;
        }
        if (this.state.cart.length) {
            await this.holdBill();
        }
        return this.action.doAction("pos_modern.action_shops");
    }
    billAdd(p) {
        if (p) {
            this.onProduct(p);
        }
        this.state.billQuery = "";
        this.state.billActive = 0;
        this.billRef.el?.focus();
    }
    async onBillKey(ev) {
        const rows = this.billResults;
        if (ev.key === "ArrowDown") {
            ev.preventDefault();
            this.state.billActive = Math.min(this.state.billActive + 1, Math.max(rows.length - 1, 0));
        } else if (ev.key === "ArrowUp") {
            ev.preventDefault();
            this.state.billActive = Math.max(this.state.billActive - 1, 0);
        } else if (ev.key === "Escape") {
            this.state.billQuery = "";
        } else if (ev.key === "Enter") {
            ev.preventDefault();
            const q = this.state.billQuery.trim();
            if (!q) {
                return;
            }
            if (this.handleScan(q)) {
                this.state.billQuery = "";
                return;
            }
            if (rows.length) {
                this.billAdd(rows[this.state.billActive] || rows[0]);
            } else {
                await this.searchServer(q);
                this.state.billQuery = "";
            }
        }
    }
    async onSearchKey(ev) {
        if (ev.key !== "Enter") {
            return;
        }
        const q = this.state.search.trim();
        if (!q) {
            return;
        }
        if (this.handleScan(q)) {
            this.state.search = "";
            return;
        }
        const hit = (this.state.data?.products || []).find((p) => p.barcode && p.barcode === q);
        if (hit) {
            this.onProduct(hit);
            this.state.search = "";
        } else if (this.products.length === 1) {
            this.onProduct(this.products[0]);
            this.state.search = "";
        } else if (!this.products.length) {
            await this.searchServer(q);
        }
    }
    /** Shop addons read special barcodes here (weight / price barcodes, loyalty cards…). */
    handleScan(code) {
        return false;
    }
    async searchServer(q) {
        const rows = await this.orm.call("pos.config", "pos_modern_search_products", [[this.configId], q]);
        const known = new Set(this.state.data.products.map((p) => p.id));
        const fresh = rows.filter((r) => !known.has(r.id));
        this.state.data.products.push(...fresh);
        if (rows.length === 1) {
            this.onProduct(rows[0]);
            this.state.search = "";
        } else if (!rows.length) {
            this.notification.add(_t("No product found for “%s”", q), { type: "warning" });
        }
    }

    // ------------------------------------------------------------------ cart
    get byId() {
        return Object.fromEntries((this.state.data?.products || []).map((p) => [p.id, p]));
    }
    get cartLines() {
        const map = this.byId;
        const quoted = this.quoteFresh ? Object.fromEntries(this.state.quote.lines.map((l) => [l.key, l])) : {};
        return this.state.cart
            .map((line) => ({ ...line, product: map[line.id], quoted: quoted[line.key] }))
            .filter((line) => line.product);
    }
    /** Lines the server added (free items of an offer…). */
    get extraLines() {
        if (!this.quoteFresh) {
            return [];
        }
        const keys = new Set(this.state.cart.map((l) => l.key));
        return this.state.quote.lines.filter((l) => !keys.has(l.key));
    }
    qtyOf(p) {
        return this.state.cart.filter((l) => l.id === p.id).reduce((s, l) => s + l.qty, 0);
    }
    /** Click on a product card. Shop addons ask for a unit / lot / weight first. */
    onProduct(p) {
        if (this.features.block_no_stock && p.storable && p.stock !== undefined && p.stock - this.qtyOf(p) <= 0) {
            this.notification.add(_t("%s is out of stock.", p.name), { type: "warning" });
            return;
        }
        if (p.ask_qty) {
            this.dialog.add(PsQtyDialog, {
                title: p.name,
                unit: p.uom || "",
                price: this.price(p),
                money: (v) => this.money(v),
                onOk: (qty) => this.withModifiers(p, { qty }),
            });
            return;
        }
        this.withModifiers(p, {});
    }
    /** Ask the product's modifiers (extras / choices) when it has some, then add it. */
    withModifiers(p, opts) {
        const all = this.features.modifiers || [];
        const mods = (p.modifiers || []).map((id) => all.find((m) => m.id === id)).filter(Boolean);
        if (!mods.length) {
            return this.addProduct(p, opts);
        }
        this.dialog.add(PsModifierDialog, {
            product: p,
            modifiers: mods,
            money: (v) => this.money(v),
            onOk: (picked) => {
                if (!picked.length) {
                    return this.addProduct(p, opts);
                }
                const ids = picked.map((m) => m.id).sort((a, b) => a - b);
                this.addProduct(p, {
                    ...opts,
                    key: `${p.id}-m${ids.join(".")}`,
                    extra: { ...(opts.extra || {}), modifiers: ids },
                    label: picked.map((m) => m.name).join(", "),
                });
            },
        });
    }
    addProduct(p, opts = {}) {
        if (this.state.done) {
            this.state.done = null;
        }
        if (this.state.mode === "pay") {
            this.state.mode = "cart";
        }
        const key = opts.key || String(p.id);
        const qty = opts.qty || 1;
        const line = this.state.cart.find((l) => l.key === key);
        if (line && !opts.separate) {
            line.qty = round2(line.qty + qty);
        } else {
            this.state.cart.push({
                key: opts.separate ? `${key}-${Date.now()}` : key,
                id: p.id,
                qty,
                discount: opts.discount || 0,
                note: opts.note || "",
                extra: opts.extra || {},
                label: opts.label || "",
            });
        }
        this.state.error = "";
        this.cartChanged();
    }
    findLine(line) {
        return this.state.cart.find((x) => x.key === line.key);
    }
    increase(line) {
        const l = this.findLine(line);
        if (l) {
            l.qty = round2(l.qty + 1);
            this.cartChanged();
        }
    }
    decrease(line) {
        const l = this.findLine(line);
        if (!l) {
            return;
        }
        l.qty = round2(l.qty - 1);
        if (l.qty <= 0) {
            this.removeLine(line);
            return;
        }
        this.cartChanged();
    }
    removeLine(line) {
        this.state.cart = this.state.cart.filter((x) => x.key !== line.key);
        if (this.state.editKey === line.key) {
            this.state.editKey = false;
        }
        this.cartChanged();
    }
    setQty(line, value) {
        const l = this.findLine(line);
        const qty = round2(Number(String(value).replace(",", ".")));
        if (!l || !(qty >= 0)) {
            return;
        }
        if (qty === 0) {
            this.removeLine(line);
            return;
        }
        l.qty = qty;
        this.cartChanged();
    }
    setLineDiscount(line, value) {
        const l = this.findLine(line);
        if (l) {
            l.discount = Math.max(0, Math.min(100, Number(value) || 0));
            this.cartChanged();
        }
    }
    setLineNote(line, value) {
        const l = this.findLine(line);
        if (l) {
            l.note = value;
        }
    }
    toggleEdit(line) {
        this.state.editKey = this.state.editKey === line.key ? false : line.key;
    }
    setBillDiscount(value) {
        this.state.billDiscount = Math.max(0, Math.min(100, Number(value) || 0));
        this.cartChanged();
    }
    clearCart() {
        Object.assign(this.state, {
            cart: [],
            error: "",
            billDiscount: 0,
            holdId: false,
            note: "",
            pin: "",
            mode: "cart",
            payments: [],
            tenders: {},
            editKey: false,
            extra: {},
        });
        this.orderUuid = newUuid();
        this.cartChanged();
    }
    /** Unit price of a cart line: the price typed by a manager, else the product's. */
    linePrice(line) {
        return line.price !== undefined && line.price !== null && line.price !== "" ? Number(line.price) : this.price(line.product);
    }
    /** Typed price / list price (1 when not changed), for the local totals. */
    priceFactor(l, p) {
        const base = p && this.price(p);
        return l.price !== undefined && l.price !== null && l.price !== "" && base ? Number(l.price) / base : 1;
    }
    priceInput(l) {
        return l.price === undefined || l.price === null ? "" : l.price;
    }
    /** Payment screen: amount put on the customer's account. */
    get dueTendered() {
        const dm = this.dueMethod;
        return dm ? round2(this.state.payments.filter((p) => p.method_id === dm.id).reduce((a, p) => a + (Number(p.amount) || 0), 0)) : 0;
    }
    setLinePrice(line, value) {
        const l = this.findLine(line);
        if (!l) {
            return;
        }
        l.price = value === "" || value === null ? undefined : Math.max(0, round2(Number(value) || 0));
        this.cartChanged();
    }
    lineTotal(line) {
        if (line.quoted) {
            return line.quoted.total;
        }
        return this.linePrice(line) * line.qty * (1 - (line.discount || 0) / 100) * (1 - this.state.billDiscount / 100);
    }
    lineGross(line) {
        return line.quoted ? line.quoted.gross : this.linePrice(line) * line.qty;
    }

    // ------------------------------------------------------------------ totals (server quote)
    get cartKey() {
        return JSON.stringify([
            this.state.cart.map((l) => [l.key, l.id, l.qty, l.discount, l.extra, l.price ?? null]),
            this.state.billDiscount,
            this.state.partner?.id || false,
            this.state.extra,
        ]);
    }
    get quoteFresh() {
        return Boolean(this.state.quote) && this.state.quoteKey === this.cartKey;
    }
    cartChanged() {
        this.scheduleQuote();
    }
    scheduleQuote() {
        clearTimeout(this.quoteTimer);
        if (!this.state.cart.length || !this.configId) {
            this.state.quote = null;
            return;
        }
        this.quoteTimer = setTimeout(() => this.fetchQuote(), 200);
    }
    async fetchQuote() {
        const key = this.cartKey;
        const seq = ++this.quoteSeq;
        try {
            const quote = await this.orm.silent.call("pos.config", "pos_modern_quote", [[this.configId], this.buildPayload()]);
            if (seq === this.quoteSeq) {
                this.state.quote = quote;
                this.state.quoteKey = key;
                this.state.online = true;
            }
        } catch (error) {
            if (isConnectionError(error)) {
                this.state.online = false;
            } else if (seq === this.quoteSeq) {
                this.state.error = error?.data?.message || error?.message || String(error);
            }
        }
    }
    get localTotal() {
        return this.state.cart.reduce((s, l) => {
            const p = this.byId[l.id];
            return p ? s + p.incl * this.priceFactor(l, p) * l.qty * (1 - (l.discount || 0) / 100) * (1 - this.state.billDiscount / 100) : s;
        }, 0);
    }
    get localUntaxed() {
        return this.state.cart.reduce((s, l) => {
            const p = this.byId[l.id];
            return p ? s + p.excl * this.priceFactor(l, p) * l.qty * (1 - (l.discount || 0) / 100) * (1 - this.state.billDiscount / 100) : s;
        }, 0);
    }
    get subtotal() {
        return this.quoteFresh ? this.state.quote.untaxed : this.localUntaxed;
    }
    get tax() {
        return this.quoteFresh ? this.state.quote.tax : this.localTotal - this.localUntaxed;
    }
    get total() {
        return this.quoteFresh ? this.state.quote.total : this.localTotal;
    }
    get discountAmount() {
        return this.quoteFresh ? this.state.quote.discount : 0;
    }
    get productDiscount() {
        return this.state.cart.reduce((s, l) => {
            const p = this.byId[l.id];
            return p ? s + p.excl * l.qty * ((l.discount || 0) / 100) : s;
        }, 0);
    }
    get extraDiscount() {
        return this.state.cart.reduce((s, l) => {
            const p = this.byId[l.id];
            return p ? s + p.excl * l.qty * (1 - (l.discount || 0) / 100) * ((this.state.billDiscount || 0) / 100) : s;
        }, 0);
    }
    get grossSubtotal() {
        return this.subtotal + this.productDiscount + this.extraDiscount;
    }
    get payable() {
        if (this.quoteFresh) {
            return this.state.quote.payable;
        }
        const r = this.features.rounding;
        return r ? Math.round(this.localTotal / r) * r : round2(this.localTotal);
    }
    get rounding() {
        return round2(this.payable - this.total);
    }
    get itemCount() {
        return round2(this.state.cart.reduce((s, l) => s + l.qty, 0));
    }
    get needsPin() {
        if (this.quoteFresh) {
            return this.state.quote.needs_pin;
        }
        const limit = this.features.discount_limit ?? 100;
        const max = Math.max(this.state.billDiscount, ...this.state.cart.map((l) => l.discount || 0));
        return limit < 100 && max > limit && !this.features.is_manager;
    }

    // ------------------------------------------------------------------ payload
    /** What the server prices and saves. Shop addons add keys (patch and call super). */
    buildPayload() {
        return {
            uuid: this.orderUuid,
            lines: this.state.cart.map((l) => ({
                key: l.key,
                product_id: l.id,
                qty: l.qty,
                discount: l.discount || 0,
                note: l.note || "",
                extra: l.extra || {},
                price: l.price ?? null,
            })),
            bill_discount: this.state.billDiscount || 0,
            partner_id: this.state.partner?.id || false,
            table_id: this.state.tableId || false,
            table_name: this.state.tableName || "",
            note: this.state.note || "",
            hold_id: this.state.holdId || false,
            extra: this.state.extra || {},
        };
    }

    // ------------------------------------------------------------------ session
    get session() {
        return this.state.data?.session;
    }
    get sessionOpen() {
        return this.session && this.session.state === "opened";
    }
    get sessionClosing() {
        return this.session && ["closing_control"].includes(this.session.state);
    }
    async openSession() {
        this.state.busy = true;
        try {
            await this.orm.call("pos.config", "pos_modern_open_session", [[this.configId], Number(this.state.openingCash) || 0, ""]);
            await this.load();
        } finally {
            this.state.busy = false;
        }
    }
    onShop(ev) {
        const id = Number(ev.target.value) || false;
        this.clearCart();
        this.state.done = null;
        this.state.category = "all";
        this.state.search = "";
        this.state.partner = false;
        return this.load(id);
    }
    dayEnd() {
        if (!this.session) {
            return;
        }
        this.dialog.add(PsDayEndDialog, {
            configId: this.configId,
            sessionId: this.session.id,
            onClosed: () => this.load(),
        });
    }
    openExpense() {
        if (!this.session) {
            this.notification.add(_t("Open the shop first: expenses are paid from the drawer."), { type: "warning" });
            return;
        }
        this.dialog.add(PsExpenseDialog, {
            configId: this.configId,
            currencyId: this.state.data.currency_id,
            onSaved: () => this.load(),
        });
    }
    openCashIn() {
        if (!this.sessionOpen) {
            this.notification.add(_t("Open the shop first: cash goes into this session's drawer."), { type: "warning" });
            return;
        }
        this.dialog.add(PsExpenseDialog, {
            configId: this.configId,
            currencyId: this.state.data.currency_id,
            kind: "in",
            onSaved: () => this.load(),
        });
    }
    reprintLast() {
        if (this.lastReceipt) {
            this.printReceipt();
        } else {
            this.notification.add(_t("No receipt yet in this browser: open the order in Orders to print it again."), { type: "info" });
        }
    }
    openStockTool(mode) {
        this.dialog.add(PsStockToolDialog, {
            configId: this.configId,
            mode,
            onSaved: () => this.load(),
        });
    }

    // ------------------------------------------------------------------ customer
    setPartner(value) {
        this.state.partner = value || false;
        this.cartChanged();
    }

    // ------------------------------------------------------------------ hold bills
    async holdBill() {
        if (!this.state.cart.length || this.state.busy) {
            return;
        }
        const label = this.state.partner?.name || this.state.tableName || "";
        const row = await this.orm.call("pos.config", "pos_modern_hold", [[this.configId], this.buildPayload(), label]);
        this.notification.add(_t("Bill held: %s", row.name), { type: "info" });
        this.loadOpenOrders();
        this.state.data.held_count = (this.state.data.held_count || 0) + (this.state.holdId ? 0 : 1);
        this.clearCart();
        this.state.partner = false;
        this.clearTable();
    }
    openHeld() {
        this.dialog.add(PsHeldDialog, {
            configId: this.configId,
            currencyId: this.state.data.currency_id,
            onTake: async (row) => {
                if (this.state.cart.length && this.state.holdId !== row.id) {
                    await this.holdBill();
                }
                this.takeHold(row);
            },
        });
    }
    takeHold(row) {
        const p = row.payload || {};
        const known = this.byId;
        this.state.cart = (p.lines || [])
            .filter((l) => known[l.product_id])
            .map((l) => ({
                key: l.key || String(l.product_id),
                id: l.product_id,
                qty: l.qty,
                discount: l.discount || 0,
                note: l.note || "",
                extra: l.extra || {},
                label: l.label || "",
                price: l.price ?? undefined,
            }));
        Object.assign(this.state, {
            billDiscount: p.bill_discount || 0,
            partner: row.partner ? { id: row.partner[0], name: row.partner[1] } : false,
            note: p.note || "",
            holdId: row.id,
            tableId: p.table_id || row.table_id || false,
            tableName: p.table_name || row.table_name || "",
            extra: p.extra || {},
            done: null,
            mode: "cart",
            mobTab: "order",
        });
        this.orderUuid = p.uuid || newUuid();
        this.cartChanged();
    }

    // ------------------------------------------------------------------ payment
    /** Kept for shop addons: the payment is on the same page now, so this only focuses it. */
    enterPay() {
        this.state.mobTab = "order";
        this.focusReceived();
    }
    /** The former payment screen (multi-tender), still used by shop addons that call it. */
    enterPayScreen() {
        if (!this.cartLines.length || !this.sessionOpen) {
            return;
        }
        this.state.mode = "pay";
        this.state.mobTab = "order";
        this.state.error = "";
        // ready to type what the customer hands over
        setTimeout(() => {
            const input = document.querySelector(".o_ps .ps-tender-amount");
            input?.focus();
            input?.select();
        }, 60);
        if (!this.state.payments.length && Math.abs(this.payable) >= 0.005) {
            const m = this.methods.find((x) => x.is_cash) || this.methods[0];
            if (m) {
                this.state.payments.push(this.tender(m, this.payable));
            }
        }
    }
    backToCart() {
        this.state.mode = "cart";
        this.state.error = "";
        this.state.printNext = false;
    }
    tender(method, amount) {
        return { uid: newUuid(), method_id: method.id, amount: amount ? round2(amount) : "", ref: "", phone: "" };
    }
    /** Money given back (return / exchange worth more than the new items). */
    get isRefund() {
        return this.payable < 0;
    }
    /** The bill is covered: paid enough, or exactly the money to give back. */
    get settled() {
        if (this.payable < 0) {
            return Math.abs(this.paid - this.payable) < 0.005;
        }
        return this.paid >= this.payable - 0.004;
    }
    get paid() {
        return round2(this.state.payments.reduce((s, p) => s + (Number(p.amount) || 0), 0));
    }
    get remaining() {
        return round2(this.payable - this.paid);
    }
    get change() {
        return this.payable < 0 ? 0 : Math.max(0, round2(this.paid - this.payable));
    }
    addTender(method) {
        const left = this.remaining;
        if (this.payable < 0) {
            // money back: one line per method, the whole amount on the last one chosen
            this.state.payments = [this.tender(method, this.payable)];
            return;
        }
        const same = this.state.payments.find((p) => p.method_id === method.id && !p.ref);
        if (same && !method.needs_ref) {
            same.amount = round2((Number(same.amount) || 0) + Math.max(0, left));
            return;
        }
        // a single empty first line (default cash) is replaced by the chosen method
        if (this.state.payments.length === 1 && left <= 0 && !this.state.payments[0].ref) {
            this.state.payments = [this.tender(method, this.payable)];
            return;
        }
        this.state.payments.push(this.tender(method, Math.max(0, left)));
    }
    /** Payment screen: what is left goes on the customer's account (due). */
    keepDue() {
        const dm = this.dueMethod;
        const left = this.remaining;
        if (!dm || left <= 0) {
            return;
        }
        if (!this.state.partner) {
            this.state.error = _t("Choose the customer to keep %s as due.", this.money(left));
            this.focusCustomer();
            return;
        }
        const line = this.state.payments.find((p) => p.method_id === dm.id);
        if (line) {
            line.amount = round2((Number(line.amount) || 0) + left);
        } else {
            this.state.payments.push(this.tender(dm, left));
        }
        this.state.error = "";
    }
    /** Payment screen (shop addons): the same review step, then save and print (F9), or save only. */
    payNow(print = true) {
        if (this.state.busy || !this.cartLines.length) {
            return;
        }
        const error = this.checkTenders();
        if (error) {
            this.state.error = error;
            return;
        }
        this.state.error = "";
        this.state.confirm = { print };
        document.activeElement?.blur?.();
    }
    setTenderAmount(p, value) {
        p.amount = value;
        p.quick = false;
    }
    removeTender(p) {
        this.state.payments = this.state.payments.filter((x) => x.uid !== p.uid);
    }
    quickCash(note) {
        const cash = this.methods.find((m) => m.is_cash);
        if (!cash) {
            return;
        }
        let line = this.state.payments.find((p) => p.method_id === cash.id);
        if (!line) {
            line = this.tender(cash, 0);
            this.state.payments.push(line);
            line = this.state.payments.at(-1);
        }
        // tap 500 twice = 1000 given
        line.amount = line.quick ? round2((Number(line.amount) || 0) + note) : note;
        line.quick = true;
    }
    exactCash() {
        const cash = this.methods.find((m) => m.is_cash);
        if (!cash) {
            return;
        }
        const line = this.state.payments.find((p) => p.method_id === cash.id);
        const others = round2(this.paid - (line ? Number(line.amount) || 0 : 0));
        if (line) {
            line.amount = round2(this.payable - others);
            line.quick = false;
        } else {
            this.state.payments.push(this.tender(cash, this.payable - others));
        }
    }
    /** Shop addons check their own tender fields here (TrxID…); return an error text or "". */
    checkTenders() {
        const dm = this.dueMethod;
        if (dm && !this.state.partner && this.state.payments.some((p) => p.method_id === dm.id && Number(p.amount) > 0)) {
            return _t("Choose the customer: the unpaid part is kept as their due.");
        }
        for (const p of this.state.payments) {
            const m = this.method(p.method_id);
            if (m?.needs_ref && Number(p.amount) > 0 && !String(p.ref || "").trim()) {
                return _t("Type the transaction ID of %s.", m.name);
            }
        }
        return "";
    }
    async validate() {
        if (this.state.busy || !this.cartLines.length) {
            return;
        }
        await this.fetchQuote();
        if (!this.settled) {
            this.state.error = this.payable < 0
                ? _t("Give back exactly %s.", this.money(-this.payable))
                : this.dueMethod
                    ? _t("%s still due: take the rest, or keep it as the customer's due.", this.money(this.remaining))
                    : _t("%s still due.", this.money(this.remaining));
            return;
        }
        const tenderError = this.checkTenders();
        if (tenderError) {
            this.state.error = tenderError;
            return;
        }
        if (this.needsPin && !this.state.pin) {
            this.dialog.add(PsPinDialog, {
                configId: this.configId,
                onOk: (pin) => {
                    this.state.pin = pin;
                    this.validate();
                },
            });
            return;
        }
        const payload = {
            ...this.buildPayload(),
            pin: this.state.pin || "",
            payments: this.state.payments
                .filter((p) => Number(p.amount))
                .map((p) => ({ method_id: p.method_id, amount: Number(p.amount), ref: p.ref || "", phone: p.phone || "", extra: p.extra || {} })),
        };
        this.state.busy = true;
        this.state.error = "";
        try {
            const result = await this.orm.call("pos.config", "pos_modern_create_order", [[this.configId], payload]);
            this.orderPaid(result);
        } catch (error) {
            if (isConnectionError(error)) {
                this.orderOffline(payload);
            } else {
                throw error;
            }
        } finally {
            this.state.busy = false;
        }
    }
    orderPaid(result) {
        this.state.done = { ...result, change: result.receipt?.change ?? this.change };
        this.lastReceipt = result.receipt;
        if (this.state.data.session) {
            this.state.data.session.orders = (this.state.data.session.orders || 0) + 1;
        }
        if (this.state.holdId) {
            this.state.data.held_count = Math.max(0, (this.state.data.held_count || 1) - 1);
        }
        this.notification.add(_t("Order %s paid", result.name), { type: "success" });
        // the cashier chose in the review step: "Confirm & print" prints, "Confirm" does not
        if (this.state.printNext && result.receipt) {
            this.printReceipt(result.receipt);
        }
        this.state.printNext = false;
        this.resetPayment();
        this.resetAfterOrder();
        this.loadOpenOrders();
        this.focusSearch();
    }
    /** After a sale: back to cash, nothing typed. */
    resetPayment() {
        Object.assign(this.state, { received: "", billRef: "", restRef: "", restMethodId: false, billMethodId: false, mode: "cart", payments: [], tenders: {} });
    }
    orderOffline(payload) {
        const receipt = this.localReceipt(payload);
        this.state.queue = queueOrder(this.configId, payload, receipt);
        this.state.online = false;
        this.state.done = { name: receipt.ref, total: receipt.total, change: receipt.change, offline: true, receipt };
        this.lastReceipt = receipt;
        this.notification.add(_t("No connection: the order is kept and will be sent automatically."), { type: "warning" });
        if (this.state.printNext) {
            this.printReceipt(receipt);
        }
        this.state.printNext = false;
        this.resetPayment();
        this.resetAfterOrder();
    }
    resetAfterOrder() {
        const keepTable = false;
        this.clearCart();
        this.state.partner = false;
        if (!keepTable) {
            this.clearTable();
        }
    }
    /** Receipt built in the browser for an order kept offline. */
    localReceipt(payload) {
        const d = this.state.data;
        const lines = this.cartLines.map((l) => ({
            name: l.product.name,
            qty: l.qty,
            uom: l.product.uom || "",
            price_unit: this.linePrice(l),
            discount: l.discount,
            total: this.lineTotal(l),
            note: l.note,
            lots: [],
        }));
        return {
            ref: _t("OFFLINE-%s", payload.uuid.slice(0, 8).toUpperCase()),
            date: new Date().toLocaleString(),
            shop: d.config_name,
            cashier: d.user,
            customer: this.state.partner ? { name: this.state.partner.name, phone: this.state.partner.phone || "" } : false,
            company: d.company,
            header: d.receipt_header,
            footer: d.receipt_footer,
            ...(this.features.receipt || {}),
            width: this.features.receipt_width,
            normal_bill: !!this.features.normal_bill,
            currency_id: d.currency_id,
            lines,
            taxes: [],
            untaxed: this.subtotal,
            tax: this.tax,
            total: this.total,
            discount: this.discountAmount,
            paid: this.paid,
            change: this.change,
            payments: payload.payments.map((p) => ({ name: this.method(p.method_id)?.name || "", amount: p.amount, ref: p.ref })),
            note: payload.note,
            offline: true,
            extra: {},
        };
    }
    async syncQueue() {
        const res = await flushQueue(this.orm);
        this.state.queue = res.left;
        if (res.sent) {
            this.state.online = true;
            this.notification.add(_t("%s offline order(s) sent to the server.", res.sent), { type: "success" });
        }
    }
    printReceipt(receipt = this.lastReceipt) {
        if (receipt) {
            printReceipt(receipt);
        }
    }
    /** The last bill on screen, in the shop's design or the other one (Standard / Invoice). */
    previewReceipt(receipt = this.lastReceipt) {
        if (receipt) {
            this.dialog.add(PsBillPreview, { receipt });
        }
    }
    /** Kitchen ticket: what to cook, no prices. */
    printKOT() {
        if (!this.cartLines.length) {
            return;
        }
        printTemplate("pos_modern.KOT", {
            shop: this.state.data.config_name,
            order: this.orderNumber,
            table: this.state.tableName,
            note: this.state.note,
            now: new Date().toLocaleString(),
            lines: this.cartLines.map((l) => ({ qty: l.qty, name: l.product.name, note: l.note || "" })),
        }, "80");
    }
    /** Take the payment, then print the bill (receipt) once the order is saved. */
    billAndPrint() {
        return this.billPay(true);
    }
    newBill() {
        if (this.state.busy) {
            return;
        }
        this.newOrder();
        this.clearTable();
    }
    newOrder() {
        Object.assign(this.state, { done: null, error: "", mobTab: "menu" });
        this.clearCart();
        this.state.partner = false;
    }
    openOrder() {
        if (this.state.done?.id) {
            return this.action.doAction({
                type: "ir.actions.act_window",
                res_model: "pos.order",
                res_id: this.state.done.id,
                views: [[false, "form"]],
                target: "current",
            });
        }
    }
    clearTable() {
        this.state.tableId = false;
        this.state.tableName = "";
    }

    // ------------------------------------------------------------------ dining / table
    get floors() {
        return this.state.data?.floors || [];
    }
    get floor() {
        return this.floors.find((f) => f.id === this.state.floorId);
    }
    get floorTables() {
        return this.floor?.tables || [];
    }
    get orderNumber() {
        const session = this.state.data?.session;
        return session ? (session.orders || 0) + 1 : 0;
    }
    onFloor(ev) {
        const id = Number(ev.target.value) || false;
        this.state.floorId = id;
        const ids = new Set(this.floorTables.map((t) => t.id));
        if (this.state.tableId && !ids.has(this.state.tableId)) {
            this.clearTable();
        }
    }
    onTable(ev) {
        const id = Number(ev.target.value) || false;
        if (!id) {
            this.clearTable();
            return;
        }
        const table = this.floorTables.find((t) => t.id === id);
        this.state.tableId = id;
        this.state.tableName = table ? `${this.floor.name} · ${_t("Table")} ${table.number}` : "";
    }

    // ------------------------------------------------------------------ keyboard
    /** The same keys work in the Menu and the Billing design. */
    get shortcuts() {
        return [
            ["F1", _t("These shortcuts")],
            ["F2", _t("Search / scan")],
            ["F3", _t("Return / exchange")],
            ["F4", _t("Hold the bill")],
            ["F6", _t("Customer")],
            ["F7", _t("Held bills (drafts)")],
            ["F8", _t("Bill discount")],
            ["F9", _t("Review & pay (Enter confirms and prints)")],
            ["F10", _t("Reprint last receipt")],
            ["Alt+N", _t("New bill")],
            ["Alt+M / Alt+B", _t("Menu / Billing design")],
            ["Alt+1…9", _t("Payment method")],
            ["Alt+D", _t("Keep the rest as due")],
            ["Enter", _t("In Received: pay & print")],
            ["+ / −", _t("Quantity of the last item")],
            ["Del", _t("Remove the last item")],
            ["Esc", _t("Back / clear")],
        ];
    }
    focusSearch() {
        const el = this.state.layout === "bill" ? this.billRef.el : this.searchRef.el;
        el?.focus();
        el?.select?.();
    }
    focusDiscount() {
        if (this.state.layout === "bill") {
            document.querySelector(".o_ps .ps-bp-pct")?.focus();
            return;
        }
        this.state.showExtras = true;
        setTimeout(() => document.querySelector(".o_ps .ps-bill-discount input")?.focus(), 30);
    }
    /** F9: pay & print, from either design (the received amount decides change or due). */
    payKey() {
        if (this.state.confirm) {
            return this.saveBill(this.state.confirm.print);
        }
        if (this.state.mode === "pay") {
            return this.payNow(true);
        }
        return this.billPay(true);
    }
    pickMethodKey(n) {
        const m = this.methods[n - 1];
        if (!m) {
            return;
        }
        if (this.state.mode === "pay") {
            this.addTender(m);
        } else {
            this.pickBillMethod(m);
            this.focusReceived();
        }
    }
    lastLine() {
        return this.state.cart.filter((l) => !l.refund).at(-1);
    }
    onGlobalKey(ev) {
        if (!this.state.data?.config_id || document.querySelector(".modal.show, .o_dialog")) {
            return;
        }
        const typing = ev.target?.closest?.("input, textarea, select, [contenteditable]");
        const key = ev.key;
        let handler;
        // the confirm step owns the keyboard: Enter saves, Esc goes back
        if (this.state.confirm) {
            handler = { Enter: () => this.saveBill(this.state.confirm.print), F9: () => this.saveBill(this.state.confirm.print), Escape: () => this.cancelConfirm() }[key];
            if (handler || !typing) {
                ev.preventDefault();
                ev.stopPropagation();
                handler?.();
            }
            return;
        }
        if (ev.altKey && !ev.ctrlKey && !ev.metaKey) {
            const code = ev.code || "";
            if (/^Digit[1-9]$/.test(code)) {
                handler = () => this.pickMethodKey(Number(code.slice(5)));
            } else {
                handler = {
                    KeyN: () => this.newBill(),
                    KeyM: () => this.setLayout("cart"),
                    KeyB: () => this.setLayout("bill"),
                    KeyD: () => (this.state.mode === "pay" ? this.keepDue() : this.billDue && this.dueMethod ? this.pickRestMethod(this.dueMethod) : this.pickBillMethod(this.dueMethod)),
                }[code];
            }
        } else if (!ev.ctrlKey && !ev.metaKey) {
            handler = {
                F1: () => (this.state.showKeys = !this.state.showKeys),
                F2: () => this.focusSearch(),
                F3: () => this.openReturn(),
                F4: () => this.holdBill(),
                F6: () => this.focusCustomer(),
                F7: () => this.openHeld(),
                F8: () => this.focusDiscount(),
                F9: () => this.payKey(),
                F10: () => this.reprintLast(),
            }[key];
            if (!handler && key === "Escape") {
                if (this.state.showKeys) {
                    handler = () => (this.state.showKeys = false);
                } else if (this.state.mode === "pay") {
                    handler = () => this.backToCart();
                } else if (this.state.search) {
                    handler = () => (this.state.search = "");
                } else if (this.state.billQuery) {
                    handler = () => (this.state.billQuery = "");
                }
            }
            // keys on the last item, when not typing in a field
            if (!handler && !typing && this.state.mode !== "pay" && this.lastLine()) {
                const line = this.lastLine();
                handler = {
                    "+": () => this.increase(line),
                    "-": () => this.decrease(line),
                    Delete: () => this.removeLine(line),
                }[key];
            }
        }
        if (handler) {
            ev.preventDefault();
            ev.stopPropagation();
            handler();
        }
    }

    // ------------------------------------------------------------------ return / exchange
    openReturn() {
        this.dialog.add(PsReturnDialog, {
            configId: this.configId,
            currencyId: this.state.data.currency_id,
            onAdd: (order, rows) => this.takeBack(order, rows),
        });
    }
    takeBack(order, rows) {
        if (this.state.done) {
            this.state.done = null;
        }
        const known = new Set(this.state.data.products.map((p) => p.id));
        this.state.data.products.push(...(order.products || []).filter((p) => !known.has(p.id)));
        for (const { line, qty } of rows) {
            const key = `r${line.id}`;
            const existing = this.state.cart.find((l) => l.key === key);
            if (existing) {
                existing.qty = -Math.min(line.left, Math.abs(existing.qty) + qty);
            } else {
                this.state.cart.push({
                    key,
                    id: line.product_id,
                    qty: -qty,
                    discount: 0,
                    note: "",
                    extra: { refund_line_id: line.id },
                    label: _t("Return from %s", order.ref),
                    refund: true,
                });
            }
        }
        if (!this.state.partner && order.partner) {
            this.state.partner = order.partner;
        }
        this.state.mode = "cart";
        this.cartChanged();
        this.notification.add(_t("Items taken back. For an exchange, add the new items: the difference is paid or given back."), { type: "info" });
    }
    get hasReturn() {
        return this.state.cart.some((l) => l.qty < 0);
    }

    // ------------------------------------------------------------------ barcode labels
    openLabels() {
        const start = this.cartLines
            .filter((l) => l.qty > 0)
            .map((l) => ({ id: l.id, name: l.product.name, barcode: l.product.barcode, copies: Math.max(1, Math.round(l.qty)) }));
        this.dialog.add(PsLabelsDialog, {
            configId: this.configId,
            currencyId: this.state.data.currency_id,
            products: this.state.data.products,
            start,
            size: this.features.label_size || "50x30",
            shop: this.state.data.company?.name || "",
        });
    }

    // ------------------------------------------------------------------ header actions
    newProduct() {
        return openQuickDrawer(this.dialog, ProductDrawer, {}).then(() => this.load());
    }
    openSettings() {
        return this.orm.call("pos.config", "pos_modern_settings_action", [[this.configId]]).then((action) =>
            this.action.doAction(action, { onClose: () => this.load() })
        );
    }
    goTables() {
        return this.action.doAction("pos_modern.action_tables", {
            additionalContext: { pos_modern_config_id: this.configId },
        });
    }
    openRegister() {
        // Odoo's own register (full screen POS) for this shop
        return this.action.doAction({
            type: "ir.actions.act_url",
            url: `/pos/ui/${this.configId}`,
            target: "self",
        });
    }
}

registry.category("actions").add("pos_modern.menu", PosMenu);

/** Reserve a table: guest name, time and cover count (stored on a line-less hold). */
export class TablesReserveDialog extends Component {
    static template = "pos_modern.TablesReserve";
    static components = { Dialog };
    static props = { table: Object, onSave: Function, close: Function };

    setup() {
        const soon = new Date(Date.now() + 30 * 60000);
        const at = `${String(soon.getHours()).padStart(2, "0")}:${String(soon.getMinutes()).padStart(2, "0")}`;
        this.state = useState({ at, guests: 2, name: "" });
    }
    save() {
        this.props.onSave({
            at: this.state.at,
            guests: Number(this.state.guests) || 0,
            name: this.state.name.trim(),
        });
        this.props.close();
    }
}

/** Pick the items that move to the second bill of the table. */
export class TablesSplitDialog extends Component {
    static template = "pos_modern.TablesSplit";
    static components = { Dialog };
    static props = { detail: Object, money: Function, onSplit: Function, close: Function };

    setup() {
        this.state = useState({ keys: [] });
    }
    get items() {
        return this.props.detail?.items || [];
    }
    toggle(key) {
        this.state.keys = this.state.keys.includes(key)
            ? this.state.keys.filter((k) => k !== key)
            : [...this.state.keys, key];
    }
    get selectedTotal() {
        return this.items.filter((l) => this.state.keys.includes(l.key)).reduce((s, l) => s + (l.total || 0), 0);
    }
    get canSplit() {
        return this.state.keys.length > 0 && this.state.keys.length < this.items.length;
    }
    confirm() {
        if (!this.canSplit) {
            return;
        }
        this.props.onSplit(this.state.keys);
        this.props.close();
    }
}

/**
 * Tables: the restaurant floor plan. Floors, search and status pills on top; the floor
 * canvas on the left; the selected table's live bill with Add Items / Print KOT /
 * Split Bill / Settle Payment on the right. A table opens the Menu for it.
 */
export class PosTables extends Component {
    static template = "pos_modern.Tables";
    static components = { PsAppBar };
    static props = ["*"];

    setup() {
        this.focus = usePsFocus();
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        usePinApp(APP_XMLID);
        const ctx = this.props.action?.context || {};
        this.state = useState({
            loading: true,
            data: null,
            floorId: false,
            shops: [],
            query: "",
            filter: "all",
            selId: false,
            detail: null,
            now: Date.now(),
        });
        this.configId = ctx.pos_modern_config_id || readShop();
        this.presetTableId = ctx.pos_modern_table_id || false;
        onWillStart(() => this.load());
        onMounted(() => {
            this.clock = setInterval(() => (this.state.now = Date.now()), 30000);
            this.poller = setInterval(() => this.refresh(), 30000);
        });
        onWillUnmount(() => {
            clearInterval(this.clock);
            clearInterval(this.poller);
        });
    }
    async load(configId = this.configId, keep = false) {
        const data = await this.orm.call("pos.config", "pos_modern_tables", [configId || false]);
        this.state.data = data;
        this.state.shops = data.shops || [];
        this.configId = data.config_id || configId;
        this.loadedAt = Date.now();
        const floors = data.floors || [];
        if (!keep || !floors.some((f) => f.id === this.state.floorId)) {
            this.state.floorId = floors[0]?.id || false;
        }
        const ids = new Set((this.floor?.tables || []).map((t) => t.id));
        if (!keep || !ids.has(this.state.selId)) {
            this.state.selId = this.presetTableId && ids.has(this.presetTableId)
                ? this.presetTableId
                : (this.floor?.tables?.[0]?.id || false);
        }
        this.presetTableId = false;
        this.state.loading = false;
        await this.loadDetail();
    }
    async refresh() {
        if (!this.state.data?.installed) {
            return;
        }
        await this.load(this.configId, true);
    }
    async loadDetail(billId = false) {
        if (!this.state.selId) {
            this.state.detail = null;
            return;
        }
        this.state.detail = await this.orm.silent.call(
            "pos.config", "pos_modern_table_detail", [[this.configId], this.state.selId, billId || false]
        );
    }

    get floor() {
        return (this.state.data?.floors || []).find((f) => f.id === this.state.floorId);
    }
    get allTables() {
        return this.floor?.tables || [];
    }
    get tables() {
        const q = this.state.query.trim().toLowerCase();
        return this.allTables.filter((t) => {
            if (this.state.filter !== "all" && t.status !== this.state.filter) {
                return false;
            }
            return !q || String(t.number).includes(q) || (t.reserved?.name || "").toLowerCase().includes(q);
        });
    }
    get counts() {
        const counts = { all: this.allTables.length, available: 0, occupied: 0, reserved: 0, billing: 0 };
        for (const t of this.allTables) {
            counts[t.status] = (counts[t.status] || 0) + 1;
        }
        return counts;
    }
    get selected() {
        return this.allTables.find((t) => t.id === this.state.selId);
    }
    get detail() {
        return this.state.detail;
    }
    get filters() {
        return [
            ["all", _t("All")],
            ["occupied", _t("On dine")],
            ["reserved", _t("Reserved")],
            ["billing", _t("Bill")],
            ["available", _t("Free")],
        ];
    }
    /** Legend of the floor (also a filter). */
    get legend() {
        return [
            ["available", _t("Available")],
            ["reserved", _t("Reserved")],
            ["occupied", _t("On dine")],
            ["billing", _t("Bill asked")],
        ];
    }
    statusLabel(status) {
        return { available: _t("Available"), occupied: _t("On dine"), reserved: _t("Reserved"), billing: _t("Bill asked") }[status] || "";
    }
    /** Left list: busy tables first (longest seated on top), then reservations, then free ones. */
    get guestRows() {
        const rank = { billing: 0, occupied: 1, reserved: 2, available: 3 };
        return [...this.tables].sort((a, b) => rank[a.status] - rank[b.status] || (b.minutes || 0) - (a.minutes || 0) || String(a.number).localeCompare(String(b.number), undefined, { numeric: true }));
    }
    guestName(t) {
        if (t.customer) {
            return t.customer;
        }
        if (t.status === "reserved" && t.reserved?.name) {
            return t.reserved.name;
        }
        if (t.status === "available") {
            return _t("Available now");
        }
        return t.waiter ? _t("Served by %s", t.waiter) : _t("Walk-in guests");
    }
    /** Chairs around a drawn table: top / bottom rows and one on each end (seats from the table). */
    seatLayout(t) {
        const n = Math.min(Math.max(Number(t.seats) || 2, 1), 16);
        const ends = n >= 3 ? 2 : 0;
        const top = Math.ceil((n - ends) / 2);
        const bottom = n - ends - top;
        const filled = t.status === "available" ? 0 : Math.min(n, t.guests || t.reserved?.guests || (t.status === "reserved" ? n : 0));
        let k = 0;
        const chair = () => ({ on: k++ < filled });
        const left = ends ? [chair()] : [];
        const topRow = Array.from({ length: top }, chair);
        const right = ends ? [chair()] : [];
        const bottomRow = Array.from({ length: bottom }, chair);
        return { top: topRow, bottom: bottomRow, left, right, cols: Math.max(top, bottom, 1) };
    }
    money(v) {
        return this.state.data?.currency_id ? formatCurrency(v || 0, this.state.data.currency_id) : String(v);
    }
    initials(name) {
        const words = String(name || "?").trim().split(/\s+/);
        return ((words[0] || "?")[0] + (words.length > 1 ? words[1][0] : "")).toUpperCase();
    }
    minutes(table) {
        const extra = Math.floor((this.state.now - (this.loadedAt || Date.now())) / 60000);
        return (table.minutes || 0) + extra;
    }
    elapsed(table) {
        const m = this.minutes(table);
        return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : `${m} min`;
    }
    chairs(table) {
        const n = Math.min(Math.max(Number(table.seats) || 4, 1), 14);
        const out = [];
        if (table.shape_class === "round") {
            for (let i = 0; i < n; i++) {
                const a = Math.PI / 2 + (i * 2 * Math.PI) / n;
                out.push({ x: 60 + 42 * Math.cos(a), y: 60 + 42 * Math.sin(a), rot: (a * 180) / Math.PI + 90 });
            }
            return out;
        }
        const wide = table.shape_class === "rect";
        const yTop = wide ? 26 : 20;
        const yBottom = wide ? 94 : 100;
        const xSide = wide ? 9 : 20;
        const xStart = wide ? 34 : 40;
        const xEnd = wide ? 86 : 80;
        const base = Math.floor(n / 4);
        const extra = n % 4;
        const counts = [base + (extra > 0 ? 1 : 0), base + (extra > 1 ? 1 : 0), base + (extra > 2 ? 1 : 0), base];
        const spread = (k, start, end) => Array.from({ length: k }, (_, i) =>
            (k === 1 ? (start + end) / 2 : start + (i * (end - start)) / (k - 1)));
        for (const x of spread(counts[0], xStart, xEnd)) out.push({ x, y: yTop, rot: 0 });
        for (const x of spread(counts[1], xStart, xEnd)) out.push({ x, y: yBottom, rot: 180 });
        for (const y of spread(counts[2], 46, 74)) out.push({ x: xSide, y, rot: -90 });
        for (const y of spread(counts[3], 46, 74)) out.push({ x: 120 - xSide, y, rot: 90 });
        return out;
    }
    setFloor(id) {
        this.state.floorId = id;
        this.state.selId = (this.floor?.tables || [])[0]?.id || false;
        this.state.detail = null;
        this.loadDetail();
    }
    select(table) {
        if (this.state.selId === table.id) {
            return;
        }
        this.state.selId = table.id;
        this.state.detail = null;
        this.loadDetail();
    }
    selectBill(billId) {
        this.loadDetail(billId);
    }
    onShop(ev) {
        const id = Number(ev.target.value) || false;
        storeShop(id);
        this.state.query = "";
        this.state.filter = "all";
        return this.load(id);
    }

    openMenu(billId = false) {
        const table = this.selected;
        if (!table) {
            return;
        }
        return this.action.doAction("pos_modern.action_menu", {
            additionalContext: {
                pos_modern_config_id: this.configId,
                pos_modern_table_id: table.id,
                pos_modern_table_name: `${this.floor?.name || ""} · ${_t("Table")} ${table.number}`,
                pos_modern_hold_id: billId || false,
            },
        });
    }
    addItems() {
        return this.openMenu(this.state.detail?.selected_bill_id);
    }
    settle() {
        return this.openMenu(this.state.detail?.selected_bill_id);
    }
    printKot() {
        const detail = this.state.detail;
        if (!detail?.items?.length) {
            return;
        }
        printTemplate("pos_modern.KOT", {
            shop: this.state.data.config_name,
            order: detail.table.number,
            table: `${this.floor?.name || ""} · ${_t("Table")} ${detail.table.number}`,
            note: "",
            now: new Date().toLocaleString(),
            lines: detail.items.map((l) => ({ qty: l.qty, name: l.name, note: l.note })),
        }, this.state.data.receipt_width);
    }
    split() {
        const detail = this.state.detail;
        if (!detail || (detail.items || []).length < 2) {
            this.notification.add(_t("At least two items are needed to split the bill."), { type: "warning" });
            return;
        }
        this.dialog.add(TablesSplitDialog, {
            detail,
            money: (v) => this.money(v),
            onSplit: async (keys) => {
                await this.orm.call("pos.config", "pos_modern_table_split", [[this.configId], detail.selected_bill_id, keys]);
                this.notification.add(_t("Bill split in two."), { type: "success" });
                await this.load(this.configId, true);
            },
        });
    }
    reserve() {
        const table = this.selected;
        if (!table) {
            return;
        }
        this.dialog.add(TablesReserveDialog, {
            table,
            onSave: async (vals) => {
                await this.orm.call("pos.config", "pos_modern_table_reserve",
                    [[this.configId], table.id, vals.at, vals.guests, vals.name]);
                await this.load(this.configId, true);
            },
        });
    }
    async cancelReservation() {
        const holdId = this.state.detail?.reserved?.hold_id;
        if (!holdId) {
            return;
        }
        await this.orm.call("pos.config", "pos_modern_table_unreserve", [[this.configId], holdId]);
        await this.load(this.configId, true);
    }
    async seat() {
        const table = this.selected;
        const holdId = this.state.detail?.reserved?.hold_id;
        if (holdId) {
            await this.orm.call("pos.config", "pos_modern_table_unreserve", [[this.configId], holdId]);
            await this.load(this.configId, true);
        }
        return this.openMenu(false);
    }
}

registry.category("actions").add("pos_modern.tables", PosTables);
