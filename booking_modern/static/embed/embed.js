/* Modern Booking on another website:
 *   <div data-booking="host/meeting"></div>                  the page, inline
 *   <button data-booking-popup="host/meeting">Book</button>  the page, in a pop-up
 *   <script src="https://your-odoo/booking_modern/static/embed/embed.js" async></script>
 * A "modern-booking:booked" event is sent on document when a guest has booked. */
(function () {
    "use strict";
    if (window.__modernBooking) {
        return;
    }
    window.__modernBooking = true;
    const origin = new URL(document.currentScript.src).origin;

    function frame(path) {
        const iframe = document.createElement("iframe");
        iframe.src = `${origin}/book/${path.split("/").map(encodeURIComponent).join("/")}?embed=1`;
        iframe.title = "Booking";
        iframe.style.cssText = "width:100%;height:640px;border:0;display:block;color-scheme:light";
        return iframe;
    }

    window.addEventListener("message", (ev) => {
        if (ev.origin !== origin || ev.data?.source !== "modern-booking") {
            return;
        }
        for (const iframe of document.querySelectorAll("iframe")) {
            if (iframe.contentWindow === ev.source && ev.data.height) {
                iframe.style.height = `${ev.data.height}px`;
            }
        }
        if (ev.data.booked) {
            document.dispatchEvent(new CustomEvent("modern-booking:booked"));
        }
    });

    function popup(path) {
        const dialog = document.createElement("dialog");
        dialog.style.cssText = "width:min(46rem,94vw);max-height:92vh;padding:0;border:0;border-radius:14px;overflow:auto";
        const close = document.createElement("button");
        close.type = "button";
        close.textContent = "×";
        close.setAttribute("aria-label", "Close");
        close.style.cssText = "position:absolute;top:8px;right:10px;width:36px;height:36px;border:0;background:none;font-size:24px;cursor:pointer;z-index:1";
        close.addEventListener("click", () => dialog.close());
        dialog.addEventListener("close", () => dialog.remove());
        dialog.append(close, frame(path));
        document.body.append(dialog);
        dialog.showModal();
    }

    function start() {
        for (const box of document.querySelectorAll("[data-booking]")) {
            box.replaceChildren(frame(box.dataset.booking));
        }
        document.addEventListener("click", (ev) => {
            const button = ev.target.closest?.("[data-booking-popup]");
            if (button) {
                ev.preventDefault();
                popup(button.dataset.bookingPopup);
            }
        });
    }
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }
})();
