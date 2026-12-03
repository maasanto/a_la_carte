import frappe
from frappe.tests import IntegrationTestCase

from a_la_carte.a_la_carte.doctype.a_la_carte_settings.a_la_carte_settings import set_feature_enabled
from a_la_carte.features import Change, get_features
from a_la_carte.reconcile import (
	get_app_rail,
	read_dock_entry,
	read_sidebar_item,
	sync_and_reconcile,
	target_exists,
)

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

	def test_no_mandatory_field_is_hidden_without_a_default(self):
		mandatory = []
		for feature in get_features():
			changes = [c for c in feature.get_changes() if c.kind == "Property" and target_exists(c)]
			defaults = {(c.reference_doctype, c.target) for c in changes if c.attribute == "default"}
			for change in changes:
				if change.attribute != "hidden":
					continue
				field = get_field(change.reference_doctype, change.target)
				if field.reqd and not field.default and (change.reference_doctype, change.target) not in defaults:
					mandatory.append(f"{feature.name}: {change.reference_doctype}.{change.target}")
		self.assertEqual(mandatory, [])


class TestStockFeature(IntegrationTestCase):
	def tearDown(self):
		set_feature_enabled("stock", True)

	def test_turning_stock_off_hides_it_and_turning_it_on_restores_everything(self):
		property_setters_before = frappe.get_all("Property Setter", pluck="name", order_by="name")
		site_rail_before = get_app_rail("erpnext", upto="site")
		skip_delivery_before = get_selling_setting("skip_delivery_note_for_service_items")
		sidebar_layers_before = frappe.get_all("Custom Sidebar", pluck="name", order_by="name")

		set_feature_enabled("stock", False)

		self.assertTrue(get_field("Sales Order Item", "warehouse").hidden)
		self.assertFalse(frappe.new_doc("Item").is_stock_item)
		self.assertEqual(get_selling_setting("skip_delivery_note_for_service_items"), 1)
		self.assertEqual(get_selling_setting("dn_required"), "No")
		self.assertTrue(read_dock_entry(STOCK_DOCK_ENTRY))
		self.assertTrue(read_sidebar_item(DELIVERY_NOTE_IN_SELLING))

		set_feature_enabled("stock", True)

		self.assertFalse(get_field("Sales Order Item", "warehouse").hidden)
		self.assertTrue(frappe.new_doc("Item").is_stock_item)
		self.assertEqual(get_selling_setting("skip_delivery_note_for_service_items"), skip_delivery_before)
		self.assertFalse(read_dock_entry(STOCK_DOCK_ENTRY))
		self.assertFalse(read_sidebar_item(DELIVERY_NOTE_IN_SELLING))
		self.assertEqual(frappe.get_all("Property Setter", pluck="name", order_by="name"), property_setters_before)
		self.assertEqual(get_app_rail("erpnext", upto="site"), site_rail_before)
		self.assertEqual(frappe.get_all("Custom Sidebar", pluck="name", order_by="name"), sidebar_layers_before)
		self.assertFalse(frappe.get_all("A La Carte Change"))

	def test_migrate_keeps_a_turned_off_feature_off(self):
		set_feature_enabled("stock", False)
		changes = frappe.db.count("A La Carte Change")

		sync_and_reconcile()

		self.assertTrue(get_field("Sales Order Item", "warehouse").hidden)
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
