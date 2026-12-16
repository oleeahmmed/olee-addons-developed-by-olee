# Sales Modern (`sales_modern`)

(Formerly `simple_sales`.)

A modern workspace for Odoo 19's **Sales** app, in the same design system as Modern CRM
and Quality. No separate app: Sales opens on a live overview summarizing the active
company's pipeline, bookings, invoicing and follow-ups. Core order, delivery, invoice,
partner and activity screens reuse Odoo's own models, views, wizards and methods; dedicated
`sm.*` models add only features absent from Odoo 19 Community (customer groups, customer
visits, customer complaints, sales order types, approval rules/requests, sales targets,
and commission plans/statements).

| Sidebar / top-bar page | What it uses |
|---|---|
| Overview ▸ Sales Dashboard | Executive dashboard answering all 10 core sales questions in the active company's currency: quotation win rate, open pipeline, sold vs. collected (month & 6-month dual-bar chart), invoicing queue, pending/late deliveries, total & top customer receivables, gross margin & loss-making orders (shown to Sales Managers / Accounting when `sale_margin` is installed), next-month weighted forecast (+ 3-month avg baseline), clickable operational bottleneck counters, recent orders, follow-ups, top products/customers, and (for managers) top salespersons & team performance |
| Overview ▸ Sales Activities | Open `mail.activity` items on `sale.order` (list, kanban, calendar) with summary filter tiles (All open, My activities, Overdue, Due today, Next 7 days); **Schedule activity** picks one or more orders and opens Odoo's `mail.activity.schedule` wizard |
| Sales Operations ▸ Quotations / Sales Orders | Odoo's `sale.order` list, kanban, calendar, pivot, graph and activity views with search, filters, export and actions; records open in Odoo's full quotation form |
| Sales Operations ▸ Customers | Shared `customer_modern.action_customers` directory |
| Sales Operations ▸ Products / Pricelists | Shared `inventory_modern.action_product_directory` and Odoo's `product.product_pricelist_action2` (when Pricelists is enabled) |
| Sales Operations ▸ To Invoice / Invoices | Orders with `invoice_status = to invoice` (with Actions ▸ Create invoices) and Odoo's customer invoices (`account.action_move_out_invoice`, synced by `_sales_modern_sync_invoice_menu`) |
| Delivery & Fulfillment ▸ Delivery Orders / Pending Deliveries / Returns | Customer-scoped `stock.picking` summary pages (`location_dest_id.usage = 'customer'` for deliveries, `location_id.usage = 'customer'` for returns) with filter tiles (Ready, Waiting, Today, Late, Backorders / Delivered / Received); visible to `stock.group_stock_user` |
| Delivery & Fulfillment ▸ Partial Deliveries | Confirmed `sale.order` records with `delivery_status = 'partial'` (from `sale_stock`) and ageing/delivery-date tiles |
| Sales Team ▸ Salespersons / Sales Teams / Sales Activities | Enriched `crm.team.member` (`Salespersons`, standalone `priority=99` list & kanban showing live monthly sold/invoiced/collected, active target, pending commission and open activities), team cards (`sales_modern.crm_team_kanban_sales_modern`, with quick link to team targets), and team-wide `sale.order` activities (`Team Sales Activities`); visible to Sales managers |
| Sales Team ▸ Sales Targets | `sm.sales.target` (list, kanban, pivot, graph, form, chatter) — monthly, quarterly, yearly or custom salesperson/team quotas measured against confirmed orders (`sale.report`), posted invoices (`account.move`), or collected payments (untaxed pro-rata), with pace-aware progress status (`Achieved`, `On Track`, `At Risk`, `Behind`, `Upcoming`) and summary tiles |
| Sales Team ▸ Commissions | `sm.commission` (list, pivot, graph, form, chatter, `COM/YYYY/` sequence) — stored-snapshot period commission statements with `Draft → Approved → Paid` workflow, adjustments, accounting payout reference, manager-only **Plans** / **Generate** header buttons (`sm.commission.generate` wizard), and summary tiles |
| Customer Management ▸ Customer Follow-ups | Open `mail.activity` items on `res.partner` (list, kanban, calendar) with summary filter tiles and **Schedule follow-up** |
| Customer Management ▸ Customer Visits | `sm.customer.visit` (list, kanban, calendar, form, chatter, `VIS/YYYY/` sequence) with summary tiles and one-click **Create Quotation** |
| Customer Management ▸ Customer Complaints | `sm.customer.complaint` (list, kanban, form, chatter, `CMP/YYYY/` sequence) with priority, category, root cause/resolution and summary tiles |
| Customer Management ▸ Customer Groups | `sm.customer.group` (kanban, list, form) — single optional group per customer (`sm_customer_group_id`) with optional default pricelist, payment term and credit limit (`res.partner.category` stays untouched) |
| Customer Management ▸ Customer Credit Overview | Standalone `res.partner` credit view (`priority=99`) backed by Odoo's `credit`, `credit_limit`, `credit_to_invoice` and overdue `account.move` totals (no duplicate ledger), plus `sm_credit_hold` and summary tiles (On hold, Over limit, Near limit 80%+, Has overdue, Within limit) |
| Configuration (top bar) | Sales Settings, Sales Teams, Sales Order Types (`sm.order.type` with default warehouse/pricelist/payment term/sequence), Payment Terms (`account.action_payment_term_form`), Sales Stages (`crm.stage`, shown automatically when `crm` is installed), Approval Rules (`sm.approval.rule` + `sm.approval.request` hooking `sale.order.action_confirm`), and Commission Plans (`sm.commission.plan` + `sm.commission.tier`, flat or tiered by amount/achievement), followed by Odoo's remaining Sales configuration items |
| Every other Sales menu | Leftover Odoo entries (Orders to Upsell, Product Variants, MRP Order Tracking…) stay in the top bar under **More**; Reporting and `sale_report_modern` stay in the top bar. Odoo's groups and Settings decide what each user sees |

