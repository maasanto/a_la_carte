"""Bring the site in line with the features turned off in A La Carte Settings.

Every change a turned-off feature makes is recorded as an A La Carte Change, with the value it
replaced. Turning the feature back on undoes exactly those changes, so the admin's own choices are
never touched:

- a field property an admin already customised is left alone and reported;
- a value an admin changed after the feature set it is kept when the feature is turned back on.
"""

import frappe
from frappe import _
from frappe.desk.doctype.custom_sidebar.address import SidebarAddress
from frappe.desk.doctype.custom_sidebar.custom_sidebar import (
	arrangement_of,
	drop_layers_saying_nothing,
	write_layer,
)
from frappe.desk.doctype.dock.dock import _save_layer, dock_key, get_dock, resolve_app_dock

from a_la_carte.features import Change, get_features

LEDGER_DOCTYPE = "A La Carte Change"


def can_choose_features() -> bool:
	return "System Manager" in frappe.get_roles()


def sync_and_reconcile():
	frappe.get_single("A La Carte Settings").save(ignore_permissions=True)


def reconcile(turned_off: set[str]) -> list[Change]:
	"""Apply the changes of the `turned_off` features, revert all others. Return the changes skipped."""
	# Dock and sidebar layers are cached in redis as they are written. A rollback would leave the
	# cache naming layers that were never committed, and every desk boot would fail on them.
	frappe.db.after_rollback.add(frappe.clear_cache)

	wanted = {}
	for feature in get_features():
		if feature.name in turned_off:
			for change in feature.get_changes():
				wanted.setdefault(change.key, change)

	applied = {}
	rows = frappe.get_all(
		LEDGER_DOCTYPE, fields=["name", *Change._fields, "previous_value"], order_by="creation desc"
	)
	for row in rows:
		change = Change(*(row[field] for field in Change._fields))
		applied[change.key] = (row, change)

	# Newest first, so a field is shown again before the default that allowed hiding it is dropped.
	for key, (row, change) in applied.items():
		if key not in wanted:
			revert(change, row.previous_value)
			frappe.delete_doc(LEDGER_DOCTYPE, row.name, ignore_permissions=True)

	skipped = []
	for key, change in wanted.items():
		if key not in applied and target_exists(change) and not apply(change):
			skipped.append(change)

	frappe.clear_cache()
	return skipped


def apply(change: Change) -> bool:
	"""Apply `change` and record it. Return False when an admin customisation is in the way."""
	if change.kind == "Property":
		if get_property_setter(change):
			return False
		previous_value = None
		frappe.make_property_setter(
			{
				"doctype": change.reference_doctype,
				"fieldname": change.target,
				"property": change.attribute,
				"value": change.value,
			},
			is_system_generated=True,
		)
	else:
		read, write = VALUE_KINDS[change.kind]
		previous_value = read(change)
		if str(previous_value) == change.value:
			return True
		write(change, change.value)

	frappe.get_doc({"doctype": LEDGER_DOCTYPE, **change._asdict(), "previous_value": previous_value}).insert(
		ignore_permissions=True
	)
	return True


def revert(change: Change, previous_value: str | None):
	if change.kind == "Property":
		property_setter = get_property_setter(change)
		if property_setter and property_setter.value == change.value:
			frappe.delete_doc("Property Setter", property_setter.name, ignore_permissions=True)
		return

	read, write = VALUE_KINDS[change.kind]
	if str(read(change)) == change.value:
		write(change, previous_value)


def target_exists(change: Change) -> bool:
	if change.kind in ("Property", "Setting"):
		return bool(frappe.get_meta(change.reference_doctype).get_field(change.target))
	if change.kind == "Dock":
		return any(dock_key(entry) == change.attribute for entry in get_app_rail(change.target, upto="app"))
	if change.kind == "Sidebar":
		return frappe.db.exists("Sidebar", change.target) and read_sidebar_item(change) is not None
	if change.kind == "Global Search":
		return bool(frappe.db.exists("DocType", change.target))
	return bool(frappe.db.exists(change.reference_doctype, change.target))


def get_property_setter(change: Change):
	return frappe.db.get_value(
		"Property Setter",
		{"doc_type": change.reference_doctype, "field_name": change.target, "property": change.attribute},
		["name", "value"],
		as_dict=True,
	)


