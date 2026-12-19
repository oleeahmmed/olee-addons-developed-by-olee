import { Component, markup, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useBus, useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { CampaignDialog, QuickCreateDialog, QuickNoteDialog } from "../components/dialogs";
import { ActivityPlanDialog, ActivityTypeDialog, LostReasonDialog, MemberDialog, StageDialog, TagDialog, UserDialog } from "../components/config_dialogs";
import { EmptyState } from "../components/ui";
import { NativeView } from "../components/native_view";
import { loadFeatures } from "../core/features";
import { openRecord } from "../core/utils";
import { readStoredView, storeView } from "../core/lead_views";
import { TeamDialog } from "./team_pages";

let viewIdsPromise = null;
/** View ids are the same for every page and every user: fetch them once per page load. */
function loadViewIds(orm) {
    viewIdsPromise ||= orm.call("crm.lead", "crm_modern_view_ids", []).catch((e) => {
        viewIdsPromise = null;
        throw e;
    });
    return viewIdsPromise;
}

/**
 * One list page = one card holding Odoo's own views (same design as Leads):
 * control panel with New + title, search (filters / group by / favorites),
 * pager, action menu / export and the view switcher, then the view itself.
 *
 * Subclasses only describe the model: views, domain, context and what
 * "open" / "new" should do.
 */
export class ListPage extends Component {
    static template = "crm_modern.ListPage";
    static components = { NativeView, EmptyState };
    static props = ["*"];

    // ---- page description (overridden by each page) ----
    static title = "";
    static resModel = "";
    static types = ["list"];
    static prefix = ""; // key prefix in crm_modern_view_ids, e.g. "campaign" → campaign_list
    static subtitle = ""; // one line under the title: what the page is for
    static icon = "";
    static newLabel = _t("New");
    /** Feature flag from crm.lead.crm_modern_features; the page stays empty when it is off. */
    static requiresFeature = null;
    static unavailableTitle = "";
    static unavailableDescription = "";
    get domain() {
        return [];
    }
    get context() {
        return {};
    }
    /** Return a promise to handle "open", or undefined for the Odoo form dialog. */
    open(resId) {
        return undefined;
    }
    /** Return a promise to handle "New", or undefined for the Odoo form dialog. */
    create() {
        return undefined;
    }

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.ctx = this.props.action?.context || {};
        const C = this.constructor;
        this.storageKey = C.viewKey || `crm_modern.view.${C.prefix || C.resModel}`;
        let view = readStoredView(this.storageKey, C.types[0]);
        if (!C.types.includes(view)) {
            view = C.types[0];
        }
        this.state = useState({ ready: false, view, viewIds: {}, version: 0, canCreate: false, unavailable: false });
        onWillStart(async () => {
            const [viewIds, features] = await Promise.all([
                loadViewIds(this.orm),
                C.requiresFeature ? loadFeatures(this.orm).catch(() => ({})) : {},
            ]);
            const unavailable = Boolean(C.requiresFeature && !features[C.requiresFeature]);
            const canCreate = unavailable
                ? false
                : await user.checkAccessRight(C.resModel, "create").catch(() => false);
            Object.assign(this.state, { viewIds, canCreate, unavailable, ready: true });
        });
        useBus(this.env.bus, "crm_modern:list-reload", () => this.refresh());
    }

    get page() {
        return this.constructor;
    }
    /** The action's name when it carries one (e.g. "Pipeline · Web Sales BD" from a team card). */
    get pageTitle() {
        return this.props.action?.display_name || this.constructor.title;
    }
    get canCreate() {
        return this.state.canCreate;
    }
    onNew() {
        return this.create() || this.openForm(false);
    }

    viewId(type) {
        const p = this.constructor.prefix;
        return (p && this.state.viewIds[`${p}_${type}`]) || false;
    }

    get nativeProps() {
        const C = this.constructor;
        const views = C.types.map((type) => [this.viewId(type), type]);
        views.push([this.viewId("search"), "search"]);
        const viewSwitcherEntries = C.types.map((type) => {
            const info = session.view_info?.[type] || {};
            return { type, icon: info.icon || "oi-view-list", name: info.display_name || type, multiRecord: true };
        });
        return {
            resModel: C.resModel,
            type: this.state.view,
            viewId: this.viewId(this.state.view),
            searchViewId: this.viewId("search"),
            views,
            viewSwitcherEntries,
            displayName: String(this.pageTitle),
            domain: this.domain,
            context: this.context,
            formViewId: this.viewId("form"),
            noContentHelp: C.noContentHelp,
            onSwitchView: (type) => this.setView(type),
            onOpen: (resId) => this.open(resId) || this.openForm(resId),
            onCreate: () => this.onNew(),
        };
    }

    setView(view) {
        this.state.view = view;
        storeView(this.storageKey, view);
    }
    refresh() {
        this.state.version++;
    }
    openForm(resId) {
        return new Promise((resolve) =>
            this.action.doAction(
                {
                    type: "ir.actions.act_window",
                    name: String(this.pageTitle || this.constructor.title || ""),
                    res_model: this.constructor.resModel,
                    res_id: resId || false,
                    views: [[this.viewId("form"), "form"]],
                    target: "new",
                    context: this.context,
                },
                { onClose: resolve }
            )
        ).then(() => this.refresh());
    }
    dialogPromise(Component, props) {
        return new Promise((resolve) => this.dialog.add(Component, props, { onClose: resolve })).then(() => this.refresh());
    }
}

