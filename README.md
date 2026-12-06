<div align="center">
	<img src="./a_la_carte/public/images/a-la-carte-logo.svg" alt="À la carte Logo" height="80px" width="80px"/>
	<h2>À la carte</h2>
	<p>Pick the parts of ERPNext your company uses, and hide the rest</p>
</div>

## À la carte

ERPNext does a lot. A consulting firm still sees warehouses, batches and delivery notes on every sales order, and a new user cannot tell what matters from what they will never touch.

À la carte lets an administrator turn off whole areas of ERPNext from one page. Switch **Stock** off and its fields, its dock entry and its sidebar items disappear, and the settings that make it safe to ignore are set for you: new items are not stock items, and service orders no longer wait for a delivery. Switch it back on and everything reappears. Nothing is ever deleted.

### Key Features

- **Reversible**: every change is logged with the value it replaced, and turning a feature back on undoes exactly those changes.
- **Respects your customizations**: a field you already customized is left alone, and a setting you change while a feature is off is kept when it comes back.
- **Survives upgrades**: after every migrate the site is brought back in line with your choices, and fields an upgrade adds to a hidden feature are hidden too.
- **Out of search too**: a feature that is off leaves the search bar (Ctrl+K) and global search, and its reports are disabled. So are the reports built on what it hides, whatever their module: BOM Search goes with Manufacturing although ERPNext files it under Stock.
- **Out of the other workspaces**: charts, number cards, shortcuts and link cards built on what a feature hides leave the workspaces and dashboards that stay. Home stops showing the stock value once Stock is off. A block you added yourself stays.
- **Out of onboarding too**: a feature that is off stops showing its modules' onboardings, and skips the onboarding steps elsewhere that lead to what it hides. Steps you finished or skipped yourself stay that way.
- **No stray alerts**: the notifications on its doctypes and the auto email reports of its reports are disabled while it is off. One you enable or create meanwhile is left as you set it.
- **Out of the Connections tab**: the doctypes a feature takes out of search leave the Connections tab of ERPNext's forms too, so a customer stops listing delivery notes once Stock is off.
- **Built on what Frappe already has**: property setters, settings, and the site layers of the dock, sidebars and workspaces. No core file is patched.

### Features on the menu

| Feature | Hides |
|---|---|
| Stock | Warehouses, batches and serial numbers on every transaction, shipping (addresses, rules, incoterms, weights), blanket orders, the Stock module and its entries in every module sidebar. New items are not stock items and service orders no longer wait for a delivery. |
| Manufacturing | BOMs, work orders and production plans on items and orders, and the Manufacturing module. Off whenever Stock is off. |
| Buying | The purchasing tab and default supplier on items, the cost price and gross profit on sales lines, drop shipping, and the Buying module. |
| Quality | Quality inspections on items, receipts and deliveries, and the Quality module. Off whenever Stock is off. |
| Assets | Fixed asset fields on items and invoices, and the Assets module. Off whenever Accounting details is off. |
| Accounting details | Income and expense accounts on each line, deferred revenue and expense, opening entries and the company's default accounts. |
| Legacy CRM | ERPNext's built-in leads, prospects and opportunities on customers, quotations and issues, and the CRM module. For sites using Frappe CRM, another CRM, or none. |
| Projects | The project, task and timesheet on sales, purchase, stock and payment documents, the timesheets on sales invoices, and the Projects module. |
| Sales extras | Pricing rules, promotional schemes, coupon codes, loyalty programs, sales partners, the sales team and commissions on customers, items and sales documents, with their reports. For sites selling at list price without intermediaries. |
| Multi-currency | The transaction currency and exchange rates on quotations, orders, deliveries, receipts, invoices and payments, the company-currency copy of every amount, and currency exchange rates in search. For companies that only trade in their own currency. |
| Support | Issues, service level agreements, warranty claims, maintenance schedules and visits, the issue on tasks, the maintenance buttons on sales orders and invoices, and the Support and Maintenance modules. |

Some features need another one. An arrow reads "turning this off also hides that":

```mermaid
graph LR
	stock[Stock] --> manufacturing[Manufacturing]
	stock[Stock] --> quality[Quality]
	accounting[Accounting details] --> assets[Assets]
	buying[Buying]
	crm[Legacy CRM]
	projects[Projects]
	sales_extras[Sales extras]
	multi_currency[Multi-currency]
	support[Support]
```

### Compatibility

À la carte targets the `develop` branch of [Frappe](https://github.com/frappe/frappe) and [ERPNext](https://github.com/frappe/erpnext). It also runs on [Dokos](https://gitlab.com/dokos/dokos), the French fork of ERPNext, on its `develop` branch and on v5: `a_la_carte/sidebar_layers.py` is where the two sidebars' layer models differ.

On v5 a sidebar layer stores the whole arrangement rather than only what differs from the layer below, so a sidebar a feature hides keeps the arrangement it had while the feature was off; the layer is dropped again when the feature comes back, unless the site changed it in the meantime.

## Installation

```
bench get-app https://github.com/maasanto/a_la_carte
bench --site <site> install-app a_la_carte
```

Then open **À la carte** from the apps screen. Only a System Manager can change the menu.

## Adding a feature

Each feature is a YAML file in `a_la_carte/features/`. It names the fields to hide, the doctypes whose links should all be hidden, field properties to override (defaults, link filters), settings values, and the dock and sidebar entries to hide. See [`stock.yaml`](a_la_carte/features/stock.yaml).

- `requires` lists features this one cannot work without: it is off whenever one of them is off.
- `search` names the modules whose doctypes, reports, pages and workspaces leave the search bar, global search and the report list, with `keep` for what stays (Stock keeps Item and Price List) and `doctypes` or `reports` for extras from other modules. The same list decides which workspace blocks and dashboard rows are hidden, and which onboardings and onboarding steps are put away.
- `hide_if_present` lists fields only some installs have, such as fields another app or a fork like Dokos adds. They are hidden where they exist and ignored elsewhere.
- `settings_if_present` does the same for the values under `settings`: a setting a fork or an older release does not ship is set where it exists.
- `buttons` names, per form, the English labels of the buttons that create or fetch the feature's documents, such as Create > Delivery Note on a Sales Order. They are dropped in any group, and only buttons the form's own script adds can be named.

The tests fail when a feature names a field, setting, dock entry, sidebar item, form or button label that does not exist, or hides a mandatory field without giving it a default or making it optional (`reqd: "0"` under `set`, for values ERPNext's code always fills). Run them after every upgrade:

```
bench --site <site> run-tests --app a_la_carte
```

## License

AGPL-3.0
