"""The blocks of the workspaces that stay, and the rows of the dashboards that stay, which point at
what a turned-off feature hides: Selling's stock charts, a Delivery Note shortcut, a card of stock
reports.

Only what the apps ship is hidden. A block or row an admin added stays, like a report they built.

A workspace's blocks are hidden in its site layer, the Custom Workspace that also holds the
layout an admin edits, so the standard workspace is never written. A dashboard has no site layer,
so its rows are removed from the standard record itself, leaving `modified` alone as
`write_record` does.
"""

import json
from pathlib import Path

import frappe
from frappe import scrub
from frappe.modules import get_module_path

BLOCK_SOURCES = {
	"chart": ("charts", "chart_name"),
	"number_card": ("number_cards", "number_card_name"),
	"shortcut": ("shortcuts", "link_to"),
	"quick_list": ("quick_lists", "document_type"),
}
DASHBOARD_ROWS = {"charts": "chart", "cards": "card"}


def get_block_changes(feature) -> list:
	"""Workspaces and dashboards of the feature's own modules are left out: they leave the desk whole."""
	hidden = feature.get_hidden_from_search()
	modules = feature.definition.get("search", {}).get("modules", [])
	targets = {
		"DocType": set(hidden["doctypes"]),
		"Report": set(hidden["reports"]),
		"Page": set(hidden["pages"]),
		"Dashboard Chart": get_pointing_at("Dashboard Chart", hidden),
		"Number Card": get_pointing_at("Number Card", hidden),
	}
	workspaces = frappe.get_all(
		"Workspace",
		filters={"standard": 1, "public": 1, "name": ["not in", hidden["workspaces"] or [""]]},
		pluck="name",
		order_by="name",
	)
	dashboards = frappe.get_all(
		"Dashboard",
		filters={"is_standard": 1, "module": ["not in", modules or [""]]},
		fields=["name", "module"],
		order_by="name",
	)
	return [
		*(
			feature.change("Workspace Block", "Workspace", workspace, key, 1)
			for workspace in workspaces
			for key in get_hidden_blocks(frappe.get_doc("Workspace", workspace), targets)
		),
		*(
			feature.change("Dashboard Row", "Dashboard", dashboard.name, key, 1)
			for dashboard in dashboards
			for key in get_hidden_rows(get_shipped_dashboard(dashboard), targets)
		),
	]


def get_pointing_at(doctype: str, hidden: dict[str, list[str]]) -> set[str]:
	"""Charts or number cards built on a hidden doctype or report. An empty list is left out of the
	filters: `in ("")` also matches every record whose field is empty, so nearly all of them."""
	or_filters = {
		field: ["in", names]
		for field, names in (("document_type", hidden["doctypes"]), ("report_name", hidden["reports"]))
		if names
	}
	if not or_filters:
		return set()
	return set(frappe.get_all(doctype, or_filters=or_filters, pluck="name"))


def get_hidden_blocks(workspace, targets: dict[str, set[str]]) -> list[str]:
	"""The app's blocks of `workspace` that point at a target. A card goes only once every link
	on it does: the links of a card cannot be hidden one by one from the site layer."""
	rows = {"card": {card["label"]: card["links"] or [] for card in workspace.get_link_groups()}}
	for block_type, (table, _target_field) in BLOCK_SOURCES.items():
		rows[block_type] = {row.label: row for row in workspace.get(table)}

	def points_at_target(block_type, row) -> bool:
		if block_type == "card":
			return bool(row) and all(link["link_to"] in targets.get(link["link_type"], ()) for link in row)
		if block_type == "shortcut":
			return row.link_to in targets.get(row.type, ())
		if block_type == "quick_list":
			return row.document_type in targets["DocType"]
		target_doctype = "Dashboard Chart" if block_type == "chart" else "Number Card"
		return row.get(BLOCK_SOURCES[block_type][1]) in targets[target_doctype]

	hidden = []
	for block in json.loads(workspace.content or "[]"):
		key = block_key(block)
		row = rows.get(block["type"], {}).get(block_name(block))
		if row is not None and points_at_target(block["type"], row) and key not in hidden:
			hidden.append(key)
	return hidden


def get_shipped_dashboard(dashboard) -> dict:
	"""The dashboard as its app ships it. The record cannot tell: the rows a feature hides are gone
	from it, and a feature must keep naming them for as long as it is off."""
	name = scrub(dashboard.name)
	path = Path(get_module_path(dashboard.module, f"{dashboard.module}_dashboard", name, f"{name}.json"))
	return json.loads(path.read_text()) if path.exists() else {}


def get_hidden_rows(dashboard: dict, targets: dict[str, set[str]]) -> list[str]:
	pointed_at = {"charts": targets["Dashboard Chart"], "cards": targets["Number Card"]}
	return [
		f"{table}|{row.get(field)}"
		for table, field in DASHBOARD_ROWS.items()
		for row in dashboard.get(table, [])
		if row.get(field) in pointed_at[table]
	]


def block_name(block: dict) -> str | None:
	return (block.get("data") or {}).get(f"{block['type']}_name")


def block_key(block: dict) -> str:
	return f"{block['type']}|{block_name(block)}"


