"""Portal menu entries of a turned-off feature, found by route: the title is translated and an
admin may rename it, while the route is what Portal Settings itself matches entries on."""

import frappe

from a_la_carte.features import Change


def get_portal_menu_filters(change: Change) -> dict:
	"""Only the standard menu: an entry the admin added to the custom menu is theirs to keep."""
	return {"parent": "Portal Settings", "parentfield": "menu", "route": change.target}


def portal_menu_entry_exists(change: Change) -> bool:
	return bool(frappe.db.exists("Portal Menu Item", get_portal_menu_filters(change)))


def read_portal_menu_entry(change: Change) -> int | None:
	return frappe.db.get_value("Portal Menu Item", get_portal_menu_filters(change), change.attribute)


def write_portal_menu_entry(change: Change, enabled):
	"""The portal sidebar cache is cleared by the `frappe.clear_cache` that ends every reconcile."""
	frappe.db.set_value(
		"Portal Menu Item", get_portal_menu_filters(change), change.attribute, enabled, update_modified=False
	)
