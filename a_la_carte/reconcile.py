"""Bring the site in line with the features turned off in A La Carte Settings.

Every change a turned-off feature makes is recorded as an A La Carte Change, with the value it
replaced. Turning the feature back on undoes exactly those changes, so the admin's own choices are
never touched:

- a field property an admin already customised is left alone and reported;
- a value an admin changed after the feature set it is kept when the feature is turned back on.
"""

import json

import frappe
from frappe.desk.doctype.dock.dock import _save_layer, dock_key, get_dock, resolve_app_dock

from a_la_carte.features import Change, get_features
from a_la_carte.onboarding import write_onboarding_step
from a_la_carte.sidebar_layers import (
	SidebarAddress,
	arrangement_of,
	drop_layer_saying_nothing,
	write_layer,
)
from a_la_carte.workspace_blocks import (
	read_dashboard_row,
	read_workspace_block,
	write_dashboard_row,
	write_workspace_block,
)

LEDGER_DOCTYPE = "A La Carte Change"


def can_choose_features() -> bool:
	return "System Manager" in frappe.get_roles()


def sync_and_reconcile():
	frappe.get_single("A La Carte Settings").save(ignore_permissions=True)


def turn_every_feature_back_on():
	"""Undo every change before uninstalling: the log of what to restore goes with the app."""
	settings = frappe.get_single("A La Carte Settings")
	for row in settings.features:
		row.enabled = 1
	settings.save(ignore_permissions=True)


def get_stored_hidden_from_search() -> dict[str, list[str]]:
	"""Reads the raw stored value: between a code update and its migrate the field is not in the
	meta yet, and `get_single_value` would fail every desk boot."""
	return frappe.parse_json(frappe.db.get_singles_dict("A La Carte Settings").get("hidden_from_search")) or {}


def clear_cache_on_rollback():
	"""Dock and sidebar layers are cached in redis as they are written. A rollback would leave the
	cache naming layers that were never committed, and every desk boot would fail on them."""
	frappe.db.after_rollback.add(frappe.clear_cache)


def reconcile(turned_off: set[str]) -> list[Change]:
	"""Apply the changes of the `turned_off` features, revert all others. Return the changes skipped."""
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

	to_revert = [(row, change) for key, (row, change) in applied.items() if key not in wanted]
	to_apply = [change for key, change in wanted.items() if key not in applied]
	progress = Progress(len(to_revert) + len(to_apply))

	# Newest first, so a field is shown again before the default that allowed hiding it is dropped.
	for row, change in to_revert:
		revert(change, row.previous_value)
		frappe.db.delete(LEDGER_DOCTYPE, {"name": row.name})
		progress.advance()

	skipped = []
	for change in to_apply:
		if target_exists(change) and not apply(change):
			skipped.append(change)
		progress.advance()

	frappe.clear_cache()
	return skipped


class Progress:
	"""Tells the settings menu how far a reconcile got, every whole step of `STEP` percent: a
	reconcile can run thousands of changes and a message each would flood the socket."""

	EVENT = "a_la_carte_progress"
	STEP = 5

	def __init__(self, total: int):
		self.total = total
		self.done = 0
		self.published = 0

	def advance(self):
		self.done += 1
		percent = self.done * 100 // self.total
		if percent - self.published >= self.STEP or self.done == self.total:
			self.published = percent
			frappe.publish_realtime(self.EVENT, {"percent": percent}, user=frappe.session.user)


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
		# A record already at the value is logged anyway: if an admin turns it back on while the
		# feature is off, the next reconcile sees it as handled and leaves it alone.
		if str(previous_value) == change.value and change.kind != "Record":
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
			frappe.db.delete("Property Setter", {"name": property_setter.name})
		return

	if not target_exists(change):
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
	"""Leaves `modified` alone: a newer `modified` than its JSON stops migrate updating a standard record."""
	frappe.db.set_value(change.reference_doctype, change.target, change.attribute, value, update_modified=False)


def read_global_search(change: Change) -> str:
	"""The order of global search, which sets search priority, as JSON, or "0" if the doctype is
	unlisted. It includes the doctypes features already unlisted, at their own places, so whichever
	feature comes back first, every doctype returns to its original rank."""
	listed = get_global_search_doctypes()
	if change.target not in listed:
		return "0"

	unlisted = frappe.get_all(
		LEDGER_DOCTYPE,
		filters={"kind": "Global Search"},
		fields=["target", "previous_value"],
		order_by="creation",
	)
	for row in unlisted:
		if row.target not in listed:
			insert_in_order(listed, row.target, json.loads(row.previous_value))
	return json.dumps(listed)


def write_global_search(change: Change, order: str | None):
	"""Unlist the doctype for "0", or list it back at its place in `order`."""
	listed = [doctype for doctype in get_global_search_doctypes() if doctype != change.target]
	if order and order != "0" and frappe.db.exists("DocType", change.target):
		insert_in_order(listed, change.target, json.loads(order))

	settings = frappe.get_single("Global Search Settings")
	settings.set("allowed_in_global_search", [{"document_type": doctype} for doctype in listed])
	settings.flags.a_la_carte_reconciling = True
	settings.save(ignore_permissions=True)


def insert_in_order(listed: list[str], doctype: str, order: list[str]):
	"""Insert `doctype` into `listed` right after the last doctype that came before it in `order`."""
	before = order[: order.index(doctype)]
	position = max((listed.index(other) + 1 for other in before if other in listed), default=0)
	listed.insert(position, doctype)


def get_global_search_doctypes() -> list[str]:
	"""The listed doctypes in order, without rows left by a doctype that no longer exists: Global
	Search Settings refuses to save with one."""
	listed = [row.document_type for row in frappe.get_single("Global Search Settings").allowed_in_global_search]
	existing = set(frappe.get_all("DocType", filters={"name": ["in", listed or [""]]}, pluck="name"))
	return [doctype for doctype in listed if doctype in existing]


def keep_hidden_doctypes_out_of_global_search(settings, method=None):
	"""Global Search Settings' Reset to default lists every doctype again, hidden ones included."""
	if settings.flags.a_la_carte_reconciling:
		return

	hidden_doctypes = set(get_stored_hidden_from_search().get("doctypes", []))
	if hidden_doctypes:
		settings.set(
			"allowed_in_global_search",
			[row for row in settings.allowed_in_global_search if row.document_type not in hidden_doctypes],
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
	clear_cache_on_rollback()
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
	clear_cache_on_rollback()
	write_layer(address, None, items)
	drop_layer_saying_nothing(address, None)


VALUE_KINDS = {
	"Setting": (read_setting, write_setting),
	"Dock": (read_dock_entry, write_dock_entry),
	"Sidebar": (read_sidebar_item, write_sidebar_item),
	"Record": (read_record, write_record),
	"Global Search": (read_global_search, write_global_search),
	"Workspace Block": (read_workspace_block, write_workspace_block),
	"Dashboard Row": (read_dashboard_row, write_dashboard_row),
	"Onboarding Step": (read_record, write_onboarding_step),
}