def get_app_layout(workspace: str) -> list[dict]:
	return json.loads(frappe.db.get_value("Workspace", workspace, "content") or "[]")


def get_layout(workspace: str) -> list[dict]:
	"""The blocks everyone sees: the site layer's layout if it has one, else the app's."""
	content = frappe.db.get_value("Custom Workspace", workspace, "content")
	return json.loads(content) if content else get_app_layout(workspace)


def read_workspace_block(change) -> str | None:
	"""The block and the layout it sits in as JSON, "1" when it is not shown, or None once an
	upgrade dropped the workspace: there is nothing left to show it back in."""
	if not frappe.db.exists("Workspace", change.target):
		return None
	layout = get_layout(change.target)
	block = next((block for block in layout if block_key(block) == change.attribute), None)
	if not block:
		return "1"
	layered = bool(frappe.db.get_value("Custom Workspace", change.target, "content"))
	return json.dumps({"block": block, "layout": layout, "layered": layered})


def write_workspace_block(change, value: str):
	"""Hide the block for "1", or show it back where it stood in the layout `value` recorded.

	A block the app stopped shipping stays out. Once every block is back and the layout is the one
	the first hide found, a workspace that had no layout of its own drops its layer, so the app's
	layout, upgrades included, applies again."""
	layout = get_layout(change.target)
	if value == "1":
		layout.remove(next(block for block in layout if block_key(block) == change.attribute))
		save_layout(change.target, layout)
		return

	shown = json.loads(value)
	if change.attribute not in {block_key(block) for block in get_app_layout(change.target)}:
		return
	insert_in_order(layout, shown["block"], shown["layout"], identify=lambda block: block.get("id"))
	if layout == shown["layout"] and not shown["layered"]:
		layout = get_app_layout(change.target)
	save_layout(change.target, layout)


def insert_in_order(items: list, item, order: list, identify):
	"""Insert `item` into `items` right after the last item that came before it in `order`."""
	keys = [identify(other) for other in order]
	before = set(keys[: keys.index(identify(item))])
	position = max((index + 1 for index, other in enumerate(items) if identify(other) in before), default=0)
	items.insert(position, item)


def save_layout(workspace: str, layout: list[dict]):
	"""Write `layout` to the workspace's site layer. A layout identical to the app's is dropped, and
	so is a layer left saying nothing: either would freeze the workspace against app updates.

	ponytail: a workspace stays on the layout it had while a feature hides one of its blocks, so an
	upgrade's layout changes reach it only once the feature is back on."""
	if frappe.db.exists("Custom Workspace", workspace):
		layer = frappe.get_doc("Custom Workspace", workspace)
	else:
		layer = frappe.get_doc({"doctype": "Custom Workspace", "workspace": workspace})

	layer.content = None if layout == get_app_layout(workspace) else json.dumps(layout)

	if not says_nothing(layer):
		layer.save(ignore_permissions=True)
	elif not layer.is_new():
		frappe.delete_doc("Custom Workspace", workspace, ignore_permissions=True)


def says_nothing(layer) -> bool:
	return layer.visibility in (None, "", "Inherit") and not any(
		(
			layer.content,
			json.loads(layer.widgets or "{}"),
			layer.added_roles,
			layer.removed_roles,
			layer.icon,
			layer.indicator_color,
			layer.override_sequence,
		)
	)


def get_dashboard_rows(dashboard, table: str) -> list[dict]:
	return [row.as_dict(no_default_fields=True) for row in dashboard.get(table)]


def read_dashboard_row(change) -> str | None:
	"""The row and the rows around it as JSON, "1" when the dashboard does not show it, or None
	once an upgrade dropped the dashboard."""
	if not frappe.db.exists("Dashboard", change.target):
		return None
	table, name = change.attribute.split("|", 1)
	rows = get_dashboard_rows(frappe.get_doc("Dashboard", change.target), table)
	row = next((row for row in rows if row[DASHBOARD_ROWS[table]] == name), None)
	if not row:
		return "1"
	return json.dumps({"row": row, "rows": rows}, default=str)


def write_dashboard_row(change, value: str):
	"""Remove the row for "1", or put it back after the rows it followed, unless the app stopped
	shipping it. Writes the rows directly: saving the dashboard would bump its `modified`, and
	migrate stops updating a standard record newer than its JSON.

	ponytail: a migrate that re-imports a newer dashboard JSON shows the rows again while the
	feature is off, as it re-enables a disabled report; switching the feature off and on hides them."""
	table, name = change.attribute.split("|", 1)
	field = DASHBOARD_ROWS[table]
	dashboard = frappe.get_doc("Dashboard", change.target)
	rows = get_dashboard_rows(dashboard, table)
	if value == "1":
		rows = [row for row in rows if row[field] != name]
	else:
		if name not in {row.get(field) for row in get_shipped_dashboard(dashboard).get(table, [])}:
			return
		shown = json.loads(value)
		insert_in_order(rows, shown["row"], shown["rows"], identify=lambda row: row[field])

	dashboard.set(table, rows)
	frappe.db.delete(dashboard.meta.get_field(table).options, {"parent": dashboard.name, "parentfield": table})
	for idx, row in enumerate(dashboard.get(table), start=1):
		row.idx = idx
		row.db_insert()
	dashboard.clear_cache()
