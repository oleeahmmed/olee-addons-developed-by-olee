/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { QuickCreateDialog } from "../components/dialogs";
import { dueInfo, greeting, money, moneyShort, openRecord, shortDate } from "../core/utils";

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
        this.state = useState({ loading: true, refreshing: false, error: false, data: null, canCreate: false });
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
            const data = await this.orm.call("crm.lead", "crm_modern_dashboard_data", []);
            const maxStage = Math.max(1, ...(data.stages || []).map((stage) => Number(stage.amount) || 0));
            data.stages = (data.stages || []).map((stage) => ({
                ...stage,
                width: stage.amount > 0 ? Math.max(4, Math.round((stage.amount * 100) / maxStage)) : 0,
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

    newOpportunity() {
        this.dialog.add(QuickCreateDialog, {
            type: "opportunity",
            defaults: {},
            onSaved: () => this.load(),
        });
    }

    get todayLabel() {
        return luxon.DateTime.local().toFormat("cccc, d LLLL");
    }

    get data() {
        return this.state.data || {};
    }

    get conversionLabel() {
        const rate = this.data.conversion;
        return rate === false || rate === null || rate === undefined ? _t("No closed deals yet") : _t("%s% win rate · last 30 days", rate);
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
}

registry.category("actions").add("crm_modern.home", HomePage);
