import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { QuickCreateDialog } from "../components/dialogs";
import { UI } from "../components/ui";
import { NativeView } from "../components/native_view";
import { leadNativeProps, leadViewOptions, readStoredView, storeView } from "../core/lead_views";
import { loadActivityTypes, useLeadActions } from "../core/hooks";
import { money, shortDate } from "../core/utils";

const VIEW_KEY = "crm_modern.pipeline.view.v2";
export const LEAD_FIELDS = [
    "name", "partner_name", "contact_name", "email_from", "phone", "expected_revenue", "probability",
    "stage_id", "user_id", "team_id", "tag_ids", "priority", "won_status", "active", "campaign_id",
    "activity_date_deadline", "activity_type_id", "activity_state", "date_deadline", "company_currency", "is_rotting", "rotting_days",
];

export class Pipeline extends Component {
    static template = "crm_modern.Pipeline";
    static components = { ...UI, Dropdown, DropdownItem, NativeView };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.lead = useLeadActions(() => this.load());
        const ctx = this.props.action?.context || {};
        const view = readStoredView(VIEW_KEY, "board");
        this.viewOptions = leadViewOptions({ value: "board", label: "Board", icon: "fa-trello" });
        this.viewOptions.splice(2, 0, { value: "salesperson", label: "Salesperson", icon: "fa-user" });
        this.primaryViewOptions = this.viewOptions.slice(0, 2);
        this.secondaryViewOptions = this.viewOptions.slice(2);
        this.statusOptions = [
            { value: "active", label: "Open", icon: "fa-circle-o" },
            { value: "won", label: "Won", icon: "fa-check-circle" },
            { value: "lost", label: "Lost", icon: "fa-times-circle" },
        ];
        this.state = useState({
            loading: true, error: false, canCreate: false, canWrite: false,
            view, q: "", user: ctx.crm_modern_user_id || "", team: ctx.crm_modern_team_id || "", tag: "",
            campaign: ctx.crm_modern_campaign_id || "", status: "active", selectedStage: false,
            stages: [], records: [], users: [], teams: [], tags: {}, campaigns: [], types: {},
            dragId: null, overStage: null, viewIds: {},
        });
        this.reloadDebounced = useDebounced(() => this.loadRecords(), 250);
        onWillStart(() => this.load());
    }

    async load() {
        try {
            const [stages, users, teams, tags, campaigns, types, viewIds, canCreate, canWrite] = await Promise.all([
                this.orm.searchRead("crm.stage", [], ["name", "sequence", "is_won", "fold", "team_ids"], { order: "sequence, id" }),
                this.orm.searchRead("res.users", [["share", "=", false]], ["name"], { order: "name" }),
                this.orm.searchRead("crm.team", [], ["name"], { order: "sequence, name" }),
                this.orm.searchRead("crm.tag", [], ["name", "color"]),
                this.orm.searchRead("utm.campaign", [], ["title"], { order: "id desc" }),
                loadActivityTypes(this.orm),
                this.orm.call("crm.lead", "crm_modern_view_ids", []),
                user.checkAccessRight("crm.lead", "create").catch(() => false),
                user.checkAccessRight("crm.lead", "write").catch(() => false),
            ]);
            const teamId = Number(this.state.team);
            const visibleStage = (stage) => !stage.team_ids.length || !teamId || stage.team_ids.includes(teamId);
            const selectedStage = stages.some((stage) => stage.id === this.state.selectedStage && visibleStage(stage))
                ? this.state.selectedStage
                : stages.find(visibleStage)?.id || false;
            Object.assign(this.state, {
                stages, users, teams, campaigns, types, viewIds, canCreate, canWrite,
                selectedStage,
                tags: Object.fromEntries(tags.map((t) => [t.id, t])),
            });
            await this.loadRecords();
        } catch {
            this.state.error = true;
            this.state.loading = false;
        }
    }

    get domain() {
        const s = this.state;
        const d = [["type", "=", "opportunity"]];
        if (s.status === "won") {
            d.push(["won_status", "=", "won"]);
        } else if (s.status === "lost") {
            d.push(["won_status", "=", "lost"], ["active", "=", false]);
        } else {
            d.push(["active", "=", true]);
        }
        if (s.user) {
            d.push(["user_id", "=", Number(s.user)]);
        }
        if (s.team) {
            d.push(["team_id", "=", Number(s.team)]);
        }
        if (s.tag) {
            d.push(["tag_ids", "in", [Number(s.tag)]]);
        }
        if (s.campaign) {
            d.push(["campaign_id", "=", Number(s.campaign)]);
        }
        if (s.q.trim()) {
            const q = s.q.trim();
            d.push("|", "|", "|", ["name", "ilike", q], ["partner_name", "ilike", q], ["contact_name", "ilike", q], ["email_from", "ilike", q]);
        }
        return d;
    }

    async loadRecords() {
        try {
            this.state.records = await this.orm.searchRead("crm.lead", this.domain, LEAD_FIELDS, {
                order: "priority desc, id desc",
                limit: 500,
                context: { active_test: false },
            });
            if (this.state.view === "salesperson" && !this.salespersonColumns.some((column) => column.stage.id === this.state.selectedStage)) {
                this.state.selectedStage = this.salespersonColumns[0]?.stage.id || false;
            }
            this.state.error = false;
            this.state.loading = false;
        } catch {
            this.state.error = true;
            this.state.loading = false;
        }
    }

    async refresh() {
        await this.load();
    }

    setFilter(key, value) {
        this.state[key] = value;
        if (key === "team") {
            const teamId = Number(value);
            const nextStage = this.state.stages.find((stage) => !stage.team_ids.length || !teamId || stage.team_ids.includes(teamId));
            this.state.selectedStage = nextStage?.id || false;
        }
        this.loadRecords();
    }
    onSearch(ev) {
        this.state.q = ev.target.value;
        this.reloadDebounced();
    }
    setView(view) {
        this.state.view = view;
        storeView(VIEW_KEY, view);
        if (view === "salesperson") {
            this.state.selectedStage = this.salespersonColumns[0]?.stage.id || false;
        }
        if (view === "board" || view === "salesperson") {
            this.loadRecords();
        }
    }
    get selectedSecondaryView() {
        return this.secondaryViewOptions.find((option) => option.value === this.state.view) || false;
    }
    get isNative() {
        return this.state.view !== "board" && this.state.view !== "salesperson";
    }
    get nativeProps() {
        return leadNativeProps({
            kind: "opportunity",
            view: this.state.view,
            viewIds: this.state.viewIds,
            campaignId: this.state.campaign,
            userId: this.state.user,
            domain: this.nativeDomain,
            onOpen: (id) => this.lead.open(id),
            onCreate: () => this.create(),
        });
    }

    get currency() {
        return this.state.records[0]?.company_currency?.[0];
    }
    get total() {
        return this.state.records.reduce((sum, record) => sum + (Number(record.expected_revenue) || 0), 0);
    }
    get columns() {
        if (this.state.view === "salesperson") {
            return this.salespersonColumns;
        }
        const teamFilter = Number(this.state.team);
        return this.state.stages
            .filter((st) => !st.team_ids.length || !teamFilter || st.team_ids.includes(teamFilter))
            .map((st) => {
                const cards = this.state.records.filter((r) => r.stage_id && r.stage_id[0] === st.id);
                return { stage: st, cards, sum: cards.reduce((sum, record) => sum + (Number(record.expected_revenue) || 0), 0) };
            });
    }
    get salespersonColumns() {
        const grouped = new Map();
        for (const record of this.state.records) {
            const userId = record.user_id?.[0] || 0;
            if (!grouped.has(userId)) {
                grouped.set(userId, []);
            }
            grouped.get(userId).push(record);
        }
        const users = this.state.user
            ? this.state.users.filter((user) => user.id === Number(this.state.user))
            : this.state.users;
        const columns = users.map((user) => {
            const cards = grouped.get(user.id) || [];
            return {
                stage: { id: user.id, name: user.name, isPerson: true },
                cards,
                sum: cards.reduce((sum, record) => sum + (Number(record.expected_revenue) || 0), 0),
            };
        });
        if (!this.state.user) {
            const unassigned = grouped.get(0) || [];
            columns.unshift({
                stage: { id: 0, name: "Unassigned", isPerson: true },
                cards: unassigned,
                sum: unassigned.reduce((sum, record) => sum + (Number(record.expected_revenue) || 0), 0),
            });
        }
        return columns;
    }
    selectStage(stageId) {
        this.state.selectedStage = stageId;
    }
    get nativeDomain() {
        const domain = [["type", "=", "opportunity"]];
        if (this.state.status === "lost") {
            domain.push(["won_status", "=", "lost"], ["active", "=", false]);
        } else if (this.state.status === "won") {
            domain.push(["won_status", "=", "won"]);
        } else {
            domain.push(["active", "=", true]);
        }
        if (this.state.user) domain.push(["user_id", "=", Number(this.state.user)]);
        if (this.state.team) domain.push(["team_id", "=", Number(this.state.team)]);
        if (this.state.tag) domain.push(["tag_ids", "in", [Number(this.state.tag)]]);
        if (this.state.campaign) domain.push(["campaign_id", "=", Number(this.state.campaign)]);
        return domain;
    }
    tagsOf(rec) {
        return rec.tag_ids.map((id) => this.state.tags[id]).filter(Boolean);
    }
    m(v) {
        return money(v, this.currency);
    }
    shortDate(v) {
        return shortDate(v);
    }

    // ---------- drag & drop ----------
    onDragStart(ev, rec) {
        if (!this.state.canWrite) {
            ev.preventDefault();
            return;
        }
        ev.dataTransfer.effectAllowed = "move";
        this.state.dragId = rec.id;
    }
    onDragOver(stageId) {
        if (this.state.canWrite) {
            this.state.overStage = stageId;
        }
    }
    onDragLeave(stageId) {
        if (this.state.overStage === stageId) {
            this.state.overStage = null;
        }
    }
    onDragEnd() {
        this.state.dragId = null;
        this.state.overStage = null;
    }
    async onDrop(stageId) {
        if (!this.state.canWrite) {
            this.onDragEnd();
            return;
        }
        const id = this.state.dragId;
        this.onDragEnd();
        const rec = this.state.records.find((r) => r.id === id);
        if (this.state.view === "salesperson") {
            if (!rec || rec.user_id?.[0] === stageId) {
                return;
            }
            const user = this.state.users.find((item) => item.id === stageId);
            rec.user_id = stageId ? [stageId, user.name] : false;
            await this.movePerson(rec, stageId);
            return;
        }
        if (!rec || rec.stage_id?.[0] === stageId) {
            return;
        }
        const stage = this.state.stages.find((s) => s.id === stageId);
        rec.stage_id = [stageId, stage.name]; // optimistic
        await this.moveTo(rec, stage);
    }
    async moveTo(rec, stage) {
        if (!this.state.canWrite) {
            return;
        }
        try {
            await this.orm.write("crm.lead", [rec.id], { stage_id: stage.id });
        } catch {
            this.notification.add(_t("This opportunity could not be moved."), { type: "danger" });
        }
        await this.loadRecords();
    }
    async movePerson(rec, userId) {
        try {
            await this.orm.write("crm.lead", [rec.id], { user_id: userId || false });
        } catch {
            this.notification.add(_t("This opportunity could not be assigned."), { type: "danger" });
        }
        await this.loadRecords();
    }
    async setPriority(rec, value) {
        if (!this.state.canWrite) {
            return;
        }
        rec.priority = value;
        try {
            await this.orm.write("crm.lead", [rec.id], { priority: value });
        } catch {
            this.notification.add(_t("Priority could not be updated."), { type: "danger" });
            await this.loadRecords();
        }
    }

    create(stageId) {
        if (!this.state.canCreate) {
            return Promise.resolve();
        }
        return new Promise((resolve) => this.dialog.add(QuickCreateDialog, {
            type: "opportunity",
            defaults: {
                stage_id: this.state.view === "salesperson" ? "" : stageId || "",
                user_id: this.state.view === "salesperson" ? stageId || "" : "",
                campaign_id: this.state.campaign || "",
                team_id: this.state.team || "",
            },
            onSaved: () => this.loadRecords(),
        }, { onClose: resolve }));
    }
}

registry.category("actions").add("crm_modern.pipeline", Pipeline);
