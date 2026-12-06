from pathlib import Path
from typing import NamedTuple

import frappe
import yaml

from a_la_carte.alerts import get_alert_changes
from a_la_carte.onboarding import get_onboarding_changes
from a_la_carte.workspace_blocks import get_block_changes

FEATURES_FOLDER = Path(__file__).parent / "features"


class Change(NamedTuple):
	"""One value a turned-off feature sets. What the columns name depends on `kind`:

	- Property: the DocField property `attribute` of field `target` in `reference_doctype`;
	- Setting: field `target` of the Single `reference_doctype`;
	- Dock: the entry `attribute` (a dock key) of app `target`'s dock;
	- Sidebar: the item linking to `attribute` in sidebar `target`;
	- Record: field `attribute` of the record `target` of `reference_doctype`;
	- Global Search: whether doctype `target` is listed in Global Search Settings;
	- Workspace Block: whether the block `attribute` (type|name) of workspace `target` is hidden;
	- Dashboard Row: whether the row `attribute` (table|chart or card) of dashboard `target` is hidden.
	- Onboarding Step: field `attribute` of the step `target`, written like a Record.
	"""

	feature: str
	kind: str
	reference_doctype: str
	target: str
	attribute: str
	value: str

	@property
	def key(self):
		return (self.kind, self.reference_doctype, self.target, self.attribute)


