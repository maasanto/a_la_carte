"""Takes the doctypes of turned-off features out of the Connections tab of forms. They are the
doctypes those features take out of search, so no feature has to list them twice."""

import json
from importlib.util import find_spec
from pathlib import Path


def get_doctypes_with_connections() -> list[str]:
	"""Every ERPNext doctype with a dashboard module. `override_doctype_dashboards` is keyed by
	doctype name with no wildcard, and the name is only spelt out in the doctype's JSON."""
	# ponytail: ERPNext dashboard modules only. Scanning every doctype JSON for `links` as well adds
	# about 100 ms to each process start, so a tab built from links alone, by another app, or by
	# another app's override running after this one, is left as it is.
	erpnext = Path(find_spec("erpnext").origin).parent
	return [
		json.loads(dashboard.with_name(f"{dashboard.parent.name}.json").read_text())["name"]
		for dashboard in erpnext.glob("*/doctype/*/*_dashboard.py")
	]


def hide_turned_off_doctypes(data: dict) -> dict:
	# Imported here: hooks.py imports this module, and loading hooks must not pull in the desk.
	from a_la_carte.reconcile import get_stored_hidden_from_search

	hidden = set(get_stored_hidden_from_search().get("doctypes", []))
	groups = [
		{**group, "items": [doctype for doctype in group["items"] if doctype not in hidden]}
		for group in data.get("transactions", [])
	]
	data["transactions"] = [group for group in groups if group["items"]]
	return data
