app_name = "a_la_carte"
app_title = "À la carte"
app_publisher = "Antoine Maas"
app_description = "Pick the parts of ERPNext a company uses, hide the rest, and bring them back at any time"
app_email = "antoine.maas@gmail.com"
app_license = "agpl-3.0"

app_logo_url = "/assets/a_la_carte/images/a-la-carte-logo.svg"

required_apps = ["erpnext"]

add_to_apps_screen = [
	{
		"name": app_name,
		"logo": app_logo_url,
		"title": app_title,
		"route": "/desk/a-la-carte-settings",
		"has_permission": "a_la_carte.reconcile.can_choose_features",
	}
]

after_install = "a_la_carte.reconcile.sync_and_reconcile"
after_migrate = "a_la_carte.reconcile.sync_and_reconcile"
