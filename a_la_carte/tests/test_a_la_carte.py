import json
import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.desk.doctype.custom_workspace.custom_workspace import upsert_content_customization
from frappe.desk.doctype.global_search_settings.global_search_settings import update_global_search_doctypes
from frappe.desk.form.meta import get_meta as get_form_meta
from frappe.tests import IntegrationTestCase

from a_la_carte.a_la_carte.doctype.a_la_carte_settings.a_la_carte_settings import (
	add_hidden_from_search_to_boot,
	set_feature_enabled,
)
from a_la_carte.buttons import add_hidden_buttons_to_boot, get_forms_with_buttons
from a_la_carte.features import Change, get_features
from a_la_carte.reconcile import (
	VALUE_KINDS,
	Progress,
	get_app_rail,
	get_global_search_doctypes,
	read_dock_entry,
	read_sidebar_item,
	sync_and_reconcile,
	target_exists,
)
from a_la_carte.sidebar_layers import SidebarAddress, arrangement_of, write_layer
from a_la_carte.workspace_blocks import block_key, get_layout

STOCK_DOCK_ENTRY = Change("stock", "Dock", "Dock", "erpnext", "Sidebar|Stock|", "1")
DELIVERY_NOTE_IN_SELLING = Change("stock", "Sidebar", "Sidebar", "Selling", "Delivery Note", "1")


def get_field(doctype: str, fieldname: str):
	return frappe.get_meta(doctype, cached=False).get_field(fieldname)


def get_selling_setting(fieldname: str):
	return frappe.db.get_single_value("Selling Settings", fieldname)


class TestFeatureDefinitions(IntegrationTestCase):
	"""Fails when an upgrade renames something a feature names, instead of letting it reappear silently."""

	def test_every_target_exists(self):
		missing = [
			f"{feature.name}: {change.kind} {change.reference_doctype} {change.target} {change.attribute}"
			for feature in get_features()
			for change in feature.get_changes()
			if not target_exists(change)
		]
		self.assertEqual(missing, [])

	def test_every_kept_name_exists(self):
		"""A misspelt or renamed `keep` entry would quietly hide what it means to keep."""
		missing = [
			f"{feature.name}: {name}"
			for feature in get_features()
			for name in feature.definition.get("search", {}).get("keep", [])
			if not frappe.db.exists("DocType", name) and not frappe.db.exists("Report", name)
		]
		self.assertEqual(missing, [])

	def test_the_readme_diagram_matches_the_requirements(self):
		readme = (Path(frappe.get_app_path("a_la_carte")).parent / "README.md").read_text()
		diagram = readme.split("```mermaid")[1].split("```")[0]

		drawn_edges = set(re.findall(r"(\w+)\[[^\]]*\]\s*-->\s*(\w+)", diagram))
		drawn_features = set(re.findall(r"(\w+)\[", diagram))
		features = get_features()

		self.assertEqual(drawn_edges, {(required, f.name) for f in features for required in f.requires})
		self.assertEqual(drawn_features, {f.name for f in features})

	def test_every_form_with_buttons_exists(self):
		missing = [doctype for doctype in get_forms_with_buttons() if not frappe.db.exists("DocType", doctype)]
		self.assertEqual(missing, [])

	def test_every_button_label_is_in_its_form_script(self):
		"""A renamed label would quietly bring the button back. Only buttons the form's own script adds
		can be named: one added by a shared controller such as transaction.js is not in its script."""
		missing = [
			f"{feature.name}: {doctype} > {label}"
			for feature in get_features()
			for doctype, labels in feature.definition.get("buttons", {}).items()
			if frappe.db.exists("DocType", doctype)
			for label in labels
			if f'__("{label}")' not in (get_form_meta(doctype, cached=False).get("__js") or "")
		]
		self.assertEqual(missing, [])

	def test_no_mandatory_field_is_hidden_without_a_default(self):
		mandatory = []
		for feature in get_features():
			changes = [c for c in feature.get_changes() if c.kind == "Property" and target_exists(c)]
			filled = {
				(c.reference_doctype, c.target)
				for c in changes
				if c.attribute == "default" or (c.attribute == "reqd" and str(c.value) == "0")
			}
			for change in changes:
				if change.attribute != "hidden":
					continue
				field = get_field(change.reference_doctype, change.target)
				if field.reqd and not field.default and (change.reference_doctype, change.target) not in filled:
					mandatory.append(f"{feature.name}: {change.reference_doctype}.{change.target}")
		self.assertEqual(mandatory, [])

	def test_the_ledger_accepts_every_kind_of_change(self):
		"""Merges have dropped kinds from these options before, and turning a feature off then fails to
		save. Reads the JSON, not the site's meta: run-tests does not migrate."""
		ledger = frappe.get_file_json(
			frappe.get_app_path("a_la_carte", "a_la_carte", "doctype", "a_la_carte_change", "a_la_carte_change.json")
		)
		kind = next(field for field in ledger["fields"] if field["fieldname"] == "kind")
		options = kind["options"].split("\n")
		emitted = {change.kind for feature in get_features() for change in feature.get_changes()}
		self.assertEqual({"Property", *VALUE_KINDS, *emitted} - set(options), set())