def read_setting(change: Change):
	return frappe.db.get_single_value(change.reference_doctype, change.target)


def write_setting(change: Change, value):
	frappe.db.set_single_value(change.reference_doctype, change.target, value)


def read_record(change: Change):
	return frappe.db.get_value(change.reference_doctype, change.target, change.attribute)


def write_record(change: Change, value):
	frappe.db.set_value(change.reference_doctype, change.target, change.attribute, value)


def read_global_search(change: Change) -> str:
	"""The doctype's position in Global Search Settings, which sets its priority, or "0" if unlisted."""
	row = next(
		(row for row in get_global_search_settings().allowed_in_global_search if row.document_type == change.target),
		None,
	)
	return str(row.idx) if row else "0"


def write_global_search(change: Change, position):
	"""List the doctype back at `position`, or unlist it for "0"."""
	settings = get_global_search_settings()
	rows = [row.document_type for row in settings.allowed_in_global_search if row.document_type != change.target]
	if position and position != "0":
		rows.insert(int(position) - 1, change.target)

	settings.set("allowed_in_global_search", [{"document_type": doctype} for doctype in rows])
	settings.flags.a_la_carte_reconciling = True
	settings.save(ignore_permissions=True)


def get_global_search_settings():
	return frappe.get_single("Global Search Settings")


def keep_hidden_doctypes_out_of_global_search(settings, method=None):
	"""Global Search Settings' Reset to default lists every doctype again, hidden ones included."""
	if settings.flags.a_la_carte_reconciling:
		return

	hidden = set(
		frappe.get_all(LEDGER_DOCTYPE, filters={"kind": "Global Search"}, pluck="target", distinct=True)
	)
	if hidden:
		settings.set(
			"allowed_in_global_search",
			[row for row in settings.allowed_in_global_search if row.document_type not in hidden],
		)


def get_app_rail(app: str, upto: str) -> list[dict]:
	return resolve_app_dock(app, upto=upto, gated=False)


def read_dock_entry(change: Change) -> int | None:
	rail = get_app_rail(change.target, upto="site")
	return next((entry["hidden"] for entry in rail if dock_key(entry) == change.attribute), None)


def write_dock_entry(change: Change, hidden):
	"""Rewrite the site layer of an app's dock with one entry's visibility changed.

	A site layer replaces the whole rail, so it is written from the rail everyone sees today. When it
	ends up identical to the app's own dock it is deleted: a redundant layer would otherwise freeze
	the rail and hide entries a later upgrade adds.
	"""
	app = change.target
	rail = get_app_rail(app, upto="site")
	items = [
		{**entry, "hidden": int(hidden or 0) if dock_key(entry) == change.attribute else entry["hidden"]}
		for entry in rail
	]
	_save_layer(app, items, user=None, require_visible=False)

	site_layer = get_dock(app)
	if site_layer and get_app_rail(app, upto="site") == get_app_rail(app, upto="app"):
		frappe.delete_doc("Dock", site_layer.name, ignore_permissions=True)


def read_sidebar_item(change: Change) -> int | None:
	items = arrangement_of(SidebarAddress.of(sidebar=change.target), None)
	return next((item["hidden"] for item in items if item.get("link_to") == change.attribute), None)


def write_sidebar_item(change: Change, hidden):
	"""Rewrite the site layer of a sidebar with one item's visibility changed. The layer stores only
	what differs from the sidebar below it, and is deleted once it says nothing."""
	address = SidebarAddress.of(sidebar=change.target)
	items = [
		{**item, "hidden": int(hidden or 0) if item.get("link_to") == change.attribute else item["hidden"]}
		for item in arrangement_of(address, None)
	]
	write_layer(address, None, items)

	layer = address.layer(None)
	if layer:
		drop_layers_saying_nothing([layer.name])


VALUE_KINDS = {
	"Setting": (read_setting, write_setting),
	"Dock": (read_dock_entry, write_dock_entry),
	"Sidebar": (read_sidebar_item, write_sidebar_item),
	"Record": (read_record, write_record),
	"Global Search": (read_global_search, write_global_search),
}


def describe_skipped(skipped: list[Change]) -> str:
	return _("These fields were already customised and were left as they are: {0}").format(
		", ".join(f"{change.reference_doctype} {change.target}" for change in skipped)
	)