**List pages use Odoo's own layout**, full width: the control panel (New, title, search,
filters, pager, view switcher) and the view right below it.

**Add, view and edit look the same**: every "New …" button opens the same Odoo form
used to view and edit the record (sales information on top, Order Lines / Other Info
tabs below), so creating a quotation works exactly like Odoo, with every feature.

Those forms get a modern skin (CSS classes and variables only, no template changes):
white rounded sheet, outlined action buttons, the status steps as a segmented control,
underline tabs, a clean order-lines table, a totals card and a fixed-width chatter.

## Sidebar
Modern Theme draws one sidebar for every app, from Odoo's own menus. Following the theme's
convention, Sales places **Overview**, **Sales Operations**, **Delivery & Fulfillment**,
**Sales Team** and **Customer Management** in the left sidebar and
opens on **Overview ▸ Sales Dashboard**. **Reporting** / **Reports** and **Configuration**
(merged with Odoo's remaining setup menus) live in the top bar; leftover Odoo entries sit
under **More**. Odoo entries that a modern page already shows are not listed twice, and
optional menus (such as **Sales Stages** from `crm`) hide automatically when their app is
not installed. Odoo's groups and Settings decide the rest.

Each list page has a single **New** button, top left next to the page title.

## Theme
Colours come from the `modern_theme` addon: install it and the sidebar, the top
bar, the lists and the forms all follow the preset chosen in
**Settings ▸ Modern Theme** (Indigo by default) and switch to dark mode with the
user's own toggle. Sales Modern keeps working, with its own colours, if
`modern_theme` is not installed.

## Printed documents: "Modern" layout
A new document layout (**Settings > Companies > Document Layout > Modern**), set on install
for companies still using Odoo's default Light layout. Every printed document uses it:
quotations, sales orders, pro-forma and invoices. Company logo, name, address, contact and
tax ID at the top with an accent line in the company colour; the document title; the
customer and order information as soft cards; a dark table header with striped lines and
section rows; a boxed totals summary with the grand total on a dark band; footer with the
company footer text and page numbers. Odoo's own document bodies are kept (lines, taxes,
discounts, payment terms, signatures), only the frame and the styling change.

## Rights
Access rights and record rules mirror Odoo Sales' tiers (`own documents` vs `all documents`,
plus multi-company `ir.rule`s in `security/security.xml`). Only Sales Managers or Accounting
users may change `sm_credit_hold`; sales approval decisions (`sm.approval.request`) are
read-only for salespeople and mutated strictly through `sale.order`'s Approve/Reject/Submit
methods after verifying approver group/user membership (with bounded `sudo()` also used to
compute active-company credit overview snapshots from `account`/`sale` fields, evaluate
company approval rules, aggregate salesperson-scoped sales/invoice/collection totals on
targets, commissions and `crm.team.member`, and transition approved commissions to paid).
Sales Targets are read-only for salespeople (own targets plus targets of teams they lead;
`all documents` / managers see all). Commissions are strictly personal for salespeople —
even `sales_team.group_sale_salesman_all_leads` only sees their own statements — while
Sales Managers manage/approve/generate and Accounting (`group_account_readonly` /
`group_account_invoice`) can inspect statements, update `payment_ref`/`notes`, and mark
approved commissions as paid. `crm.team.member` computed performance fields return zeros
for other users unless the caller is a Sales Manager. "New …" buttons only show when the
user may create the model.

## Install / update / upgrade check
```
odoo-bin -c odoo.conf -d <db> -i sales_modern --stop-after-init
odoo-bin -c odoo.conf -d <db> -u sales_modern,sale_report_modern,modern_theme --test-tags /sales_modern,/sale_report_modern --stop-after-init
```
The tests check that every embedded view, action and report field still exists, that the
Sales app's first Sell page is the overview, verify its live data contract, and run the
quotation → send → confirm flow.

## Upgrade safety
* No template overrides of Odoo's web client: the sidebar is a standalone main component;
  the Sales top-bar menus are hidden with CSS.
* One defensive JS patch (ControlPanel.switchView) that falls back to Odoo for every
  normal view.
* Views are referenced by xml id with `raise_if_not_found=False`.
* Own CSS/JS prefixes (`o_ss`, `ss-`, `--ss-`), so it never clashes with Modern CRM.
