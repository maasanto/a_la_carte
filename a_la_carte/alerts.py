"""Notifications and Auto Email Reports about a turned-off feature are disabled, so nobody keeps
receiving alerts or emails for something the site no longer uses."""

import frappe

# Not imported from `reconcile`, which imports `features`, which imports this module.
LEDGER_DOCTYPE = "A La Carte Change"


def get_alert_changes(feature) -> list:
	"""Disable the notifications on the feature's hidden doctypes and the auto email reports of the
	reports it disables. One an admin creates after the feature was turned off is their choice and
	left alone."""
	turned_off_at = frappe.get_all(
		LEDGER_DOCTYPE, filters={"feature": feature.name}, pluck="creation", order_by="creation", limit=1
	)
	created_before = {"creation": ["<", turned_off_at[0]]} if turned_off_at else {}

	changes = []
	for doctype, link_field, linked in (
		("Notification", "document_type", feature.get_hidden_from_search()["doctypes"]),
		("Auto Email Report", "report", feature.get_disabled_reports()),
	):
		records = frappe.get_all(
			doctype,
			filters={link_field: ["in", linked or [""]], **created_before},
			pluck="name",
			order_by="name",
		)
		changes += [feature.change("Record", doctype, name, "enabled", 0) for name in records]
	return changes