def snapshot_site() -> dict:
	"""Everything a feature may change, to compare a site before and after a round trip."""
	settings = {
		(change.reference_doctype, change.target)
		for feature in get_features()
		for change in feature.get_changes()
		if change.kind == "Setting"
	}
	return {
		"property_setters": frappe.get_all(
			"Property Setter", fields=["doc_type", "field_name", "property", "value"], order_by="name"
		),
		"settings": {key: frappe.db.get_single_value(*key) for key in sorted(settings)},
		"dock": get_app_rail("erpnext", upto="site"),
		"sidebar_layers": frappe.get_all("Custom Sidebar", pluck="name", order_by="name"),
		"global_search": get_global_search_doctypes(),
		"disabled_reports": frappe.get_all("Report", filters={"disabled": 1}, pluck="name", order_by="name"),
		"reports_modified": frappe.get_all("Report", fields=["name", "modified"], order_by="name"),
		"workspace_layers": frappe.get_all("Custom Workspace", fields=["name", "content"], order_by="name"),
		"dashboards": {name: get_dashboard_rows(name) for name in frappe.get_all("Dashboard", pluck="name")},
		"alerts": [
			frappe.get_all(doctype, fields=["name", "enabled", "modified"], order_by="name")
			for doctype in ("Notification", "Auto Email Report")
		],
	}


def get_dashboard_rows(dashboard: str) -> dict:
	doc = frappe.get_doc("Dashboard", dashboard)
	return {
		"modified": doc.modified,
		"charts": [(row.chart, row.width) for row in doc.charts],
		"cards": [row.card for row in doc.cards],
	}


def list_in_global_search(doctypes: list[str]):
	settings = frappe.get_single("Global Search Settings")
	settings.set("allowed_in_global_search", [{"document_type": doctype} for doctype in doctypes])
	settings.save()


def get_hidden_from_search_in_boot() -> dict:
	bootinfo = frappe._dict()
	add_hidden_from_search_to_boot(bootinfo)
	return bootinfo.a_la_carte_hidden_from_search


