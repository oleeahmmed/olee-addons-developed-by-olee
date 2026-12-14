import { Component, markup, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { printReceipt, receiptDesign, receiptPaper, renderReceipt } from "./print";

/**
 * Bill preview: the paid bill as it will print, in the shop's design (Counter settings ▸
 * Receipt ▸ Bill design). The cashier can switch to the other design for this one bill
 * (a customer asks for a full invoice, or a quick slip), or print a gift receipt.
 */
export class PsBillPreview extends Component {
    static template = "pos_modern.BillPreview";
    static components = { Dialog };
    static props = {
        receipt: { type: Object, optional: true },
        orderId: { type: Number, optional: true },
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ receipt: this.props.receipt || null, design: "standard", gift: false });
        onWillStart(async () => {
            if (!this.state.receipt && this.props.orderId) {
                this.state.receipt = await this.orm.call("pos.order", "pos_modern_receipt", [[this.props.orderId]]);
            }
            this.state.design = receiptDesign(this.state.receipt);
        });
    }
    get designs() {
        return [
            { key: "standard", label: _t("Standard receipt") },
            { key: "invoice", label: _t("Invoice bill") },
        ];
    }
    get paper() {
        return receiptPaper(this.state.receipt, this.state.design);
    }
    get html() {
        return markup(renderReceipt(this.state.receipt, { design: this.state.design, gift: this.state.gift }));
    }
    setDesign(key) {
        this.state.design = key;
        if (key === "invoice") {
            this.state.gift = false;
        }
    }
    print() {
        printReceipt(this.state.receipt, { design: this.state.design, gift: this.state.gift });
    }
}

// Order form ▸ "Print bill" (pos.order.action_pos_modern_print_bill)
registry.category("actions").add("pos_modern.bill_preview", (env, action) => {
    const orderId = action.params?.order_id;
    if (orderId) {
        env.services.dialog.add(PsBillPreview, { orderId });
    }
});
