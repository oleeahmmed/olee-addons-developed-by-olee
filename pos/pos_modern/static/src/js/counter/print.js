import { formatCurrency } from "@web/core/currency";
import { registry } from "@web/core/registry";
import { renderToString } from "@web/core/utils/render";
import { code128DataUrl } from "./code128";

/**
 * Thermal receipt printing from the browser (58 / 80 mm or A4).
 *
 * The receipt is rendered from an OWL template (pos_modern.Receipt, which shop addons
 * extend with t-inherit) into #ps-print-root, and the page is printed. Modern Theme's
 * POS stylesheet (modern_theme/static/src/scss/apps/pos.scss) hides everything else
 * while printing and sizes the page to the paper (CSS named pages ps-receipt-58/80).
 *
 * Set the receipt printer as the browser's default printer (or use Chrome's
 * --kiosk-printing) to print with no dialog.
 */
/**
 * Text filters applied to every number printed on a receipt: (text, receipt) => text.
 * l10n_bd_pos adds one that writes Bangla digits.
 */
export const receiptFormatters = registry.category("pos_modern.receipt_formatters");

function formatText(text, receipt) {
    let out = String(text);
    for (const fn of receiptFormatters.getAll()) {
        out = fn(out, receipt || {});
    }
    return out;
}

export function receiptMoney(currencyId, receipt = null) {
    return (value, symbol = false) =>
        formatText(formatCurrency(value || 0, currencyId, symbol ? {} : { noSymbol: true }), receipt);
}

export function receiptNum(receipt = null) {
    return (value) => formatText(Math.round((Number(value) || 0) * 1000) / 1000, receipt);
}

export function printTemplate(template, context, width = "80") {
    const html = renderToString(template, context);
    printHtml(html, width);
}

export function printHtml(html, width = "80") {
    let root = document.getElementById("ps-print-root");
    if (!root) {
        root = document.createElement("div");
        root.id = "ps-print-root";
        document.body.appendChild(root);
    }
    root.className = `ps-print-root ps-print-${width || "80"}`;
    root.innerHTML = html;
    document.body.classList.add("ps-printing");
    let cleaned = false;
    const done = () => {
        if (cleaned) {
            return;
        }
        cleaned = true;
        document.body.classList.remove("ps-printing");
        root.innerHTML = "";
        window.removeEventListener("afterprint", done);
    };
    window.addEventListener("afterprint", done);
    // give the browser one frame to lay the receipt out (images: logo)
    setTimeout(() => {
        try {
            window.print();
        } finally {
            setTimeout(done, 500);
        }
    }, 60);
}

/** Design of a bill: "standard" (thermal receipt) or "invoice" (full invoice bill). */
export function receiptDesign(data, design = false) {
    return design || data?.design || (data?.normal_bill ? "invoice" : "standard");
}

/** Paper of a bill in a design: 58 / 80 (thermal) or a4 / a5 / 80 for the invoice bill. */
export function receiptPaper(data, design = false) {
    if (receiptDesign(data, design) === "invoice") {
        return data?.invoice_paper || "a4";
    }
    // an old receipt saved offline with the A4 normal bill carried "a4" as its width
    return data?.normal_bill && !data?.invoice_paper ? "80" : data?.width || "80";
}

function receiptContext(data, { design = false, gift = false, ...extra } = {}) {
    design = receiptDesign(data, design);
    return {
        template: design === "invoice" ? "pos_modern.NormalBill" : "pos_modern.Receipt",
        paper: receiptPaper(data, design),
        context: {
            r: data,
            money: receiptMoney(data.currency_id, data),
            num: receiptNum(data),
            paper: receiptPaper(data, design),
            // bill number barcode (Counter settings ▸ Receipt ▸ Bill number barcode)
            barcode: data.show_barcode && data.ref ? code128DataUrl(data.ref) : "",
            gift: design === "standard" && !!gift,
            ...extra,
        },
    };
}

/** The bill as HTML (preview on screen). */
export function renderReceipt(data, options = {}) {
    const { template, context } = receiptContext(data, options);
    return renderToString(template, context);
}

/**
 * Print a bill. options.design overrides the shop's design for this print ("standard" /
 * "invoice"); options.gift prints the standard receipt without prices.
 */
export function printReceipt(data, options = {}) {
    const { template, context, paper } = receiptContext(data, options);
    printTemplate(template, context, paper);
}

export function printSessionReport(report) {
    printTemplate(
        "pos_modern.SessionReport",
        { r: report, money: receiptMoney(report.currency_id, report), num: receiptNum(report) },
        report.width
    );
}
