import { Component } from "@odoo/owl";
import { formatDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { imageSrc } from "./techpack_hero";

const { DateTime } = luxon;
const m2o = (v) => (v ? { id: v.id ?? v[0], name: v.display_name ?? v[1] ?? "" } : null);
const DECIDED = ["approved", "approved_comments", "rejected"];

/**
 * Header of the sample form: which sample of which style (round, size, colour), where it is
 * (Planned → In making → Sent → buyer's decision), the due date at a glance, the dates
 * timeline, the courier and AWB, and the buyer's comments.
 */
export class SampleHero extends Component {
    static template = "techpack_modern.SampleHero";
    static props = { ...standardWidgetProps };

    setup() {
        this.action = useService("action");
        this.notification = useService("notification");
    }

    get record() {
        return this.props.record;
    }
    get data() {
        return this.record.data;
    }
    label(field) {
        const selection = this.record.fields[field]?.selection || [];
        return (selection.find(([key]) => key === this.data[field]) || [])[1] || "";
    }

    get image() {
        return imageSrc(this.record, "image") || imageSrc(this.record, "image_128");
    }
    get techpack() {
        return m2o(this.data.techpack_id);
    }
    get buyer() {
        return m2o(this.data.partner_id);
    }
    get chips() {
        const chips = [];
        const size = m2o(this.data.size_id);
        const color = m2o(this.data.colorway_id);
        if (size) {
            chips.push({ icon: "fa-arrows-h", text: _t("Size %s", size.name) });
        }
        if (color) {
            chips.push({ icon: "fa-tint", text: color.name });
        }
        if (this.data.qty) {
            chips.push({ icon: "fa-cube", text: _t("%s pcs", this.data.qty) });
        }
        const user = m2o(this.data.user_id);
        if (user) {
            chips.push({ icon: "fa-user-o", text: user.name });
        }
        if (this.data.measure_count) {
            const fails = this.data.measure_fail_count;
            chips.push({
                icon: fails ? "fa-exclamation-triangle" : "fa-check",
                text: fails
                    ? _t("%s of %s out of tolerance", fails, this.data.measure_count)
                    : _t("%s measured, all in tolerance", this.data.measure_count),
                tone: fails ? "danger" : "ok",
            });
        }
        return chips;
    }

    get steps() {
        const state = this.data.state;
        const order = ["plan", "making", "sent", "decision"];
        const current = DECIDED.includes(state) ? 3 : order.indexOf(state);
        const decision = DECIDED.includes(state) ? this.label("state") : _t("Buyer's decision");
        const labels = [_t("Planned"), _t("In making"), _t("Sent to buyer"), decision];
        return order.map((key, index) => ({
            key,
            label: labels[index],
            status: index < current ? "done" : index === current ? (index === 3 ? state : "current") : "todo",
        }));
    }

    /** The one thing to know now: due in / late / waiting for comments / decided. */
    get badge() {
        const d = this.data;
        const today = DateTime.now().startOf("day");
        const days = (date) => Math.round(date.startOf("day").diff(today, "days").days);
        if (DECIDED.includes(d.state)) {
            return {
                tone: d.state === "rejected" ? "danger" : "ok",
                big: this.label("state"),
                small: d.comment_date ? _t("on %s", formatDate(d.comment_date)) : "",
                icon: d.state === "rejected" ? "fa-times-circle" : "fa-check-circle",
            };
        }
        if (d.state === "sent") {
            const waited = d.sent_date ? -days(d.sent_date) : 0;
            return {
                tone: waited > 7 ? "warning" : "info",
                big: waited > 0 ? _t("%s days", waited) : _t("Today"),
                small: _t("waiting for comments"),
                icon: "fa-paper-plane",
            };
        }
        if (!d.due_date) {
            return { tone: "muted", big: _t("No due date"), small: _t("set when the buyer needs it"), icon: "fa-calendar-o" };
        }
        const left = days(d.due_date);
        if (left < 0) {
            return { tone: "danger", big: _t("%s days late", -left), small: _t("was due %s", formatDate(d.due_date)), icon: "fa-exclamation-triangle" };
        }
        return {
            tone: left <= 3 ? "warning" : "ok",
            big: left === 0 ? _t("Due today") : _t("%s days left", left),
            small: _t("due %s", formatDate(d.due_date)),
            icon: "fa-clock-o",
        };
    }

    get timeline() {
        const d = this.data;
        return [
            { key: "request", label: _t("Requested"), date: d.request_date },
            { key: "due", label: _t("Due"), date: d.due_date, late: d.overdue },
            { key: "sent", label: _t("Sent"), date: d.sent_date },
            { key: "comments", label: _t("Comments"), date: d.comment_date },
        ].map((item) => ({ ...item, text: item.date ? formatDate(item.date) : "—" }));
    }

    async openTechpack() {
        if (this.techpack) {
            await this.action.doAction({
                type: "ir.actions.act_window",
                res_model: "tp.techpack",
                res_id: this.techpack.id,
                views: [[false, "form"]],
            });
        }
    }
    async copyAwb() {
        try {
            await navigator.clipboard.writeText(this.data.awb_no);
            this.notification.add(_t("AWB number copied"), { type: "success" });
        } catch {
            // no clipboard (http): nothing to do
        }
    }
}

registry.category("view_widgets").add("tp_sample_hero", {
    component: SampleHero,
    fieldDependencies: [
        { name: "name", type: "char" },
        { name: "sample_type", type: "selection" },
        { name: "round_no", type: "integer" },
        { name: "state", type: "selection" },
        { name: "techpack_id", type: "many2one" },
        { name: "partner_id", type: "many2one" },
        { name: "style_no", type: "char" },
        { name: "size_id", type: "many2one" },
        { name: "colorway_id", type: "many2one" },
        { name: "qty", type: "integer" },
        { name: "user_id", type: "many2one" },
        { name: "request_date", type: "date" },
        { name: "due_date", type: "date" },
        { name: "sent_date", type: "date" },
        { name: "comment_date", type: "date" },
        { name: "courier", type: "char" },
        { name: "awb_no", type: "char" },
        { name: "buyer_comments", type: "text" },
        { name: "overdue", type: "boolean" },
        { name: "image", type: "binary" },
        { name: "image_128", type: "binary" },
        { name: "write_date", type: "datetime" },
        { name: "measure_count", type: "integer" },
        { name: "measure_fail_count", type: "integer" },
    ],
});
