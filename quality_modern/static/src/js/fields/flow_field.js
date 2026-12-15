import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

export const STATUS_LABELS = {
    todo: _t("Not started"),
    progress: _t("In progress"),
    pass: _t("Passed"),
    fail: _t("Failed"),
};

/**
 * The 9 steps of an order on its quality plan (qm.plan flow_data): each step shows its
 * status, what its inspections found, and opens them (or starts the first one).
 */
export class QualityFlowField extends Component {
    static template = "quality_modern.FlowField";
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
    }

    get steps() {
        return this.props.record.data[this.props.name] || [];
    }
    get passedCount() {
        return this.steps.filter((s) => s.status === "pass").length;
    }
    get closed() {
        return ["done", "cancel"].includes(this.props.record.data.state);
    }
    statusLabel(status) {
        return STATUS_LABELS[status] || "";
    }

    async ensureSaved() {
        const record = this.props.record;
        if (record.isNew || record.dirty) {
            const saved = await record.save();
            if (!saved) {
                return false;
            }
        }
        return record.resId;
    }
    async open(step) {
        if (step.key === "plan") {
            return;
        }
        const resId = await this.ensureSaved();
        if (!resId) {
            return;
        }
        const action = await this.orm.call("qm.plan", "action_open_stage", [[resId], step.key]);
        if (action) {
            await this.action.doAction(action);
        }
    }
    async create(step) {
        const resId = await this.ensureSaved();
        if (!resId) {
            return;
        }
        const action = await this.orm.call("qm.plan", "action_new_inspection", [[resId], step.key]);
        await this.action.doAction(action);
    }
}

registry.category("fields").add("qm_flow", {
    component: QualityFlowField,
    displayName: _t("Quality flow"),
    supportedTypes: ["json"],
});
