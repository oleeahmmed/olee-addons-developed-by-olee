# extra-addons — module map (use this, don't explore)

Odoo 19 Community custom addons. Git repo (origin `github.com/oleeahmmed/olee-addons-developed-by-olee`),
LF line endings. Addons path: `extra-addons/` and `extra-addons/pos/`. Never edit Odoo core.

## Shared design: `modern_theme/` (the ONE look; every app's styles live here)
- `static/src/scss/` — `tokens.scss` (`--mt-*`), `form.scss` (form page), `form_global.scss`,
  `list_shadcn.scss`, `kanban.scss`, `sidebar*.scss`, `chatter.scss`, `mobile.scss` (phones < 768px,
  loaded last), `apps/<app>.scss` + `apps/<app>.dark.scss` (crm, customer, employee, inventory,
  invoice, accounting, mrp, project, purchase, quality, sales, product, pos, pos_v3, pos_ui …).
- `static/src/js/app_kit/` — `list_page.js` (`ListPage`: client action wrapping a native view;
  `static types`, `prefix`, view memory in localStorage, phones open kanban), `summary_page.js`
  (`SummaryListPage` = header + filter tiles; `static pro = true` → full page design `.mt-pro` in
  `apps/sales.scss`: stat strip, one list card; tiles may set `amountField`), `native_view.js`,
  `smart_drawer.js`, `sale_pages.js`.
- `static/src/js/views/compact_form_head.js` (+ `.xml`) — form header; `js/sidebar/` — sidebar shell.
- Asset list order is in `__manifest__.py` (new scss/js files must be added there → `-u modern_theme`).

## App addons (menus, client actions, sidebar config, views — they ship NO stylesheet)
Same layout in each: `views/<app>_actions.xml` (client actions with `path`), `views/*_menus.xml`,
`views/<model>_views.xml` (xpath inherits), `static/src/js/pages/list_pages.js` (page classes),
`static/src/js/sidebar/sidebar.js` (menuIcons, order, badges), `models/`, `tests/`.

