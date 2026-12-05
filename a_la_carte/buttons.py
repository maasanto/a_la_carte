import frappe

from a_la_carte.features import get_features


def get_forms_with_buttons() -> list[str]:
	"""The forms some feature takes buttons off, which load the script that drops them."""
	return sorted({doctype for feature in get_features() for doctype in feature.definition.get("buttons", {})})


def get_hidden_buttons(turned_off: set[str]) -> dict[str, list[str]]:
	hidden = {}
	for feature in get_features():
		if feature.name in turned_off:
			for doctype, labels in feature.definition.get("buttons", {}).items():
				hidden.setdefault(doctype, set()).update(labels)
	return {doctype: sorted(labels) for doctype, labels in hidden.items()}


def add_hidden_buttons_to_boot(bootinfo):
	turned_off = frappe.get_cached_doc("A La Carte Settings").get_turned_off()
	bootinfo.a_la_carte_hidden_buttons = get_hidden_buttons(turned_off)