// --------------------------------------------------------------------------- pages

class PipelinePage extends ListPage {
    static title = _t("Pipeline");
    static subtitle = _t("Every open deal, stage by stage — drag a card to move it");
    static icon = "fa-columns";
    static newLabel = _t("New opportunity");
    static resModel = "crm.lead";
    static prefix = "opportunity";
    static types = ["kanban", "list", "calendar", "pivot", "graph", "activity"];
    get domain() {
        const d = [["type", "=", "opportunity"]];
        if (this.ctx.crm_modern_campaign_id) {
            d.push(["campaign_id", "=", Number(this.ctx.crm_modern_campaign_id)]);
        }
        if (this.ctx.crm_modern_user_id) {
            d.push(["user_id", "=", Number(this.ctx.crm_modern_user_id)]);
        }
        if (this.ctx.crm_modern_team_id) {
            d.push(["team_id", "=", Number(this.ctx.crm_modern_team_id)]);
        }
        return d;
    }
    get context() {
        const c = { default_type: "opportunity" };
        if (this.ctx.crm_modern_campaign_id) {
            c.default_campaign_id = Number(this.ctx.crm_modern_campaign_id);
        }
        if (this.ctx.crm_modern_team_id) {
            c.default_team_id = Number(this.ctx.crm_modern_team_id);
        }
        return c;
    }
    open(resId) {
        return openRecord(this.action, resId);
    }
    create() {
        return this.dialogPromise(QuickCreateDialog, {
            type: "opportunity",
            defaults: {
                campaign_id: this.ctx.crm_modern_campaign_id || "",
                team_id: this.ctx.crm_modern_team_id || "",
            },
        });
    }
}

class CampaignsPage extends ListPage {
    static title = _t("Campaigns");
    static subtitle = _t("Start here — assign a team, upload contacts, then open that campaign’s leads");
    static icon = "fa-bullhorn";
    static newLabel = _t("New campaign");
    static resModel = "utm.campaign";
    static prefix = "campaign";
    static types = ["kanban", "list"];
    open(resId) {
        return this.dialogPromise(CampaignDialog, { resId });
    }
    create() {
        return this.dialogPromise(CampaignDialog, {});
    }
}

class TeamsPage extends ListPage {
    static title = _t("Sales Teams");
    static subtitle = _t("Leaders, salespeople and results — edit members right on the cards");
    static icon = "fa-users";
    static newLabel = _t("New team");
    static resModel = "crm.team";
    static prefix = "team";
    static types = ["kanban", "list"];
    open(resId) {
        return this.dialogPromise(TeamDialog, { resId });
    }
    create() {
        return this.dialogPromise(TeamDialog, {});
    }
}