| addon | on top of | notes |
|---|---|---|
| `sales_modern` | sale_management, sale_stock, account, sales_team, mail, inventory_modern, customer_modern | 5-group sidebar (Overview, Sales Operations, Delivery & Fulfillment, Sales Team, Customer Management) + Configuration top bar, 10-question `sm.overview` dashboard, and `sm.*` models (`customer.{group,visit,complaint}`, `order.type`, `approval.{rule,request}`, `sales.target`, `commission.{plan,tier,generate}`, `commission`); styles `apps/sales.scss` |
| `sale_report_modern` | sales_modern, sale_stock, sale_margin, account | Sales ▸ Analysis & Reports (top bar): one page `js/report_page.js` (tag `sale_report_modern.report`), 10 target report presets + Returns/Invoices across 8 kinds (`order`, `performance`, `delivery`, `return`, `invoice`, `profitability`, `outstanding`, `forecast`) × details/summary, `models/sale_report_modern.py::get_report(kind, mode, filters)` (profitability gated to manager/accounting), Excel `controllers/main.py` (`/sale_report_modern/xlsx`); styles `apps/sales_report.scss` |
| `purchase_modern` | purchase | RFQs, POs, to-bill |
| `inventory_modern` | stock, product | receipts, deliveries, internal, stock, products (`products/directory_pages.js`) |
| `invoice_modern` | account | two home-screen apps: Invoicing (`account.menu_finance`, prefix `iv`) and Accounting (`invoice_modern.menu_acct_root`, prefix `ac`, `views/invoice_modern_accounting_menus.xml`, `sidebar/accounting_sidebar.js`, `pages/accounting_list_pages.js`) |
| `customer_modern` | contacts | contact directory (kanban classes `cu-dcard*`) |
| `crm_modern` | crm | biggest app addon: `js/{components,core,pages,sale,sidebar}` |
| `mrp_modern` | mrp, sale_mrp, barcodes | manufacturing |
| `project_modern`, `modern_hrm` | project; hr, attendance, time off | |
| `quality_modern` | stock, mrp, hr | garment QC, own models `qm.*` (below) |
| `techpack_modern` | modern_theme, product, uom, sale, quality_modern, purchase_stock, mrp, sale_mrp, crm, sale_crm | garment Tech Pack app, prefix `tp`: `tp.techpack` (style, spec sheet = Json `spec_sheet` {rows:[…values:{size id: v}]} edited by widget `tp_spec_sheet` (`js/fields/spec_sheet.js`), BOM `tp.bom.line`, operations with SMV `tp.operation`, colourways / lab dips, artwork, packing, FOB costing CM = SMV×CPM×12÷eff, revisions via `origin_id`), samples `tp.sample`; library `data/library.xml` (generated: garment types with POM / ops / BOM templates, size ranges, machines); PDFs `report/techpack_reports.xml`; quality plan from the spec sheet (`models/tp_quality.py` → `qm.plan.measure_ids`); form heads `fields/techpack_hero.js`, `fields/sample_hero.js`; merchandising: colour × size breakdown Json `breakdown` + widget `tp_breakdown` (`models/tp_breakdown.py`, sets colourway qty / order qty), knit fabric calculator + price per kg on `tp.bom.line` (dialog `tp_bom_line_view_form_fabric`), line plan / operation bulletin (`models/tp_line_plan.py`, HTML report: wkhtmltopdf cannot draw Bangla on Windows), TNA `tp.tna.template` / `tp.tna.line` (`models/tp_tna.py`, planned back from ex-factory, auto-done from lab dips / samples / approval, path `techpack-tna`), sample measurements `tp.sample.measure`; styles `apps/techpack.scss` |
| `commercial_modern` | sale, purchase, account | garment export commercial, prefix `cm`: master LC / sales contract `cm.export.lc` (+ amendments, BTB limit %, position: shipped / balance / realized), supplier PI `cm.pi` (↔ `purchase.order.cm_pi_ids`), back-to-back LC `cm.btb.lc` (limit checked in `_check_limit`, maturity = acceptance + tenor), UD / UP `cm.ud`, export invoice / shipment `cm.export.invoice` (+ lines: EXP, B/L, COO, bank submission, realization; "Load from Orders"; Odoo customer invoice linked to SO lines), cash incentive `cm.incentive.claim`; `sale.order.cm_export_lc_id`; bank branch / AD code on `res.bank`; PDFs commercial invoice + packing list `report/commercial_reports.xml`; pages `js/pages/list_pages.js` |
| `production_modern` | techpack_modern, quality_modern, commercial_modern, stock, mrp, hr | Garment Production app, prefix `gp`: floors on `stock.location.gp_floor` (fabric / trims store + finished goods inside WH/Stock, cutting / sewing / finishing beside it, `_gp_ensure_floors`), fabric rolls = `stock.lot` (`gp_*` shade / width / GSM / length / weight entered on receipt move lines, 4-point from `qm.inspection.roll.gp_lot_id`), fabric materials tracked by lot, store requisition `gp.requisition` → internal transfer (counts as issued on `tp.booking.line`, override `_issued_quantities` in `models/techpack.py`), cutting `gp.cutting` (marker, `gp.cutting.ratio`, lay `gp.cutting.lay`, consumption vs tech pack), bundles `gp.bundle` (per roll shade × size, numbered pieces); PDFs bundle cards (Code128) + lay sheet `report/production_reports.xml`; sewing `models/gp_sewing.py`: lines = `qm.line` (+ `gp_operators` / `gp_helpers` / hours / `gp_output_mode` scan·manual·both), line plan `gp.line.plan` (target = manpower×60×eff÷SMV), board `gp.sewing.board` per line × day × style with hours `gp.sewing.hour` (`qty_scan` + `qty_manual`), bundle scans `gp.sewing.output` (`gp_scan` in/out, undo), scan station `js/pages/scan_station.js` + `xml/scan_station.xml` (path `sewing-scan`, styles `apps/production.scss`; also "Finishing" / "Carton" scans), DHU from end-line `qm.inspection`; finishing `gp.finishing.entry` (process receive / trim / iron / fold / poly, `models/gp_finishing.py`); packing `models/gp_packing.py`: `gp.packing.list` → cartons `gp.carton` + `gp.carton.line` by assortment (`_gp_plan_cartons`), `action_ship` fills the SO delivery, picking done → shipped; PDFs packing list + carton labels `report/packing_reports.xml`; export invoice from packing lists `models/commercial.py` (`cm.export.invoice.gp_packing_list_ids`, `action_gp_load_packing`: line per SO line with pieces, cartons / CTN range, N.W., G.W., CBM) |
| `booking_modern` | calendar, mail, contacts | public booking pages (app “Booking”, prefix `bk`): page per host `bk.profile` → meeting types `bk.event.type` (free times `_free_slots`, buffers, limits, seats, window), availability `bk.schedule` (weekly hours + date overrides, own timezone), `bk.booking` (`_book` / `_move` / `_cancel`, ↔ `calendar.event` both ways, `_reserve` serializes on `bk.profile.booking_stamp`), webhooks `bk.webhook` + queue `bk.webhook.call` (cron). Public routes `/book/…` (`controllers/main.py`, sudo: return only guest-visible data), own bundle `booking_modern.assets_public` (`js/public/booker.js`, styles `apps/booking_public.scss`), embed script `static/embed/embed.js` |
| `modern_reports` | account, sale, purchase, stock, mrp | print design (below) |
| `modern_maintenance` | maintenance, stock_maintenance | inside Odoo's Maintenance app; prefix `mx`. Machine Desk `js/pages/desk.js` + `models/mx_desk.py` (path `maintenance-desk`), breakdown downtime / machine status in `models/maintenance.py`, problems `mx.problem`, MTTR/MTBF in minutes/hours on equipment, QR sticker `report/machine_qr.xml` → `/mx/m/<id>` (controllers), spare parts `mx.part.line` on requests (“Issue parts” = done stock move to “Maintenance consumption”, `models/maintenance_parts.py`), needle register `mx.needle` (`models/mx_needle.py`, new needle only against the old one, piece missing → garments held until metal detector, path `needle-register`); styles `apps/maintenance.scss` |