class TestSearch(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()
		# What the desk's "Reset to default" button lays down. A site booted as a fresh one has an
		# empty table, where a doctype the app unlists is unlisted already and nothing is written.
		update_global_search_doctypes()

	def tearDown(self):
		turn_every_feature_on()

	def test_the_search_filter_covers_every_source_frappe_has(self):
		"""The search filter wraps these by name: a source Frappe adds or renames would offer what a
		turned-off feature hides. A name this site's Frappe does not have is skipped, and costs
		nothing, so the check runs against the sources the site has."""
		script = Path(frappe.get_app_path("a_la_carte", "public", "js", "search_filter.js")).read_text()
		wrapped = set(re.findall(r'"(get_\w+)"', script.split("SUGGESTION_SOURCES = [")[1].split("]")[0]))
		search_utils = Path(
			frappe.get_app_path("frappe", "public", "js", "frappe", "ui", "toolbar", "search_utils.js")
		).read_text()
		# The two aggregates are not wrapped: `get_global_results` asks the server, and a doctype a
		# feature hides is unlisted from global search by its own change kind.
		sources = set(re.findall(r"^	(get_\w+)\s*[(:]", search_utils, re.M)) - {
			"get_global_results",
			"get_nav_results",
		}

		self.assertTrue(wrapped)
		self.assertEqual(sorted(sources - wrapped), [])
		self.assertIn('__("Open {0} Workspace"', search_utils)

	def test_turning_stock_off_takes_it_out_of_search(self):
		global_search_before = get_global_search_doctypes()
		self.assertFalse(get_hidden_from_search_in_boot().get("doctypes"))

		set_feature_enabled("stock", False)

		hidden = get_hidden_from_search_in_boot()
		self.assertIn("Warehouse", hidden["doctypes"])
		self.assertNotIn("Item", hidden["doctypes"])
		self.assertIn("Stock Balance", hidden["reports"])
		self.assertTrue(frappe.db.get_value("Report", "Stock Balance", "disabled"))
		self.assertFalse(set(hidden["doctypes"]) & set(get_global_search_doctypes()))

		set_feature_enabled("stock", True)

		self.assertFalse(frappe.db.get_value("Report", "Stock Balance", "disabled"))
		self.assertEqual(get_global_search_doctypes(), global_search_before)

	def test_a_report_an_admin_built_stays_usable(self):
		frappe.get_doc(
			{
				"doctype": "Report",
				"report_name": "Example Stock Check",
				"ref_doctype": "Item",
				"report_type": "Report Builder",
				"is_standard": "No",
				"module": "Stock",
			}
		).insert()

		set_feature_enabled("stock", False)

		self.assertIn("Example Stock Check", get_hidden_from_search_in_boot()["reports"])
		self.assertFalse(frappe.db.get_value("Report", "Example Stock Check", "disabled"))

	def test_a_report_on_a_hidden_doctype_leaves_whatever_its_module(self):
		"""ERPNext files BOM Search under Stock, and Quality Inspection Summary under Manufacturing."""
		set_feature_enabled("manufacturing", False)

		hidden = get_hidden_from_search_in_boot()
		self.assertIn("BOM Search", hidden["reports"])
		self.assertTrue(frappe.db.get_value("Report", "BOM Search", "disabled"))
		self.assertNotIn("Quality Inspection Summary", hidden["reports"])
		self.assertFalse(frappe.db.get_value("Report", "Quality Inspection Summary", "disabled"))

		set_feature_enabled("quality", False)

		self.assertIn("Quality Inspection Summary", get_hidden_from_search_in_boot()["reports"])

	def test_resetting_global_search_keeps_hidden_doctypes_out(self):
		listed = get_global_search_doctypes()
		set_feature_enabled("stock", False)
		hidden = set(get_hidden_from_search_in_boot()["doctypes"])
		set_feature_enabled("stock", True)

		already_unlisted = next(doctype for doctype in listed if doctype in hidden)
		list_in_global_search([doctype for doctype in listed if doctype != already_unlisted])
		set_feature_enabled("stock", False)

		update_global_search_doctypes()

		self.assertFalse(hidden & set(get_global_search_doctypes()))

	def test_features_coming_back_in_any_order_restore_the_search_priority(self):
		listed = get_global_search_doctypes()

		for order_back_on in (["stock", "buying"], ["buying", "stock"]):
			with self.subTest(order_back_on=order_back_on):
				set_feature_enabled("stock", False)
				set_feature_enabled("buying", False)
				for feature in order_back_on:
					set_feature_enabled(feature, True)

				self.assertEqual(get_global_search_doctypes(), listed)

	def test_a_row_for_a_deleted_doctype_does_not_block_switching(self):
		frappe.get_doc(
			{
				"doctype": "Global Search DocType",
				"parent": "Global Search Settings",
				"parenttype": "Global Search Settings",
				"parentfield": "allowed_in_global_search",
				"document_type": "Doctype Deleted Since",
				"idx": 999,
			}
		).db_insert()

		set_feature_enabled("stock", False)
		set_feature_enabled("stock", True)

		self.assertFalse(frappe.get_all("Global Search DocType", filters={"document_type": "Doctype Deleted Since"}))


def turn_every_feature_on():
	for feature in get_features():
		set_feature_enabled(feature.name, True)


def get_hidden_buttons_in_boot() -> dict:
	bootinfo = frappe._dict()
	add_hidden_buttons_to_boot(bootinfo)
	return bootinfo.a_la_carte_hidden_buttons


def get_connections(doctype: str) -> dict[str, list[str]]:
	dashboard = get_form_meta(doctype).get("__dashboard")
	return {group["label"]: group["items"] for group in dashboard["transactions"]}


class TestButtons(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()

	def test_turning_stock_off_takes_its_buttons_off_the_sales_order(self):
		self.assertEqual(get_hidden_buttons_in_boot(), {})

		set_feature_enabled("stock", False)

		hidden = get_hidden_buttons_in_boot()["Sales Order"]
		self.assertIn("Delivery Note", hidden)
		self.assertIn("Work Order", hidden)
		self.assertNotIn("Sales Invoice", hidden)

		set_feature_enabled("stock", True)

		self.assertEqual(get_hidden_buttons_in_boot(), {})

	def test_every_form_with_buttons_loads_the_script_that_drops_them(self):
		for doctype in get_forms_with_buttons():
			with self.subTest(doctype=doctype):
				self.assertIn("a_la_carte_hidden_buttons", get_form_meta(doctype, cached=False).get("__js"))


ERPNEXT_PARTY_TYPES = {
	("Quotation", "quotation_to"): ["Customer", "Lead", "Prospect", "CRM Deal"],
	("Appointment", "appointment_with"): ["Customer", "Lead"],
}


def get_party_type_options(doctype: str, fieldname: str) -> list[str]:
	"""What a party type dropdown lists: the filter ERPNext's form script sets, with the field's
	`link_filters` merged over it the way the link control merges them."""
	filters = {"name": ["in", ERPNEXT_PARTY_TYPES[doctype, fieldname]]}
	for _doctype, field, operator, value in json.loads(get_field(doctype, fieldname).link_filters or "[]"):
		filters[field] = [operator, value]
	return frappe.get_all("DocType", filters=filters, pluck="name")


class TestPartyTypes(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()

	def test_erpnext_still_offers_party_types_through_a_name_filter(self):
		"""The CRM feature filters on the module because this filter takes the `name` key."""
		for (doctype, _fieldname), party_types in ERPNEXT_PARTY_TYPES.items():
			with self.subTest(doctype=doctype):
				script = get_form_meta(doctype, cached=False).get("__js")
				self.assertIn(f'name: ["in", {json.dumps(party_types)}]', script)

	def test_turning_crm_off_takes_lead_and_prospect_out_of_party_types(self):
		for doctype, fieldname in ERPNEXT_PARTY_TYPES:
			with self.subTest(doctype=doctype):
				self.assertIn("Lead", get_party_type_options(doctype, fieldname))

		set_feature_enabled("crm", False)

		for doctype, fieldname in ERPNEXT_PARTY_TYPES:
			with self.subTest(doctype=doctype):
				options = get_party_type_options(doctype, fieldname)
				self.assertNotIn("Lead", options)
				self.assertNotIn("Prospect", options)
				self.assertIn("Customer", options)


class TestConnections(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()

	def test_a_turned_off_feature_leaves_the_connections_tab(self):
		self.assertIn("Delivery Note", get_connections("Customer")["Orders"])
		self.assertEqual(get_connections("Customer")["Projects"], ["Project"])

		set_feature_enabled("stock", False)
		set_feature_enabled("projects", False)

		connections = get_connections("Customer")
		self.assertNotIn("Delivery Note", connections["Orders"])
		self.assertIn("Sales Invoice", connections["Orders"])
		self.assertNotIn("Projects", connections)
		self.assertNotIn("Pick List", get_connections("Sales Order")["Fulfillment"])

		set_feature_enabled("stock", True)
		set_feature_enabled("projects", True)

		self.assertIn("Delivery Note", get_connections("Customer")["Orders"])
		self.assertEqual(get_connections("Customer")["Projects"], ["Project"])


class TestEveryFeature(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()

	def test_each_feature_round_trips(self):
		for feature in get_features():
			with self.subTest(feature=feature.name):
				before = snapshot_site()

				set_feature_enabled(feature.name, False)
				self.assertTrue(frappe.db.count("A La Carte Change"))

				set_feature_enabled(feature.name, True)
				self.assertEqual(snapshot_site(), before)
				self.assertFalse(frappe.db.count("A La Carte Change"))

	def test_turning_stock_off_also_hides_manufacturing(self):
		manufacturing_dock_entry = STOCK_DOCK_ENTRY._replace(attribute="Sidebar|Manufacturing|")

		set_feature_enabled("stock", False)
		self.assertTrue(read_dock_entry(manufacturing_dock_entry))

		set_feature_enabled("stock", True)
		self.assertFalse(read_dock_entry(manufacturing_dock_entry))

	def test_turning_stock_off_also_hides_quality(self):
		quality_dock_entry = STOCK_DOCK_ENTRY._replace(attribute="Sidebar|Quality|")

		set_feature_enabled("stock", False)
		self.assertTrue(read_dock_entry(quality_dock_entry))

		set_feature_enabled("stock", True)
		self.assertFalse(read_dock_entry(quality_dock_entry))


class TestStockFeature(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()

	def test_turning_stock_off_hides_it_and_turning_it_on_restores_everything(self):
		property_setters_before = frappe.get_all("Property Setter", pluck="name", order_by="name")
		site_rail_before = get_app_rail("erpnext", upto="site")
		# Dokos v5 has no such setting: the feature ships it in `settings_if_present`.
		skips_delivery = frappe.get_meta("Selling Settings").has_field(
			"skip_delivery_note_for_service_items"
		)
		skip_delivery_before = (
			get_selling_setting("skip_delivery_note_for_service_items") if skips_delivery else None
		)
		sidebar_layers_before = frappe.get_all("Custom Sidebar", pluck="name", order_by="name")

		set_feature_enabled("stock", False)

		self.assertTrue(get_field("Sales Order Item", "warehouse").hidden)
		self.assertFalse(frappe.new_doc("Item").is_stock_item)
		if skips_delivery:
			self.assertEqual(get_selling_setting("skip_delivery_note_for_service_items"), 1)
		self.assertEqual(get_selling_setting("dn_required"), "No")
		self.assertTrue(read_dock_entry(STOCK_DOCK_ENTRY))
		self.assertTrue(read_sidebar_item(DELIVERY_NOTE_IN_SELLING))

		set_feature_enabled("stock", True)

		self.assertFalse(get_field("Sales Order Item", "warehouse").hidden)
		self.assertTrue(frappe.new_doc("Item").is_stock_item)
		if skips_delivery:
			self.assertEqual(get_selling_setting("skip_delivery_note_for_service_items"), skip_delivery_before)
		self.assertFalse(read_dock_entry(STOCK_DOCK_ENTRY))
		self.assertFalse(read_sidebar_item(DELIVERY_NOTE_IN_SELLING))
		self.assertEqual(frappe.get_all("Property Setter", pluck="name", order_by="name"), property_setters_before)
		self.assertEqual(get_app_rail("erpnext", upto="site"), site_rail_before)
		self.assertEqual(frappe.get_all("Custom Sidebar", pluck="name", order_by="name"), sidebar_layers_before)
		self.assertFalse(frappe.get_all("A La Carte Change"))

	def test_turning_a_feature_off_hides_its_doctypes_from_every_sidebar(self):
		"""Item opens in the Stock sidebar, so it must not keep offering what Stock hides. Quality
		Inspection sits in the Stock sidebar too, and leaves it with Quality."""

		def hidden_in_stock_sidebar(link_to: str) -> int | None:
			return read_sidebar_item(Change("", "Sidebar", "Sidebar", "Stock", link_to, ""))

		set_feature_enabled("stock", False)
		self.assertEqual(hidden_in_stock_sidebar("Warehouse"), 1)
		self.assertEqual(hidden_in_stock_sidebar("Stock Ledger"), 1)
		self.assertEqual(hidden_in_stock_sidebar("Item"), 0)

		set_feature_enabled("stock", True)
		set_feature_enabled("quality", False)
		self.assertEqual(hidden_in_stock_sidebar("Quality Inspection"), 1)
		self.assertEqual(hidden_in_stock_sidebar("Warehouse"), 0)

	def test_a_label_an_admin_put_in_the_layer_survives_a_round_trip(self):
		"""Switching Stock off writes the Selling sidebar's site layer and switching it back drops
		that layer again. A label an admin put in it is theirs, and is not the app's to drop."""
		address = SidebarAddress.of(sidebar="Selling")
		items = arrangement_of(address, None)
		items[0]["label"] = "Renamed on this site"
		write_layer(address, None, items)

		try:
			set_feature_enabled("stock", False)
			set_feature_enabled("stock", True)

			layer = address.layer(None)
			self.assertIsNotNone(layer)
			self.assertIn("Renamed on this site", [row.label for row in layer.sidebar_items])
		finally:
			if layer := address.layer(None):
				frappe.delete_doc("Custom Sidebar", layer.name, ignore_permissions=True, force=True)

	def test_switching_back_queues_no_job_per_undone_change(self):
		"""`delete_doc` queues a background job, and keeps a Deleted Document, for every row it
		deletes. Switching Stock back undoes about 300 changes, which would flood the queue."""
		deleted = {"deleted_doctype": ["in", ["A La Carte Change", "Property Setter"]]}
		before = frappe.db.count("Deleted Document", deleted)

		set_feature_enabled("stock", False)
		set_feature_enabled("stock", True)

		self.assertEqual(frappe.db.count("Deleted Document", deleted), before)

	def test_migrate_keeps_a_turned_off_feature_off(self):
		set_feature_enabled("stock", False)
		changes = frappe.db.count("A La Carte Change")

		sync_and_reconcile()

		self.assertTrue(get_field("Sales Order Item", "warehouse").hidden)
		self.assertEqual(frappe.db.count("A La Carte Change"), changes)

	def test_migrate_drops_a_change_whose_setting_an_upgrade_removed(self):
		set_feature_enabled("stock", False)
		changes = frappe.db.count("A La Carte Change")
		removed_setting = Change("stock", "Setting", "Selling Settings", "removed_since", "value", "1")
		frappe.get_doc({"doctype": "A La Carte Change", **removed_setting._asdict(), "previous_value": "0"}).insert(
			ignore_permissions=True
		)

		sync_and_reconcile()

		self.assertFalse(frappe.db.exists("A La Carte Change", {"target": "removed_since"}))
		self.assertEqual(frappe.db.count("A La Carte Change"), changes)

	def test_an_admin_choice_survives_a_round_trip(self):
		frappe.make_property_setter(
			{"doctype": "Item", "fieldname": "safety_stock", "property": "hidden", "value": "0"},
			is_system_generated=False,
		)

		set_feature_enabled("stock", False)
		self.assertFalse(get_field("Item", "safety_stock").hidden)
		frappe.db.set_single_value("Selling Settings", "dn_required", "Yes")

		set_feature_enabled("stock", True)
		self.assertTrue(frappe.db.exists("Property Setter", {"doc_type": "Item", "field_name": "safety_stock"}))
		self.assertEqual(get_selling_setting("dn_required"), "Yes")


def get_feature_row(feature: str):
	return next(row for row in frappe.get_single("A La Carte Settings").features if row.feature == feature)


class TestSettingsMenu(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()

	def test_a_customized_field_is_counted_on_the_card_until_the_feature_is_back(self):
		frappe.make_property_setter(
			{"doctype": "Item", "fieldname": "safety_stock", "property": "hidden", "value": "0"},
			is_system_generated=False,
		)

		set_feature_enabled("stock", False)
		self.assertEqual(get_feature_row("stock").kept_customized, 1)

		sync_and_reconcile()
		self.assertEqual(get_feature_row("stock").kept_customized, 1)

		set_feature_enabled("stock", True)
		self.assertEqual(get_feature_row("stock").kept_customized, 0)

	def test_the_card_knows_a_feature_is_in_use_before_it_is_hidden(self):
		frappe.get_doc({"doctype": "Project", "project_name": "Acme rollout"}).insert(ignore_permissions=True)
		settings = frappe.get_single("A La Carte Settings")
		settings.run_method("onload")

		self.assertIn("projects", settings.get_onload().in_use)
		# No transaction tells whether the books are kept here, so it never asks.
		self.assertNotIn("accounting", settings.get_onload().in_use)

	def test_the_card_counts_what_a_feature_hides(self):
		hides = json.loads(get_feature_row("stock").hides)
		self.assertGreater(hides["fields"], 0)
		self.assertGreater(hides["reports"], 0)
		self.assertGreater(hides["menu_entries"], 0)

	def test_reconcile_reports_its_progress_up_to_the_end(self):
		with patch("frappe.publish_realtime") as publish_realtime:
			set_feature_enabled("stock", False)

		published = [
			call.args[1]["percent"] for call in publish_realtime.call_args_list if call.args[0] == Progress.EVENT
		]
		self.assertEqual(published[-1], 100)
		self.assertEqual(published, sorted(published))
		self.assertGreater(len(published), 2)


STOCK_VALUE_ON_HOME = "number_card|Total Stock Value"
ITEMS_ON_HOME = "number_card|Total Active Items"
DELIVERIES_CHART = ("Top Customers", "Half")


def get_block_keys(workspace: str) -> list[str]:
	return [block_key(block) for block in get_layout(workspace)]


def make_notification(subject: str, document_type: str) -> str:
	return (
		frappe.get_doc(
			{
				"doctype": "Notification",
				"subject": subject,
				"document_type": document_type,
				"event": "New",
				"channel": "System Notification",
				"recipients": [{"receiver_by_role": "System Manager"}],
			}
		)
		.insert()
		.name
	)


def is_enabled(doctype: str, name: str) -> bool:
	return bool(frappe.db.get_value(doctype, name, "enabled"))


def set_record_enabled(doctype: str, name: str, enabled: bool):
	record = frappe.get_doc(doctype, name)
	record.enabled = int(enabled)
	record.save()


class TestWorkspaceBlocks(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()
		frappe.delete_doc_if_exists("Custom Workspace", "Home")

	def test_turning_stock_off_hides_its_blocks_and_turning_it_on_restores_them(self):
		home_before = get_layout("Home")
		selling_dashboard_before = get_dashboard_rows("Selling")
		self.assertIn(STOCK_VALUE_ON_HOME, get_block_keys("Home"))
		self.assertIn(DELIVERIES_CHART, selling_dashboard_before["charts"])

		set_feature_enabled("stock", False)

		self.assertNotIn(STOCK_VALUE_ON_HOME, get_block_keys("Home"))
		self.assertIn(ITEMS_ON_HOME, get_block_keys("Home"))
		self.assertNotIn(DELIVERIES_CHART, get_dashboard_rows("Selling")["charts"])
		self.assertEqual(json.loads(frappe.db.get_value("Workspace", "Home", "content")), home_before)

		set_feature_enabled("stock", True)

		self.assertEqual(get_layout("Home"), home_before)
		self.assertFalse(frappe.db.exists("Custom Workspace", "Home"))
		self.assertEqual(get_dashboard_rows("Selling"), selling_dashboard_before)

	def test_a_feature_hiding_no_doctype_or_report_leaves_charts_and_cards_alone(self):
		accounting = next(feature for feature in get_features() if feature.name == "accounting")
		self.assertFalse(any(accounting.get_hidden_from_search().values()))
		home_before = get_block_keys("Home")
		selling_dashboard_before = get_dashboard_rows("Selling")
		self.assertIn(ITEMS_ON_HOME, home_before)

		set_feature_enabled("accounting", False)

		self.assertEqual(get_block_keys("Home"), home_before)
		self.assertEqual(get_dashboard_rows("Selling"), selling_dashboard_before)

	def test_a_block_an_admin_added_survives_a_round_trip(self):
		note = {"id": "acmenote01", "type": "paragraph", "data": {"text": "Acme team notes", "col": 12}}
		admin_layout = [note, *get_layout("Home")]
		upsert_content_customization("Home", admin_layout, {})
		admin_layout = get_layout("Home")

		set_feature_enabled("stock", False)

		self.assertIn("paragraph|None", get_block_keys("Home"))
		self.assertNotIn(STOCK_VALUE_ON_HOME, get_block_keys("Home"))

		set_feature_enabled("stock", True)

		self.assertEqual(get_layout("Home"), admin_layout)

	def test_an_upgrade_while_off_reaches_the_workspace_once_back_on(self):
		shipped = frappe.db.get_value("Workspace", "Home", "content")
		upgraded = [*json.loads(shipped), {"id": "newinrelease", "type": "spacer", "data": {"col": 12}}]
		self.addCleanup(frappe.db.set_value, "Workspace", "Home", "content", shipped, update_modified=False)

		set_feature_enabled("stock", False)
		frappe.db.set_value("Workspace", "Home", "content", json.dumps(upgraded), update_modified=False)
		set_feature_enabled("stock", True)

		self.assertFalse(frappe.db.exists("Custom Workspace", "Home"))
		self.assertEqual(get_layout("Home"), upgraded)

	def test_a_layout_an_admin_changes_while_off_is_kept(self):
		set_feature_enabled("stock", False)
		layout = get_layout("Home")
		upsert_content_customization("Home", [*layout[1:], layout[0]], {})
		admin_keys = get_block_keys("Home")

		set_feature_enabled("stock", True)

		keys = get_block_keys("Home")
		self.assertIn(STOCK_VALUE_ON_HOME, keys)
		self.assertEqual([key for key in keys if key != STOCK_VALUE_ON_HOME], admin_keys)


class TestAlerts(IntegrationTestCase):
	def setUp(self):
		turn_every_feature_on()

	def tearDown(self):
		turn_every_feature_on()

	def test_stock_alerts_stop_while_stock_is_off_unless_an_admin_wants_them(self):
		warehouse_alert = make_notification("Example Warehouse Alert", "Warehouse")
		batch_alert = make_notification("Example Batch Alert", "Batch")
		item_alert = make_notification("Example Item Alert", "Item")
		already_off = make_notification("Example Pick List Alert", "Pick List")
		set_record_enabled("Notification", already_off, False)
		stock_email = frappe.get_doc(
			{
				"doctype": "Auto Email Report",
				"report": "Stock Projected Qty",
				"user": "Administrator",
				"email_to": "john.doe@example.com",
				"frequency": "Weekly",
				"format": "HTML",
			}
		).insert()

		set_feature_enabled("stock", False)

		self.assertFalse(is_enabled("Notification", warehouse_alert))
		self.assertFalse(is_enabled("Notification", batch_alert))
		self.assertTrue(is_enabled("Notification", item_alert))
		self.assertFalse(is_enabled("Auto Email Report", stock_email.name))

		set_record_enabled("Notification", warehouse_alert, True)
		set_record_enabled("Notification", already_off, True)
		created_while_off = make_notification("Example Serial No Alert", "Serial No")
		sync_and_reconcile()

		self.assertTrue(is_enabled("Notification", warehouse_alert))
		self.assertTrue(is_enabled("Notification", already_off))
		self.assertTrue(is_enabled("Notification", created_while_off))
		self.assertFalse(is_enabled("Notification", batch_alert))

		set_feature_enabled("stock", True)

		self.assertTrue(is_enabled("Notification", warehouse_alert))
		self.assertTrue(is_enabled("Notification", batch_alert))
		self.assertTrue(is_enabled("Auto Email Report", stock_email.name))
