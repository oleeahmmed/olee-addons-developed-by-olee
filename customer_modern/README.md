# Modern Contacts (`customer_modern`)

A simple, modern workspace for Odoo 19's **Contacts** app, in the same design as the other
modern apps. No new app, no new tables or fields: it lives inside the Contacts app (opening
Contacts opens All Contacts) and every screen uses Odoo's own `res.partner` views and form.

| Sidebar page | What it shows |
|---|---|
| All Contacts | Odoo's contact kanban, list and activity views, with Odoo's search, filters, group by and export |
| Companies / People | the same, for companies or individuals only |
| Customers / Vendors | Odoo's customer / vendor mode (sorted by rank). Shown only when Invoicing is installed |
| Configuration | Odoo's own menu (tags, industries, countries, banks…), at the bottom of the sidebar |

Every record is read with the user's own rights and record rules.

## Directory and profile

* **Directory header** on every page: title, purpose, and one tab per page (All, Companies,
  People, Customers, Vendors) with its record count (`res.partner.customer_modern_directory_counts`,
  read with the user's own rights).
* **Directory cards** (`customer_modern.res_partner_kanban_directory`): round avatar with a
  person / company mark, name with the country flag, job title or industry, company, tags,
  email / phone / place, "View Profile", activities, and Odoo's own contact statistics
  (sales, purchases, invoices… of the installed apps) as labelled numbers.
* **Profile page** (`customer_modern.view_partner_form_profile`, a primary copy of Odoo's
  contact form, so every addon's fields and buttons are kept): cover band, big avatar,
  Person / Company switch, role · company · place line, email and phone chips, and one-click
  Email / Call / Website / Map. Every field stays editable in place.

Styles live in `modern_theme/static/src/scss/apps/customer.scss` (light and dark).
After updating: upgrade `customer_modern` (`-u customer_modern`) and hard-refresh the browser.

