# extra-addons — notes for Claude (read this first, skip broad exploration)

Odoo 19 Community, Windows install at `E:\odoo19`. Git repo, origin
`github.com/oleeahmmed/olee-addons-developed-by-olee`. Files use CRLF line endings.

## Layout
- `modern_theme/` — the ONE shared look (shadcn/ui tokens, sidebar, top bar, forms, kanban).
  Every app's styles live here: `static/src/scss/apps/<app>.scss` (+ `<app>.dark.scss`).
  Shared JS kit: `static/src/js/app_kit/` (`ListPage`, `NativeView`, `openFullForm`).
  Form page design: `scss/form.scss`, `scss/form_global.scss`, `js/views/compact_form_head.js`.
- `<app>_modern/` (crm, sales, purchase, inventory, invoice, mrp, project, customer, modern_hrm):
  menus, client actions, sidebar config, views. They ship NO stylesheet.
- `pos/` — POS addons (separate addons path entry).
- `PRODUCT.md` — product brief (presentation-only, no core edits, shadcn look). Follow it.

## Contacts app (`customer_modern`)
- Pages = client actions `customer_modern.action_{contacts,companies,people,customers,vendors}`,
  classes in `static/src/js/pages/list_pages.js` (template `customer_modern.DirectoryPage`
  in `static/src/xml/directory.xml`: header + tabs with counts, then Odoo's own views).
- Views: `views/res_partner_views.xml` — directory kanban `res_partner_kanban_directory`,
  profile form `view_partner_form_profile` (primary copy of `base.view_partner_form`).
  Picked in `models/res_partner.py::customer_modern_view_ids`.
- Widgets: `static/src/js/directory/widgets.js` (`cu_directory_stats`, `cu_profile_meta`,
  `cu_profile_actions`).
- Styles: `modern_theme/static/src/scss/apps/customer.scss` — sections: page scroll,
  header, card grid, card, profile (top-bar tiles, two-section sheet, container queries).

## Conventions
- Never edit Odoo core; inherit views (xpath), restyle with tokens `--mt-*`.
- Beat theme rules with `:not(#id)` weight, not long selector chains.
- QWeb in kanban: no globals (`Boolean`, `Math`…) inside `t-esc`/`t-if`.
- Odoo kanban fields without a widget render as plain `<span>`, not `.o_field_widget`.

## Run / upgrade (Windows)
```
venv\Scripts\python.exe odoo-src\odoo-bin -c odoo-local.conf -u customer_modern --stop-after-init
```
SCSS/JS changes need only a hard refresh (Ctrl+Shift+R); XML views/Python need `-u <module>`.
Ports: 8069 `odoo-local.conf` (db odoo_local), 8070 `odoo-hrm.conf` (db rahim_hrm).
