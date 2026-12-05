"""Keep onboarding from sending users to a feature that is off.

A workspace shows an onboarding until it is complete, and an onboarding counts a skipped step as
done. Both flags are site-wide progress that the onboarding itself writes, so a feature changes
them only through the ledger, which never touches a value the user set themselves.
"""

import frappe
from frappe.desk.doctype.module_onboarding.module_onboarding import update_completion


def get_onboarding_changes(feature) -> list:
	"""Skip the steps that lead to what `feature` hides, and mark its modules' onboardings complete."""
	hidden = feature.get_hidden_from_search()
	modules = feature.definition.get("search", {}).get("modules", [])
	onboardings = frappe.get_all(
		"Module Onboarding", filters={"module": ["in", modules or [""]]}, pluck="name", order_by="name"
	)
	return [
		*(
			feature.change("Onboarding Step", "Onboarding Step", step, "is_skipped", 1)
			for step in get_steps_leading_to(hidden)
		),
		*(feature.change("Record", "Module Onboarding", name, "is_complete", 1) for name in onboardings),
	]


def get_steps_leading_to(hidden: dict[str, list[str]]) -> list[str]:
	"""The steps that create, set up or open a hidden doctype, report or page. A page step's path
	names a doctype or a page, by name or as its route: `Tree/Warehouse`, `desk/stock-settings`."""
	doctypes = set(hidden["doctypes"])
	reports = set(hidden["reports"])
	names = doctypes | set(hidden["pages"])
	routes = names | {name.lower().replace(" ", "-") for name in names}
	steps = frappe.get_all("Onboarding Step", fields=["name", "reference_document", "reference_report", "path"])
	return sorted(
		step.name
		for step in steps
		if step.reference_document in doctypes
		or step.reference_report in reports
		or routes.intersection((step.path or "").split("/"))
	)


def write_onboarding_step(change, value):
	"""Bringing a step back reopens the onboardings it belongs to, which may have been completed
	while it was skipped. Frappe does the same when someone un-skips a step."""
	frappe.db.set_value(change.reference_doctype, change.target, change.attribute, value, update_modified=False)
	if str(value) != change.value:
		update_completion(change.target)
