"""Refuse new records of the doctypes a turned-off feature lists under `block_new`.

Hiding a doctype does not stop anyone opening /app/delivery-note/new or posting to the API. Records
created before the feature was turned off stay readable, editable and cancellable. Amendments and
returns are new records too, and are refused until the feature is back on.
"""

import frappe
from frappe import _
from frappe.utils.caching import site_cache

from a_la_carte.features import get_features, with_dependents


def block_new_records_of_turned_off_features(doc, method=None):
	if doc.doctype not in get_blockable_doctypes() or is_setting_up_the_site() or is_auto_repeated(doc):
		return

	settings = frappe.get_cached_doc("A La Carte Settings")
	switched_off = frozenset(row.feature for row in settings.features if not row.enabled)
	feature_title = get_blocked_doctypes(switched_off).get(doc.doctype)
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


def is_auto_repeated(doc) -> bool:
	"""Auto Repeat disables its schedule for good on the first failed insert, and turning the
	feature back on would not enable it again."""
	return (doc.flags.updater_reference or {}).get("doctype") == "Auto Repeat"


@site_cache()
def get_blockable_doctypes() -> frozenset[str]:
	"""Every doctype any feature may block, so other inserts cost a single set lookup."""
	return frozenset(doctype for feature in get_features() for doctype in feature.block_new)


@site_cache()
def get_blocked_doctypes(switched_off: frozenset[str]) -> dict[str, str]:
	"""The title of the turned-off feature blocking each doctype, for the features switched off."""
	turned_off = with_dependents(switched_off)
	return {
		doctype: feature.title
		for feature in get_features()
		if feature.name in turned_off
		for doctype in feature.block_new
	}
