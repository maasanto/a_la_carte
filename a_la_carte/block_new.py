"""Refuse new records of the doctypes a turned-off feature lists under `block_new`.

Hiding a doctype does not stop anyone opening /app/delivery-note/new or posting to the API. Records
created before the feature was turned off stay readable, editable and cancellable, and a cancelled
one can be amended once: an amendment corrects an existing record rather than starting a new one.
"""

import frappe
from frappe import _
from frappe.utils.caching import site_cache

from a_la_carte.features import get_features


def block_new_records_of_turned_off_features(doc, method=None):
	if doc.doctype not in get_blockable_doctypes() or is_setting_up_the_site() or is_first_amendment(doc):
		return

	settings = frappe.get_cached_doc("A La Carte Settings")
	feature_title = get_blocked_doctypes(str(settings.modified)).get(doc.doctype)
	if feature_title:
		frappe.throw(
			_(
				"{0} is turned off, so no new {1} can be created. A System Manager can turn {0} back on from À la carte."
			).format(frappe.bold(_(feature_title)), _(doc.doctype)),
			title=_("{0} is turned off").format(_(feature_title)),
		)


def is_setting_up_the_site() -> bool:
	"""Installs, migrates, patches and the tests of every app create records of their own."""
	flags = frappe.flags
	return bool(flags.in_install or flags.in_migrate or flags.in_patch or frappe.in_test)


def is_first_amendment(doc) -> bool:
	"""Frappe accepts any number of amendments of one cancelled record; only the first corrects it."""
	amended_from = doc.get("amended_from")
	return bool(amended_from) and not frappe.db.exists(doc.doctype, {"amended_from": amended_from})


@site_cache()
def get_blockable_doctypes() -> frozenset[str]:
	"""Every doctype any feature may block, so other inserts cost a single set lookup."""
	return frozenset(doctype for feature in get_features() for doctype in feature.block_new)


@site_cache(maxsize=8)
def get_blocked_doctypes(settings_modified: str) -> dict[str, str]:
	"""The title of the turned-off feature blocking each doctype. Keyed on when the settings last
	changed, so a switch takes effect on every worker without clearing anything."""
	turned_off = frappe.get_cached_doc("A La Carte Settings").get_turned_off()
	return {
		doctype: feature.title
		for feature in get_features()
		if feature.name in turned_off
		for doctype in feature.block_new
	}
