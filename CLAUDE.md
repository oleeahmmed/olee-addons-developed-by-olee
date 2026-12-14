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
  (`SummaryListPage` = header + filter tiles), `native_view.js`, `smart_drawer.js`, `sale_pages.js`.
- `static/src/js/views/compact_form_head.js` (+ `.xml`) — form header; `js/sidebar/` — sidebar shell.
- Asset list order is in `__manifest__.py` (new scss/js files must be added there → `-u modern_theme`).

## App addons (menus, client actions, sidebar config, views — they ship NO stylesheet)
Same layout in each: `views/<app>_actions.xml` (client actions with `path`), `views/*_menus.xml`,
`views/<model>_views.xml` (xpath inherits), `static/src/js/pages/list_pages.js` (page classes),
`static/src/js/sidebar/sidebar.js` (menuIcons, order, badges), `models/`, `tests/`.

| addon | on top of | notes |
|---|---|---|
| `sales_modern` | sale_management | quotations / orders / to-invoice pages, `fields/order_hero.js` |
| `purchase_modern` | purchase | RFQs, POs, to-bill |
| `inventory_modern` | stock, product | receipts, deliveries, internal, stock, products (`products/directory_pages.js`) |
| `invoice_modern` | account | invoices, bills, `pages/accounting_list_pages.js` |
| `customer_modern` | contacts | contact directory (kanban classes `cu-dcard*`) |
| `crm_modern` | crm | biggest app addon: `js/{components,core,pages,sale,sidebar}` |
| `mrp_modern` | mrp, sale_mrp, barcodes | manufacturing |
| `project_modern`, `modern_hrm` | project; hr, attendance, time off | |
| `quality_modern` | stock, mrp, hr | garment QC, own models `qm.*` (below) |
| `modern_reports` | account, sale, purchase, stock, mrp | print design (below) |
| `modern_maintenance` | maintenance | inside Odoo's Maintenance app; prefix `mx`. Machine Desk `js/pages/desk.js` + `models/mx_desk.py` (path `maintenance-desk`), breakdown downtime / machine status in `models/maintenance.py`, problems `mx.problem`, MTTR/MTBF in minutes/hours on equipment, QR sticker `report/machine_qr.xml` → `/mx/m/<id>` (controllers); styles `apps/maintenance.scss` |
| `modern_maintenance_stock` | modern_maintenance, stock_maintenance (auto_install) | spare parts `mx.part.line` on requests, “Issue parts” = done stock move to “Maintenance consumption”, parts cost per machine |

## `quality_modern` (prefix `qm`)
AQL inspections (ISO 2859-1 in `models/aql.py`), inline/end-line DHU, fabric 4-point, control points →
checks on pickings / MOs (block only if `block_validation`; test types incl. picture; frequency all /
random / periodic / manual), alerts with CAPA + disposition (rework activity, `stock.scrap.qm_alert_id`, return wizard). Floor QC:
`qm_tls.py` (traffic light), `qm_endline.py` (hourly end-line), `qm_needle.py` (needle log + metal
check). `qm_quick.py` + `js/pages/quick_entry.js` = one-tap Quick Entry screen (path `quality-quick`).
Views `views/qm_*_views.xml`; tests `tests/test_quality.py`, `tests/test_floor.py`.
QWeb reports: a falsy `t-out` drops the whole element in Odoo 19 → use `x or ''` in `<td>`.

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
