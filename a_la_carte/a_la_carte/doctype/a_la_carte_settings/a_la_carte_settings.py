import json

import frappe
from frappe import _
from frappe.model.document import Document

from a_la_carte.features import get_features, with_dependents
from a_la_carte.reconcile import describe_skipped, get_stored_hidden_from_search, reconcile


class ALaCarteSettings(Document):
	def validate(self):
		self.sync_feature_rows()
		for feature in get_features():
			feature.validate_block_new()
		self.hidden_from_search = json.dumps(self.get_hidden_from_search())

	def get_hidden_from_search(self) -> dict[str, list[str]]:
		turned_off = self.get_turned_off()
		hidden = {"doctypes": set(), "reports": set(), "pages": set(), "workspaces": set()}
		for feature in get_features():
			if feature.name in turned_off:
				for kind, names in feature.get_hidden_from_search().items():
					hidden[kind].update(names)
		return {kind: sorted(names) for kind, names in hidden.items()}

	def on_update(self):
		self.warn_about_features_in_use()
		skipped = reconcile(self.get_turned_off())
		if skipped:
			frappe.msgprint(describe_skipped(skipped), title=_("Some fields kept"), indicator="orange")

	def sync_feature_rows(self):
		"""One row per feature, in the features' order. A feature's switch survives a reorder."""
		enabled = {row.feature: row.enabled for row in self.features}
		self.set("features", [])
		for feature in get_features():
			self.append(
				"features",
				{
					"feature": feature.name,
					"enabled": enabled.get(feature.name, 1),
					"title": feature.title,
					"description": feature.definition.get("description"),
					"icon": feature.definition.get("icon"),
					"requires": ",".join(feature.requires),
				},
			)

	def get_turned_off(self) -> set[str]:
		"""The features switched off, and the ones that require them."""
		return with_dependents({row.feature for row in self.features if not row.enabled})

	def set_enabled(self, feature: str, enabled: bool):
		self.sync_feature_rows()
		row = next((row for row in self.features if row.feature == feature), None)
		if not row:
			frappe.throw(_("{0} is not a feature of À la carte.").format(frappe.bold(feature)))
		row.enabled = int(enabled)

	def warn_about_features_in_use(self):
		before = self.get_doc_before_save()
		newly_off = self.get_turned_off() - (before.get_turned_off() if before else set())

		for feature in get_features():
			if feature.name in newly_off and feature.is_in_use():
				frappe.msgprint(
					_(
						"{0} already has transactions on this site. They are kept, and reappear as soon as {0} is turned back on."
					).format(_(feature.title)),
					title=_("{0} hidden").format(_(feature.title)),
				)


def add_hidden_from_search_to_boot(bootinfo):
	bootinfo.a_la_carte_hidden_from_search = get_stored_hidden_from_search()


@frappe.whitelist()
def set_feature_enabled(feature: str, enabled: bool):
	settings = frappe.get_single("A La Carte Settings")
	settings.check_permission("write")
	settings.set_enabled(feature, enabled)
	settings.save()
