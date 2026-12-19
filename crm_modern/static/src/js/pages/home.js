/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { QuickCreateDialog } from "../components/dialogs";
import { dueInfo, greeting, money, moneyShort, openRecord, shortDate } from "../core/utils";

const PERIODS = [7, 30, 90];

/** CRM overview: pipeline health, stage mix, follow-ups, deals and new leads. */
export class HomePage extends Component {
    static template = "crm_modern.Home";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.greeting = greeting();
        this.firstName = (user.name || "").split(" ")[0];
        this.state = useState({ loading: true, refreshing: false, error: false, data: null, canCreate: false, days: 30 });
        onWillStart(async () => {
            const [canCreate] = await Promise.all([
                user.checkAccessRight("crm.lead", "create").catch(() => false),
                this.load(),
            ]);
            this.state.canCreate = canCreate;
        });
    }

    async load() {
        try {
            const data = await this.orm.call("crm.lead", "crm_modern_dashboard_data", [this.state.days]);
            const maxStage = Math.max(1, ...(data.stages || []).map((stage) => Number(stage.amount) || 0));
            data.stages = (data.stages || []).map((stage) => ({
                ...stage,
                width: stage.amount > 0 ? Math.max(4, Math.round((stage.amount * 100) / maxStage)) : 0,
            }));
            data.months = (data.months || []).map((month) => ({
                ...month,
                label: luxon.DateTime.fromISO(month.date).toFormat("LLL"),
                year: luxon.DateTime.fromISO(month.date).toFormat("yyyy"),
            }));
            const maxMonth = Math.max(1, ...data.months.map((month) => Number(month.amount) || 0));
            data.months = data.months.map((month) => ({
                ...month,
                height: month.amount > 0 ? Math.max(5, Math.round((month.amount * 100) / maxMonth)) : 0,
            }));
            const maxOwner = Math.max(1, ...(data.owners || []).map((owner) => Number(owner.amount) || 0));
            data.owners = (data.owners || []).map((owner) => ({
                ...owner,
                width: owner.amount > 0 ? Math.max(4, Math.round((owner.amount * 100) / maxOwner)) : 0,
            }));
            this.state.data = data;
            this.state.error = false;
        } catch {
            this.state.error = true;
        }
        this.state.loading = false;
    }

    async refresh() {
        this.state.refreshing = true;
        await this.load();
        this.state.refreshing = false;
    }

    setPeriod(days) {
        if (!PERIODS.includes(days) || days === this.state.days) {
            return;
        }
        this.state.days = days;
        this.state.loading = true;
        return this.load();
    }

    newOpportunity() {
        this.dialog.add(QuickCreateDialog, {
            type: "opportunity",
            defaults: {},
            onSaved: () => this.load(),
        });
    }

    newLead() {
        this.dialog.add(QuickCreateDialog, {
            type: "lead",
            defaults: {},
            onSaved: () => this.load(),
        });
    }

    get todayLabel() {
        return luxon.DateTime.local().toFormat("cccc, d LLLL");
    }

    get periods() {
        return PERIODS.map((days) => ({
            days,
            label: _t("%s days", days),
        }));
    }

    get periodLabel() {
        return _t("Last %s days", this.state.days);
    }

    get data() {
        return this.state.data || {};
    }

    get health() {
        const rate = this.data.conversion;
        if (rate === false || rate === null || rate === undefined) {
            return { rate: 0, tone: "is-neutral", label: _t("No closed deals yet"), detail: _t("Close a deal to see your win rate") };
        }
        const tone = rate >= 45 ? "is-positive" : rate >= 25 ? "is-steady" : "is-attention";
        const label = rate >= 45 ? _t("Strong conversion") : rate >= 25 ? _t("Steady conversion") : _t("Needs attention");
        return { rate, tone, label, detail: _t("Win rate · %s closed deals", this.data.closed_count) };
    }

    money(amount) {
        return money(amount, this.data.currency_id);
    }

    compactMoney(amount) {
        return moneyShort(amount, this.data.currency_id);
    }

    due(value) {
        return dueInfo(value);
    }

    shortDate(value) {
        return shortDate(value);
    }

    open(xmlid) {
        return this.action.doAction(xmlid);
    }

    openDeal(id) {
        return openRecord(this.action, id);
    }

    stageWidth(stage) {
        return `${stage.width}%`;
    }

    monthHeight(month) {
        return `${month.height}%`;
    }

    ownerWidth(owner) {
        return `${owner.width}%`;
    }
}

registry.category("actions").add("crm_modern.home", HomePage);