class Feature(NamedTuple):
	name: str
	definition: dict

	@property
	def title(self):
		return self.definition["title"]

	@property
	def requires(self) -> list[str]:
		return self.definition.get("requires", [])

	def is_in_use(self) -> bool:
		doctype = self.definition.get("in_use_when")
		return bool(doctype and frappe.db.exists(doctype, {}))

	def get_changes(self) -> list[Change]:
		return [
			*self.get_field_changes(),
			*self.get_setting_changes(),
			*self.get_navigation_changes(),
			*self.get_search_changes(),
			*get_block_changes(self),
			*get_onboarding_changes(self),
			*get_alert_changes(self),
		]

	def count_hidden(self) -> dict[str, int]:
		"""What turning the feature off hides, as the settings menu names it."""
		counts = {"fields": 0, "reports": 0, "notifications": 0, "menu_entries": 0}
		for change in self.get_changes():
			if change.kind == "Property" and change.attribute == "hidden":
				counts["fields"] += 1
			elif change.kind == "Record" and change.reference_doctype == "Report":
				counts["reports"] += 1
			elif change.kind == "Record" and change.reference_doctype in ("Notification", "Auto Email Report"):
				counts["notifications"] += 1
			elif change.kind in ("Dock", "Sidebar"):
				counts["menu_entries"] += 1
		return counts

	def get_field_changes(self) -> list[Change]:
		"""Defaults come before hiding: Frappe refuses to hide a mandatory field that has no default."""
		changes = []
		for doctype, rules in self.definition.get("doctypes", {}).items():
			for fieldname, properties in rules.get("set", {}).items():
				changes += [
					self.change("Property", doctype, fieldname, prop, value) for prop, value in properties.items()
				]
			hidden = [
				*rules.get("hide", []),
				*self.get_present_fields(doctype, rules.get("hide_if_present", [])),
				*self.get_hidden_links(doctype),
			]
			changes += [self.change("Property", doctype, fieldname, "hidden", 1) for fieldname in hidden]
		return changes

	def get_present_fields(self, doctype: str, fieldnames: list[str]) -> list[str]:
		"""Fields only some installs have: one added by another app, or by a fork such as Dokos."""
		meta = frappe.get_meta(doctype)
		return [fieldname for fieldname in fieldnames if meta.has_field(fieldname)]

	def get_hidden_links(self, doctype: str) -> list[str]:
		targets = set(self.definition.get("hide_links_to", []))
		return [
			field.fieldname
			for field in frappe.get_meta(doctype).fields
			if field.fieldtype == "Link" and field.options in targets
		]

	def get_setting_changes(self) -> list[Change]:
		"""`settings_if_present` names settings only some installs have, as `hide_if_present` does
		for fields. Applying one the site lacks is already skipped (`target_exists`), but naming it
		where it does not exist fails the guard that every target exists, and reading the value back
		after a migrate fails the same way. A feature says here which of its settings a fork or an
		older release may not ship."""

		changes = [
			self.change("Setting", doctype, fieldname, "value", value)
			for doctype, values in self.definition.get("settings", {}).items()
			for fieldname, value in values.items()
		]
		return changes + [
			self.change("Setting", doctype, fieldname, "value", value)
			for doctype, values in self.definition.get("settings_if_present", {}).items()
			for fieldname, value in values.items()
			if frappe.get_meta(doctype).has_field(fieldname)
		]

	def get_navigation_changes(self) -> list[Change]:
		dock = [
			self.change("Dock", "Dock", app, f"Sidebar|{module}|", 1)
			for app, modules in self.definition.get("dock", {}).items()
			for module in modules
		]
		return dock + self.get_sidebar_changes()

	def get_sidebar_changes(self) -> list[Change]:
		"""Every entry of an app's module sidebar opening a doctype or report the feature keeps out
		of search. A sidebar stays reachable through what it keeps, such as Stock's through Item, and
		another feature's sidebar can link these too, such as Stock's to Quality Inspection. Dokos v5
		keys a sidebar's layer by its module, so a sidebar without one cannot be arranged."""
		hidden = self.get_hidden_from_search()
		hidden_names = {"DocType": set(hidden["doctypes"]), "Report": set(hidden["reports"])}
		sidebars = frappe.get_all("Sidebar", filters={"standard": 1, "module": ["is", "set"]}, pluck="name")
		rows = frappe.get_all(
			"Sidebar Item",
			filters={
				"parenttype": "Sidebar",
				"parent": ["in", sidebars or [""]],
				"link_to": ["in", [*hidden_names["DocType"], *hidden_names["Report"]] or [""]],
			},
			fields=["parent", "link_type", "link_to"],
			order_by="parent, idx",
		)
		# A sidebar can link a doctype and its report of the same name (Assets: Asset Maintenance),
		# and an item is addressed by its target alone.
		return list(
			dict.fromkeys(
				self.change("Sidebar", "Sidebar", row.parent, row.link_to, 1)
				for row in rows
				if row.link_to in hidden_names.get(row.link_type, ())
			)
		)

	def get_search_changes(self) -> list[Change]:
		"""Disables the standard reports only. A report an admin built stays usable: it only leaves the
		search bar, which filters every hidden report by name."""
		hidden = self.get_hidden_from_search()
		reports = [self.change("Record", "Report", report, "disabled", 1) for report in self.get_disabled_reports()]
		search = [
			self.change("Global Search", "Global Search Settings", doctype, "listed", 0)
			for doctype in hidden["doctypes"]
		]
		return reports + search

	def get_disabled_reports(self) -> list[str]:
		reports = self.get_hidden_from_search()["reports"]
		return frappe.get_all(
			"Report", filters={"name": ["in", reports or [""]], "is_standard": "Yes"}, pluck="name", order_by="name"
		)

	def get_hidden_from_search(self) -> dict[str, list[str]]:
		"""What the search bar and global search stop offering while the feature is off: the
		doctypes, reports, pages and workspaces of its modules, plus any named on their own,
		minus what it keeps. A report built on a hidden doctype goes too, whatever its module:
		ERPNext files BOM Search under Stock."""
		search = self.definition.get("search", {})
		modules = search.get("modules", [])
		keep = set(search.get("keep", []))

		def of_modules(doctype: str, **filters) -> list[str]:
			if not modules:
				return []
			return frappe.get_all(doctype, filters={"module": ["in", modules], **filters}, pluck="name")

		doctypes = set(of_modules("DocType", istable=0) + search.get("doctypes", [])) - keep
		reports = frappe.get_all(
			"Report",
			or_filters={"module": ["in", modules or [""]], "ref_doctype": ["in", list(doctypes) or [""]]},
			pluck="name",
		)
		hidden = {
			"doctypes": doctypes,
			"reports": reports + search.get("reports", []),
			"pages": of_modules("Page"),
			"workspaces": of_modules("Workspace", public=1),
		}
		return {kind: sorted(set(names) - keep) for kind, names in hidden.items()}

	def change(self, kind, doctype, target, attribute, value) -> Change:
		return Change(self.name, kind, doctype, target, attribute, str(value))


def get_features() -> list[Feature]:
	features = [Feature(path.stem, yaml.safe_load(path.read_text())) for path in FEATURES_FOLDER.glob("*.yaml")]
	return sorted(features, key=lambda feature: (feature.definition.get("sequence", 99), feature.name))


def with_dependents(turned_off: set[str]) -> set[str]:
	"""`turned_off`, plus every feature that requires one of them, directly or not."""
	features = get_features()
	off = set(turned_off)
	while dependents := {f.name for f in features if f.name not in off and off.intersection(f.requires)}:
		off |= dependents
	return off
