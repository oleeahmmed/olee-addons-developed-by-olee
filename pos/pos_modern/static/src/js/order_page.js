import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formView } from "@web/views/form/form_view";
import { FormController } from "@web/views/form/form_controller";
import { PsAppBar, usePsFocus } from "./appbar";

/**
 * The register's app bar (Menu · Tables · Kitchen · Orders, full screen) on top of a POS
 * order. The order stays Odoo's own form page, so its buttons, tabs, chatter and the
 * shared form design keep working; full screen lays it over Odoo's sidebar and top bar,
 * like the Menu screen.
 */
export class PsOrderBar extends Component {
    static template = "pos_modern.OrderBar";
    static components = { PsAppBar };
    static props = { configId: { type: [Number, Boolean], optional: true } };

    setup() {
        this.orm = useService("orm");
        this.focus = usePsFocus();
        this.state = useState({ restaurant: false });
        onWillStart(async () => {
            if (this.props.configId) {
                const [cfg] = await this.orm
                    .read("pos.config", [this.props.configId], ["module_pos_restaurant"])
                    .catch(() => [{}]);
                this.state.restaurant = !!cfg?.module_pos_restaurant;
            }
        });
    }
}

export class PosOrderFormController extends FormController {
    setup() {
        super.setup();
        this.psFocus = usePsFocus();
    }

    get psFrame() {
        return !this.env.inDialog;
    }

    /** The bar component, read by the web.FormView extension (order_page.xml). */
    get psOrderBar() {
        return this.psFrame ? PsOrderBar : null;
    }

    get psConfigId() {
        const config = this.model.root?.data?.config_id;
        return (config && (config.id || config[0])) || false;
    }

    get className() {
        const result = super.className;
        if (this.psFrame) {
            result["pm-pos-frame"] = true;
            result["pm-pos-focus"] = this.psFocus.on;
        }
        return result;
    }
}

registry.category("views").add("pos_modern_order_form", {
    ...formView,
    Controller: PosOrderFormController,
});
