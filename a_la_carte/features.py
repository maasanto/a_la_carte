from pathlib import Path
from typing import NamedTuple

import frappe
import yaml

FEATURES_FOLDER = Path(__file__).parent / "features"


class Change(NamedTuple):
	"""One value a turned-off feature sets. What the columns name depends on `kind`:

	- Property: the DocField property `attribute` of field `target` in `reference_doctype`;
	- Setting: field `target` of the Single `reference_doctype`;
	- Dock: the entry `attribute` (a dock key) of app `target`'s dock;
	- Sidebar: the item linking to `attribute` in sidebar `target`.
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

	def is_in_use(self) -> bool:
		doctype = self.definition.get("in_use_when")
		return bool(doctype and frappe.db.exists(doctype, {}))

	def get_changes(self) -> list[Change]:
		return [
			*self.get_field_changes(),
			*self.get_setting_changes(),
			*self.get_navigation_changes(),
		]

	def get_field_changes(self) -> list[Change]:
		"""Defaults come before hiding: Frappe refuses to hide a mandatory field that has no default."""
		changes = []
		for doctype, rules in self.definition.get("doctypes", {}).items():
			for fieldname, properties in rules.get("set", {}).items():
				changes += [
					self.change("Property", doctype, fieldname, prop, value) for prop, value in properties.items()
				]
			hidden = [*rules.get("hide", []), *self.get_hidden_links(doctype)]
			changes += [self.change("Property", doctype, fieldname, "hidden", 1) for fieldname in hidden]
		return changes

	def get_hidden_links(self, doctype: str) -> list[str]:
		targets = set(self.definition.get("hide_links_to", []))
		return [
			field.fieldname
			for field in frappe.get_meta(doctype).fields
			if field.fieldtype == "Link" and field.options in targets
		]

	def get_setting_changes(self) -> list[Change]:
		return [
			self.change("Setting", doctype, fieldname, "value", value)
			for doctype, values in self.definition.get("settings", {}).items()
			for fieldname, value in values.items()
		]

	def get_navigation_changes(self) -> list[Change]:
		dock = [
			self.change("Dock", "Dock", app, f"Sidebar|{module}|", 1)
			for app, modules in self.definition.get("dock", {}).items()
			for module in modules
		]
		sidebar = [
			self.change("Sidebar", "Sidebar", sidebar, link_to, 1)
			for sidebar, links in self.definition.get("sidebar", {}).items()
			for link_to in links
		]
		return dock + sidebar

	def change(self, kind, doctype, target, attribute, value) -> Change:
		return Change(self.name, kind, doctype, target, attribute, str(value))


def get_features() -> list[Feature]:
	return [
		Feature(path.stem, yaml.safe_load(path.read_text()))
		for path in sorted(FEATURES_FOLDER.glob("*.yaml"))
	]
