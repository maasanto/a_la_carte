// Keeps what a turned-off feature hides out of the search bar (Ctrl+K). Frappe has no switch for
// "not offered in search" that leaves a doctype usable, so this filters the suggestions each
// `frappe.search.utils` source returns. The tests check that every source named here still exists.
(() => {
	const SUGGESTION_SOURCES = [
		"get_recent_pages",
		"get_frequent_links",
		"get_search_in_list",
		"get_creatables",
		"get_doctypes",
		"get_doctype_layouts",
		"get_reports",
		"get_pages",
		"get_workspaces",
		"get_dashboards",
		"get_executables",
	];

	const hidden = frappe.boot?.a_la_carte_hidden_from_search || {};
	const names = new Set([
		...(hidden.doctypes || []),
		...(hidden.reports || []),
		...(hidden.pages || []),
		...(hidden.workspaces || []),
	]);
	const utils = frappe.search?.utils;
	if (!names.size || !utils) return;

	const route_parts = (route) => {
		const parts = typeof route === "string" ? route.split("/") : route || [];
		return parts.map((part) => {
			try {
				return decodeURIComponent(String(part));
			} catch {
				return String(part);
			}
		});
	};

	const workspace_labels = () =>
		new Set(
			Object.values(frappe.workspaces || {})
				.filter((workspace) => (hidden.workspaces || []).includes(workspace.name))
				.map((workspace) => __("Open {0} Workspace", [__(workspace.title || workspace.name)]))
		);

	const is_hidden = (suggestion, hidden_workspaces) =>
		names.has(suggestion?.match) ||
		route_parts(suggestion?.route).some((part) => names.has(part)) ||
		hidden_workspaces.has(suggestion?.value);

	for (const source of SUGGESTION_SOURCES) {
		const original = utils[source];
		if (typeof original !== "function") continue;

		utils[source] = function (...args) {
			const suggestions = original.apply(this, args);
			if (!Array.isArray(suggestions)) return suggestions;

			const hidden_workspaces = workspace_labels();
			return suggestions.filter((suggestion) => !is_hidden(suggestion, hidden_workspaces));
		};
	}
})();
