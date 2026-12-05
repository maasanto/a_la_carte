from a_la_carte.buttons import get_forms_with_buttons
from a_la_carte.connections import get_doctypes_with_connections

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
before_uninstall = "a_la_carte.reconcile.turn_every_feature_back_on"

app_include_js = "/assets/a_la_carte/js/search_filter.js"
boot_session = [
	"a_la_carte.a_la_carte.doctype.a_la_carte_settings.a_la_carte_settings.add_hidden_from_search_to_boot",
	"a_la_carte.buttons.add_hidden_buttons_to_boot",
]
doctype_js = dict.fromkeys(get_forms_with_buttons(), "public/js/hidden_buttons.js")

override_doctype_dashboards = {
	doctype: ["a_la_carte.connections.hide_turned_off_doctypes"] for doctype in get_doctypes_with_connections()
}

doc_events = {
	"Global Search Settings": {
		"validate": "a_la_carte.reconcile.keep_hidden_doctypes_out_of_global_search",
	},
}
