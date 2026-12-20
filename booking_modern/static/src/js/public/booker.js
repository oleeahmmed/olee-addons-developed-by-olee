/** @odoo-module ignore **/
/* Public booking page: week strip, free times by part of the day, guest details. No framework. */
(function () {
    "use strict";

    const $ = (selector, root = document) => root.querySelector(selector);
    const embed = document.body.classList.contains("is-embed");

    async function rpc(route, params) {
        const response = await fetch(route, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ jsonrpc: "2.0", method: "call", params }),
        });
        const answer = await response.json();
        if (answer.error) {
            throw new Error(answer.error.message);
        }
        return answer.result;
    }

    /** Tell embed.js how tall the page is, and when something was booked. */
    function tellParent(message) {
        if (embed && window.parent !== window) {
            window.parent.postMessage({ source: "modern-booking", ...message }, "*");
        }
    }
    if (embed) {
        new ResizeObserver(() => tellParent({ height: Math.ceil($(".bkp-main").getBoundingClientRect().height) })).observe($(".bkp-main"));
    }

    function go(result) {
        if (result.external) {
            tellParent({ booked: true });
            (embed ? window.top : window).location.href = result.url;
        } else {
            window.location.href = result.url + (embed ? "?embed=1" : "");
        }
    }
    function showError(text) {
        const box = $("#bkp-error");
        box.textContent = text;
        box.hidden = !text;
    }

    // ------------------------------------------------------------------ "my booking" page
    const mine = $("#mybooking");
    if (mine) {
        tellParent({ booked: true });
        $("#bkp-cancel")?.addEventListener("click", async (ev) => {
            ev.target.disabled = true;
            try {
                const result = await rpc("/book/my/cancel", { token: mine.dataset.token, reason: $("#bkp-reason").value });
                if (result.error) {
                    showError(result.error);
                } else {
                    go(result);
                    return;
                }
            } catch (error) {
                showError(error.message);
            }
            ev.target.disabled = false;
        });
    }

    // ------------------------------------------------------------------ booker
    const root = $("#booker");
    if (!root) {
        return;
    }
    const config = JSON.parse(root.dataset.config);
    const L = config.labels;
    const state = { tz: guessTz(), duration: config.duration, week: null, day: null, slots: new Map(), next: false, start: null, request: 0 };

    function guessTz() {
        return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
    }
    function format(date, options, tz = state.tz) {
        try {
            return new Intl.DateTimeFormat(config.lang, { ...options, timeZone: tz }).format(date);
        } catch {
            return new Intl.DateTimeFormat("en", { ...options, timeZone: tz }).format(date);
        }
    }
    /** A moment as YYYY-MM-DD in the chosen timezone. */
    const dayKey = (date) => new Intl.DateTimeFormat("en-CA", { timeZone: state.tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(date);
    const hourOf = (date) => Number(new Intl.DateTimeFormat("en-GB", { timeZone: state.tz, hour: "2-digit", hourCycle: "h23" }).format(date));
    // calendar days are handled as UTC noon, so they never shift
    const asDate = (key) => new Date(`${key}T12:00:00Z`);
    const addDays = (key, n) => {
        const date = asDate(key);
        date.setUTCDate(date.getUTCDate() + n);
        return date.toISOString().slice(0, 10);
    };
    const today = () => dayKey(new Date());
    const monthStart = (key) => {
        const date = asDate(key);
        return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}-01`;
    };
    const shiftMonth = (key, amount) => {
        const date = asDate(key);
        date.setUTCMonth(date.getUTCMonth() + amount);
        return monthStart(date.toISOString().slice(0, 10));
    };

    function el(tag, attributes = {}, ...children) {
        const node = document.createElement(tag);
        for (const [name, value] of Object.entries(attributes)) {
            if (name === "onclick") {
                node.addEventListener("click", value);
            } else if (value !== false && value !== null) {
                node.setAttribute(name, value === true ? "" : value);
            }
        }
        node.append(...children);
        return node;
    }

    async function load(week, wantedDay = null) {
        state.week = monthStart(week < today() ? today() : week);
        const request = ++state.request;
        $("#bkp-slots").classList.add("is-loading");
        drawMonth();
        let result;
        try {
            result = await rpc("/book/slots", {
                host: config.host, type: config.type, day: state.week, tz: state.tz,
                duration: state.duration, days: 42, token: config.token || null,
            });
        } catch {
            result = null;
        }
        if (request !== state.request) {
            return; // the guest moved on to another week meanwhile
        }
        state.slots = new Map();
        for (const slot of result?.slots || []) {
            const when = new Date(slot.start);
            const key = dayKey(when);
            state.slots.set(key, [...(state.slots.get(key) || []), { ...slot, when }]);
        }
        state.next = result?.next;
        state.day = wantedDay && state.slots.has(wantedDay) ? wantedDay : [...state.slots.keys()][0] || null;
        $("#bkp-slots").classList.remove("is-loading");
        drawMonth(true);
        drawSlots(result === null);
    }

    function drawMonth(loaded = false) {
        const first = asDate(state.week);
        const offset = (first.getUTCDay() + 6) % 7;
        const gridStart = addDays(state.week, -offset);
        $("#bkp-range").textContent = format(first, { month: "long", year: "numeric" }, "UTC");
        $('[data-week="-1"]', root).disabled = state.week <= monthStart(today());
        const days = [];
        for (let i = 0; i < 42; i++) {
            const key = addDays(gridStart, i);
            const count = loaded ? (state.slots.get(key) || []).length : 0;
            const outside = key.slice(0, 7) !== state.week.slice(0, 7);
            days.push(
                el(
                    "button",
                    {
                        type: "button", class: `bkp-day${outside ? " is-outside" : ""}`, disabled: !count,
                        "aria-pressed": String(key === state.day && loaded),
                        onclick: () => { state.day = key; drawMonth(true); drawSlots(); },
                    },
                    el("span", {}, format(asDate(key), { day: "numeric" }, "UTC")),
                    el("small", {}, count ? L.free.replace("%s", count) : "")
                )
            );
        }
        $("#bkp-days").replaceChildren(...days);
    }

    function drawSlots(failed = false) {
        const box = $("#bkp-slots");
        if (failed) {
            box.replaceChildren(el("p", { class: "bkp-empty" }, L.error));
            return;
        }
        const slots = state.slots.get(state.day) || [];
        if (!slots.length) {
            const message = el("div", { class: "bkp-empty" }, el("p", {}, state.next ? L.none_week : L.none_ahead));
            if (state.next) {
                const next = state.next;
                message.append(el("button", { type: "button", class: "bkp-button", onclick: () => load(next, next) }, L.next_free));
            }
            box.replaceChildren(message);
            return;
        }
        const parts = [[L.morning, (h) => h < 12], [L.afternoon, (h) => h >= 12 && h < 17], [L.evening, (h) => h >= 17]];
        const heading = el("h3", {}, format(asDate(state.day), { weekday: "long", day: "numeric", month: "long" }, "UTC"));
        const groups = parts.map(([label, test]) => {
            const hits = slots.filter((slot) => test(hourOf(slot.when)));
            return hits.length
                ? el("div", { class: "bkp-part" }, el("h4", {}, label), el("div", { class: "bkp-times" }, ...hits.map(slotButton)))
                : "";
        });
        box.replaceChildren(heading, ...groups.filter(Boolean));
    }

    function slotButton(slot) {
        const button = el("button", { type: "button", class: "bkp-time", onclick: () => choose(slot) }, format(slot.when, { hour: "numeric", minute: "2-digit" }));
        if (config.showSeats) {
            button.append(el("small", {}, L.seats.replace("%s", slot.seats)));
        }
        return button;
    }

    function step(name) {
        for (const section of root.querySelectorAll("[data-step]")) {
            section.hidden = section.dataset.step !== name;
        }
    }
    function choose(slot) {
        state.start = slot.start;
        const long = { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" };
        $("#bkp-chosen").textContent = `${format(slot.when, long)}, ${state.duration} ${L.minutes}`;
        showError("");
        step("details");
        root.scrollIntoView({ block: "start" });
        ($("#bkp-form input") || $("#bkp-form button")).focus({ preventScroll: true });
    }

    // ------------------------------------------------------------------ events
    root.addEventListener("click", (ev) => {
        const week = ev.target.closest("[data-week]");
        if (week) {
            load(shiftMonth(state.week, Number(week.dataset.week)));
        } else if (ev.target.closest("[data-back]")) {
            step("time");
            load(state.week, state.day);
        }
    });
    root.addEventListener("change", (ev) => {
        if (ev.target.name === "duration") {
            state.duration = Number(ev.target.value);
            load(state.week, state.day);
        } else if (ev.target.id === "bkp-tz") {
            state.tz = ev.target.value;
            load(state.week);
        }
    });
    $("#bkp-form").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const form = ev.target;
        if (!form.reportValidity()) {
            return;
        }
        const guest = { tz: state.tz, answers: {} };
        for (const field of form.elements) {
            if (field.name.startsWith("q_")) {
                guest.answers[field.name.slice(2)] = field.type === "checkbox" ? field.checked : field.value;
            } else if (field.name) {
                guest[field.name] = field.value;
            }
        }
        const button = $('button[type="submit"]', form);
        button.disabled = true;
        showError("");
        try {
            const result = await rpc("/book/submit", {
                host: config.host, type: config.type, start: state.start, duration: state.duration, token: config.token || null, guest,
            });
            if (!result.error) {
                go(result);
                return;
            }
            showError(result.error);
        } catch {
            showError(L.error);
        }
        button.disabled = false;
    });

    const zones = Intl.supportedValuesOf ? Intl.supportedValuesOf("timeZone") : [];
    $("#bkp-tz").append(...[...new Set([state.tz, "UTC", ...zones])].map((zone) => el("option", { value: zone }, zone.replaceAll("_", " "))));
    $("#bkp-tz").value = state.tz;
    load(monthStart(today()));
})();
