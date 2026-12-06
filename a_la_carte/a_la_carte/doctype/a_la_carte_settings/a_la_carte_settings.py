import json
from collections import Counter

import frappe
from frappe import _
from frappe.model.document import Document

from a_la_carte.features import get_features, with_dependents
from a_la_carte.reconcile import get_stored_hidden_from_search, reconcile


class ALaCarteSettings(Document):
	def onload(self):
		self.set_onload("in_use", [feature.name for feature in get_features() if feature.is_in_use()])

	def validate(self):
		self.sync_feature_rows()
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
		skipped = Counter(change.feature for change in reconcile(self.get_turned_off()))
		# Skipped changes are retried on every reconcile, so the count is rewritten each time:
		# also during after_migrate, where nobody would see a message.
		for row in self.features:
			if row.kept_customized != skipped[row.feature]:
				row.db_set("kept_customized", skipped[row.feature], update_modified=False)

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
					"hides": json.dumps(feature.count_hidden()),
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


def add_hidden_from_search_to_boot(bootinfo):
	bootinfo.a_la_carte_hidden_from_search = get_stored_hidden_from_search()


@frappe.whitelist()
def set_feature_enabled(feature: str, enabled: bool):
	settings = frappe.get_single("A La Carte Settings")
	settings.check_permission("write")
	settings.set_enabled(feature, enabled)
	settings.save()