## Garment layer (generic addons stay generic)
`sales_modern`, `purchase_modern`, `inventory_modern`, `invoice_modern`, `customer_modern`, `mrp_modern`
carry NO garment fields: they must work for any business. Garment fields on Odoo models live in the
garment addons: `techpack_modern` (`models/garment_*.py`, views `views/garment_views.xml`: `tp_*` fields on
product.template / res.partner / sale.order (+ `tp.shipment.schedule`) / purchase.order; style variants
colour × size + variant codes and Odoo BOM per 100 pcs `models/tp_erp.py`; material booking `tp.booking`
→ purchase orders + material status `models/tp_booking.py`; SO confirm → job no., TNA, quality plan; order analytic account + P&L `models/garment_analytic.py`; CRM inquiry funnel
`crm.lead.tp_funnel_stage` inquiry → costing → quoted → ordered / lost `models/garment_crm.py`),
`commercial_modern` (LC / export), `production_modern` (store, cutting, sewing, finishing, packing, shipment), `quality_modern`,
`modern_maintenance`.

## `quality_modern` (prefix `qm`)
Garment order-to-shipment flow in 9 steps: `qm.plan` (step 1, buyer requirements copied from a
`qm.standard`: AQL, tests, checklist, defect criteria, measurement chart) → one model `qm.inspection`
with `stage` incoming / fabric / cutting / inline / endline / finishing / final / packing
(`models/constants.py`, judging rules in `_judge`, closing checks `_check_can_close`), lines in
`qm_inspection_lines.py`, alerts `qm.alert` (auto on a failed inspection; scrap / return / rework).
AQL tables `models/aql.py`. Compliance beside the flow (`models/qm_compliance.py`, views `qm_compliance_views.xml`):
metal detector log `qm.metal.check`, third-party inspections `qm.third.party`, compliance audits `qm.audit` + findings / CAP
`qm.audit.finding`; failures open a `qm.alert`. Delivery held until final + packing pass (`block_shipment`, `stock_picking.py`).
Pages: overview `js/pages/overview.js` (path `quality`), plans and one page per stage (`list_pages.js`),
flow widget `qm_flow` (`fields/flow_field.js`). Tests `tests/test_quality.py`.
QWeb reports: a falsy `t-out` drops the whole element in Odoo 19 → use `x or ''` in `<td>`.
SCSS: libsass reads `min()/max()` as Sass functions → no mixed units inside them.

## `modern_reports`
One QWeb document `report/layout.xml` fed by `<model>._mr_values()` (`models/document_mixin.py`);
style options `models/res_company.py::_mr_style`; CSS `static/src/scss/modern_reports.scss`.
wkhtmltopdf = old WebKit: tables only, no CSS variables / grid / flex gap.

## `pos/` (see `pos/README.md` for which shop gets which addon)
`pos_modern` = core (counter `js/counter/`, menu screen `js/menu.js` + `xml/menu.xml` + `models/pos_menu.py`,
app bar `appbar.js`, order page in POS frame `order_page.js`, `models/pos_counter.py`, `pos_order.py`).
Verticals each with one `js/<vertical>.js` + `drawer_forms.js`: `pos_bd_payment`, `l10n_bd_pos`,
`pos_pharmacy`, `pos_restaurant_bd`, `pos_retail_bd`, `pos_clothes`, `pos_bakery`; plus `pos_reports`,
`pos_ui_pro`. Styles: `modern_theme/static/src/scss/apps/pos*.scss`.

## Conventions
- Inherit views with xpath; restyle with `--mt-*` tokens; keep Odoo models, rights, menus, features.
- Beat theme rules with `:not(#id)` weight, not long selector chains.
- Form styles are scoped `html[data-mt-theme] .o_web_client > .o_action_manager > .o_form_view…`:
  a form embedded inside a client action loses them → use a `js_class` on the normal form instead.
- QWeb in kanban: no globals (`Boolean`, `Math`…) inside `t-esc` / `t-if`.
- Odoo 19: `models.Constraint(...)`; AutoComplete `sources=[{options: async (term) => [...]}]`.
- Sequences live in `noupdate` data; bump the manifest `version` when data/migrations change.
- One addon per job: no bridge addons — put the integration in the main addon (add the dependency).
