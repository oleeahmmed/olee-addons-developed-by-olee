/**
 * Barcodes drawn in the browser as SVG data URLs: Code 128 (set B) for the bill number of
 * the receipt / invoice bill, EAN-13 (or Code 128) for the product labels. No server round trip, so it prints offline too and does not
 * depend on the server's image backend. Return / Exchange scans it (pos_reference).
 */
const PATTERNS = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
];
const START_B = 104;
const STOP = 106;

/** Symbol values of a text in Code 128 set B (printable ASCII; others become "?"). */
export function code128Values(text) {
    const values = [START_B];
    for (const ch of String(text)) {
        const code = ch.charCodeAt(0);
        values.push(code >= 32 && code <= 127 ? code - 32 : 31);
    }
    const check = values.reduce((sum, v, i) => sum + (i ? v * i : v), 0) % 103;
    values.push(check, STOP);
    return values;
}

/** SVG markup of the barcode (bars only, quiet zones included). */
export function code128Svg(text, height = 40) {
    const quiet = 10;
    let x = quiet;
    let bars = "";
    for (const value of code128Values(text)) {
        const widths = PATTERNS[value];
        for (let i = 0; i < widths.length; i++) {
            const w = Number(widths[i]);
            if (i % 2 === 0) {
                bars += `<rect x="${x}" y="0" width="${w}" height="${height}"/>`;
            }
            x += w;
        }
    }
    const width = x + quiet;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" shape-rendering="crispEdges"><rect width="${width}" height="${height}" fill="#fff"/><g fill="#000">${bars}</g></svg>`;
}

/** Data URL for an <img src>. */
export function code128DataUrl(text, height = 40) {
    return text ? "data:image/svg+xml;charset=utf-8," + encodeURIComponent(code128Svg(text, height)) : "";
}

// ---------------------------------------------------------------- EAN-13 (product labels)
const EAN_L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"];
const EAN_PARITY = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLG", "LGLGLL", "LGLGGL", "LGGLGL"];
const flip = (bits) => [...bits].map((b) => (b === "1" ? "0" : "1")).join("");

/** True for 13 digits with a right check digit. */
export function isEan13(code) {
    if (!/^\d{13}$/.test(String(code))) {
        return false;
    }
    const d = [...String(code)].map(Number);
    const sum = d.slice(0, 12).reduce((s, v, i) => s + v * (i % 2 ? 3 : 1), 0);
    return (10 - (sum % 10)) % 10 === d[12];
}

/** The 95 modules of an EAN-13 ("1" = bar) and which of them are the longer guard bars. */
export function ean13Modules(code) {
    const d = [...String(code)].map(Number);
    const parity = EAN_PARITY[d[0]];
    let bits = "101";
    for (let i = 1; i <= 6; i++) {
        const l = EAN_L[d[i]];
        bits += parity[i - 1] === "L" ? l : [...flip(l)].reverse().join("");
    }
    bits += "01010";
    for (let i = 7; i <= 12; i++) {
        bits += flip(EAN_L[d[i]]);
    }
    bits += "101";
    const guard = (i) => i < 3 || (i >= 45 && i < 50) || i >= 92;
    return { bits, guard };
}

export function ean13Svg(code, height = 40) {
    const { bits, guard } = ean13Modules(code);
    const quiet = 9;
    const barH = Math.round(height * 0.9);
    let rects = "";
    for (let i = 0; i < bits.length; i++) {
        if (bits[i] === "1") {
            rects += `<rect x="${quiet + i}" y="0" width="1" height="${guard(i) ? height : barH}"/>`;
        }
    }
    const width = bits.length + 2 * quiet;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" shape-rendering="crispEdges"><rect width="${width}" height="${height}" fill="#fff"/><g fill="#000">${rects}</g></svg>`;
}

/** Any code for a label: EAN-13 when it is one, Code 128 otherwise. */
export function barcodeDataUrl(code, height = 40) {
    if (!code) {
        return "";
    }
    const svg = isEan13(code) ? ean13Svg(code, height) : code128Svg(code, height);
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
}