class SalespeoplePage extends ListPage {
    static title = _t("Salespeople");
    static subtitle = _t("Who sells in which team, and how many leads they can take");
    static icon = "fa-user";
    static newLabel = _t("Add salesperson");
    static resModel = "crm.team.member";
    static prefix = "member";
    static types = ["list", "kanban"];
    open(resId) {
        return this.dialogPromise(MemberDialog, { resId });
    }
    create() {
        return this.dialogPromise(MemberDialog, {});
    }
}

class ActivitiesPage extends ListPage {
    static noContentHelp = markup("<p>Nothing is due</p><p>Calls, meetings and to-dos on your CRM records show up here.</p>");
    static title = _t("Tasks & Activities");
    static subtitle = _t("Calls, meetings and to-dos across leads, opportunities and contacts");
    static icon = "fa-clock-o";
    static newLabel = _t("Schedule activity");
    static resModel = "mail.activity";
    static prefix = "activity";
    static types = ["list", "kanban", "calendar"];
    get domain() {
        return [["res_model", "in", ["crm.lead", "res.partner"]]];
    }
    async open(resId) {
        const [act] = await this.orm.read("mail.activity", [resId], ["res_model", "res_id"]);
        if (act?.res_model === "crm.lead") {
            return openRecord(this.action, act.res_id);
        }
        if (act?.res_model === "res.partner") {
            const action = await this.orm.call("mail.activity", "action_open_document", [[resId]]);
            if (action) {
                return this.action.doAction(action);
            }
        }
        return this.openForm(resId);
    }
    create() {
        // Odoo's schedule wizard: pick the lead / opportunity, the type, or a whole activity plan.
        return new Promise((resolve) =>
            this.action.doAction(
                {
                    type: "ir.actions.act_window",
                    name: _t("Schedule Activity"),
                    res_model: "mail.activity.schedule",
                    views: [[false, "form"]],
                    target: "new",
                    context: { active_model: "crm.lead", dialog_size: "large" },
                },
                { onClose: resolve }
            )
        ).then(() => this.refresh());
    }
}

class CrmMessagePage extends ListPage {
    static resModel = "mail.message";
    static types = ["list"];
    async open(resId) {
        const [message] = await this.orm.read("mail.message", [resId], ["model", "res_id"]);
        if (!message) {
            return;
        }
        if (message.model === "crm.lead") {
            return openRecord(this.action, message.res_id);
        }
        const action = await this.orm.call("mail.message", "action_open_document", [[resId]]);
        if (action) {
            return this.action.doAction(action);
        }
    }
}

class NotesPage extends CrmMessagePage {
    static title = _t("Notes");
    static subtitle = _t("Internal notes from leads, opportunities, contacts and companies");
    static icon = "fa-sticky-note-o";
    static newLabel = _t("New note");
    static prefix = "note";
    get domain() {
        return [
            ["model", "in", ["crm.lead", "res.partner"]],
            ["res_id", ">", 0],
            ["subtype_id", "=", this.state.viewIds.note_subtype_id],
        ];
    }
    create() {
        return this.dialogPromise(QuickNoteDialog, {});
    }
}

class EmailsPage extends CrmMessagePage {
    static title = _t("Emails");
    static subtitle = _t("Email messages recorded on CRM leads, opportunities, contacts and companies");
    static icon = "fa-envelope-o";
    static prefix = "email";
    get canCreate() {
        return false;
    }
    get domain() {
        return [
            ["model", "in", ["crm.lead", "res.partner"]],
            ["res_id", ">", 0],
            "|",
            ["message_type", "in", ["email", "email_outgoing"]],
            ["notification_ids.notification_type", "=", "email"],
        ];
    }
}

