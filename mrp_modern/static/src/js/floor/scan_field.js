import { Component, onMounted, useRef } from "@odoo/owl";
import { scanBarcode } from "@web/core/barcode/barcode_dialog";
import { isBarcodeScannerSupported } from "@web/core/barcode/barcode_video_scanner";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Scan box of a Floor Transfer: a hand scanner types the production order's QR tag and Enter;
 * on a phone or tablet the camera button reads it. The value goes to the server, which adds the line.
 */
export class FloorScanField extends Component {
    static template = "mrp_modern.ScanField";
    static props = { ...standardFieldProps, placeholder: { type: String, optional: true } };

    setup() {
        this.input = useRef("input");
        this.canCamera = isBarcodeScannerSupported();
        onMounted(() => {
            if (!this.props.readonly) {
                this.input.el?.focus();
            }
        });
    }
    async submit(value) {
        value = (value || "").trim();
        if (!value) {
            return;
        }
        if (this.input.el) {
            this.input.el.value = "";
        }
        await this.props.record.update({ [this.props.name]: value });
        this.input.el?.focus();
    }
    onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            ev.stopPropagation();
            this.submit(ev.target.value);
        }
    }
    async useCamera() {
        try {
            const code = await scanBarcode(this.env);
            await this.submit(code);
        } catch {
            // closed without a code
        }
    }
}

registry.category("fields").add("mf_scan", {
    component: FloorScanField,
    supportedTypes: ["char"],
    extractProps: ({ attrs }) => ({ placeholder: attrs.placeholder }),
});
