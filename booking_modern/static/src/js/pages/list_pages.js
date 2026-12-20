import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SummaryListPage } from "@modern_theme/js/app_kit/summary_page";

const { DateTime } = luxon;

/** Pages of Modern Booking: the shared page of modern_theme (header, tiles that filter) over bk.* views. */
const local = (value) => DateTime.fromSQL(value, { zone: "utc" }).toLocal();
const open = (r) => r.state === "pending" || r.state === "confirmed";
const hours = (rows) => Math.round((rows.reduce((s, r) => s + (r.duration || 0), 0) / 60) * 10) / 10;

class BookingsPage extends SummaryListPage {
    static title = _t("Bookings");
    static subtitle = _t("Who booked a time with you, and what waits for your answer");
    static icon = "fa-calendar-check-o";
    static emptyTitle = _t("No booking yet");
    static emptyText = _t("Share the link of a meeting type: every booking arrives here and in your calendar.");
    static cssPrefix = "bk";
    static pro = true;
    static storagePrefix = "booking_modern";
    static resModel = "bk.booking";
    static prefix = "booking";
    static types = ["list", "kanban", "calendar"];
    static allowCreate = false;
    static states = ["pending", "confirmed", "rejected", "cancelled"];
    static statFields = ["start", "stop", "duration", "no_show"];
    static tileNote = (rows) => _t("%s hours", hours(rows));
    static tiles = [
        {
            key: "all", label: _t("Upcoming"), icon: "fa-calendar-check-o", tone: "ink",
            domain: (now) => [["state", "in", ["pending", "confirmed"]], ["stop", ">=", serializeDateTime(now)]],
            test: (r, now) => open(r) && local(r.stop) >= now,
        },
        { key: "pending", label: _t("To confirm"), icon: "fa-bell", tone: "warning", domain: () => [["state", "=", "pending"]], test: (r) => r.state === "pending" },
        {
            key: "today", label: _t("Today"), icon: "fa-sun-o", tone: "info",
            domain: (now) => [["state", "in", ["pending", "confirmed"]], ["start", ">=", serializeDateTime(now.startOf("day"))], ["start", "<=", serializeDateTime(now.endOf("day"))]],
            test: (r, now) => open(r) && local(r.start).hasSame(now, "day"),
        },
        {
            key: "past", label: _t("Past"), icon: "fa-history", tone: "success",
            domain: (now) => [["state", "=", "confirmed"], ["stop", "<", serializeDateTime(now)]],
            test: (r, now) => r.state === "confirmed" && local(r.stop) < now,
        },
        { key: "cancelled", label: _t("Cancelled"), icon: "fa-times-circle-o", tone: "muted", domain: () => [["state", "in", ["cancelled", "rejected"]]], test: (r) => !open(r) },
    ];
}

class EventTypesPage extends SummaryListPage {
    static title = _t("Meeting Types");
    static subtitle = _t("What people can book: length, place, rules — each with its own link");
    static icon = "fa-clock-o";
    static newLabel = _t("New meeting type");
    static emptyTitle = _t("No meeting type yet");
    static emptyText = _t("Open “My Booking Page” first, then add what people can book with you.");
    static cssPrefix = "bk";
    static pro = true;
    static storagePrefix = "booking_modern";
    static resModel = "bk.event.type";
    static prefix = "event_type";
    static types = ["list", "kanban"];
    static stateField = "active";
    static states = [true];
    static statFields = ["hidden", "booking_count"];
    static tileNote = (rows) => _t("%s bookings", rows.reduce((s, r) => s + r.booking_count, 0));
    static tiles = [
        { key: "all", label: _t("All"), icon: "fa-clock-o", tone: "ink" },
        { key: "listed", label: _t("On the page"), icon: "fa-globe", tone: "success", domain: () => [["hidden", "=", false]], test: (r) => !r.hidden },
        { key: "hidden", label: _t("Secret link"), icon: "fa-eye-slash", tone: "muted", domain: () => [["hidden", "=", true]], test: (r) => r.hidden },
    ];
}

const actions = registry.category("actions");
actions.add("booking_modern.bookings", BookingsPage);
actions.add("booking_modern.event_types", EventTypesPage);