class StagesPage extends ListPage {
    static title = _t("Pipeline Stages");
    static subtitle = _t("The steps a deal goes through, in order");
    static icon = "fa-list-ol";
    static newLabel = _t("New stage");
    static resModel = "crm.stage";
    static prefix = "stage";
    static types = ["list"];
    open(resId) {
        return this.dialogPromise(StageDialog, { resId });
    }
    create() {
        return this.dialogPromise(StageDialog, {});
    }
}

class ActivityTypesPage extends ListPage {
    static title = _t("Activity Types");
    static subtitle = _t("Call, email, meeting… and what each one suggests next");
    static icon = "fa-th";
    static newLabel = _t("New activity type");
    static resModel = "mail.activity.type";
    static prefix = "atype";
    static types = ["list", "kanban"];
    get domain() {
        return [["res_model", "in", [false, "crm.lead"]]];
    }
    get context() {
        return { default_res_model: "crm.lead" };
    }
    open(resId) {
        return this.dialogPromise(ActivityTypeDialog, { resId });
    }
    create() {
        return this.dialogPromise(ActivityTypeDialog, {});
    }
}

class ActivityPlansPage extends ListPage {
    static title = _t("Activity Plans");
    static subtitle = _t("Ready-made sequences of activities to launch in one click");
    static icon = "fa-tasks";
    static newLabel = _t("New plan");
    static resModel = "mail.activity.plan";
    static prefix = "plan";
    static types = ["list", "kanban"];
    get domain() {
        return [["res_model", "in", [false, "crm.lead"]]];
    }
    get context() {
        return { default_res_model: "crm.lead" };
    }
    open(resId) {
        return this.dialogPromise(ActivityPlanDialog, { resId });
    }
    create() {
        return this.dialogPromise(ActivityPlanDialog, {});
    }
}

class TagsPage extends ListPage {
    static title = _t("Tags");
    static subtitle = _t("Labels to sort and filter leads and opportunities");
    static icon = "fa-tags";
    static newLabel = _t("New tag");
    static resModel = "crm.tag";
    static prefix = "tag";
    static types = ["list"];
    open(resId) {
        return this.dialogPromise(TagDialog, { resId });
    }
    create() {
        return this.dialogPromise(TagDialog, {});
    }
}

class UsersPage extends ListPage {
    static title = _t("Users");
    static subtitle = _t("People who can log in — add them here, not from Odoo's Users app");
    static icon = "fa-user-circle";
    static newLabel = _t("New user");
    static resModel = "res.users";
    static prefix = "user";
    static types = ["list", "kanban"];
    get domain() {
        return [["share", "=", false]];
    }
    get context() {
        return { search_default_filter_no_share: 1 };
    }
    open(resId) {
        return this.dialogPromise(UserDialog, { resId });
    }
    create() {
        return this.dialogPromise(UserDialog, {});
    }
}

class LostReasonsPage extends ListPage {
    static title = _t("Lost Reasons");
    static subtitle = _t("Why a deal was lost — salespeople pick one of these");
    static icon = "fa-ban";
    static newLabel = _t("New lost reason");
    static resModel = "crm.lost.reason";
    static prefix = "lost";
    static types = ["list"];
    open(resId) {
        return this.dialogPromise(LostReasonDialog, { resId });
    }
    create() {
        return this.dialogPromise(LostReasonDialog, {});
    }
}

const actions = registry.category("actions");
actions.add("crm_modern.pipeline", PipelinePage);
actions.add("crm_modern.campaigns", CampaignsPage);
actions.add("crm_modern.teams", TeamsPage);
actions.add("crm_modern.salespeople", SalespeoplePage);
actions.add("crm_modern.activities", ActivitiesPage);
actions.add("crm_modern.notes", NotesPage);
actions.add("crm_modern.emails", EmailsPage);
actions.add("crm_modern.stages", StagesPage);
actions.add("crm_modern.activity_types", ActivityTypesPage);
actions.add("crm_modern.activity_plans", ActivityPlansPage);
actions.add("crm_modern.tags", TagsPage);
actions.add("crm_modern.lost_reasons", LostReasonsPage);
actions.add("crm_modern.users", UsersPage);
