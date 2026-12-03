import frappe
from frappe import _
from frappe.model.document import Document

from a_la_carte.features import get_features
from a_la_carte.reconcile import describe_skipped, reconcile


class ALaCarteSettings(Document):
	def validate(self):
		self.sync_feature_rows()

	def on_update(self):
		self.warn_about_features_in_use()
		skipped = reconcile(self.get_turned_off())
		if skipped:
			frappe.msgprint(describe_skipped(skipped), title=_("Some fields kept"), indicator="orange")

	def sync_feature_rows(self):
		features = {feature.name: feature for feature in get_features()}
		self.set("features", [row for row in self.features if row.feature in features])

		known = {row.feature for row in self.features}
		for name in features.keys() - known:
			self.append("features", {"feature": name, "enabled": 1})

		for row in self.features:
			definition = features[row.feature].definition
			row.title = definition["title"]
			row.description = definition.get("description")
			row.icon = definition.get("icon")

	def get_turned_off(self) -> set[str]:
		return {row.feature for row in self.features if not row.enabled}

	def set_enabled(self, feature: str, enabled: bool):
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


@frappe.whitelist()
def set_feature_enabled(feature: str, enabled: bool):
	settings = frappe.get_single("A La Carte Settings")
	settings.check_permission("write")
	settings.set_enabled(feature, enabled)
	settings.save()
