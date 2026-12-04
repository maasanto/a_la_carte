// Keeps what a turned-off feature hides out of the search bar (Ctrl+K). Frappe has no switch for
// "not offered in search" that leaves a doctype usable, so this filters the suggestions each
// `frappe.search.utils` source returns. The tests check that every source named here still exists.
const A_LA_CARTE_SUGGESTION_SOURCES = [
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

// Workspace suggestions carry no route, only the label Frappe builds from the workspace.
function a_la_carte_hidden_workspace_labels(hidden) {
	const workspaces = new Set(hidden.workspaces || []);
	return new Set(
		Object.values(frappe.workspaces || {})
			.filter((workspace) => workspaces.has(workspace.name))
			.map((workspace) =>
				__("Open {0} Workspace", [__(workspace.title || workspace.label || workspace.name)])
			)
	);
}

function a_la_carte_route_parts(route) {
	const parts = typeof route === "string" ? route.split("/") : route || [];
	return parts.map((part) => {
		try {
			return decodeURIComponent(String(part));
		} catch {
			return String(part);
		}
	});
}

// Read from the boot on each search, so a feature switched on the À la carte page applies at once.
function a_la_carte_hidden_matcher() {
	const hidden = frappe.boot?.a_la_carte_hidden_from_search || {};
	if (a_la_carte_hidden_matcher.for !== hidden) {
		a_la_carte_hidden_matcher.for = hidden;
		a_la_carte_hidden_matcher.names = new Set(Object.values(hidden).flat());
		a_la_carte_hidden_matcher.workspace_labels = null;
	}
	return a_la_carte_hidden_matcher;
}

function a_la_carte_is_hidden(suggestion) {
	const matcher = a_la_carte_hidden_matcher();
	if (!matcher.names.size) return false;

	matcher.workspace_labels ??= a_la_carte_hidden_workspace_labels(matcher.for);
	return (
		matcher.names.has(suggestion?.match) ||
		a_la_carte_route_parts(suggestion?.route).some((part) => matcher.names.has(part)) ||
		matcher.workspace_labels.has(suggestion?.value)
	);
}

function a_la_carte_filter_search_suggestions() {
	const search_sources = frappe.search?.utils;
	if (!search_sources) return;

	for (const source of A_LA_CARTE_SUGGESTION_SOURCES) {
		const original = search_sources[source];
		if (typeof original !== "function") continue;

		search_sources[source] = function (...args) {
			const suggestions = original.apply(this, args);
			return Array.isArray(suggestions)
				? suggestions.filter((suggestion) => !a_la_carte_is_hidden(suggestion))
				: suggestions;
		};
	}
}

a_la_carte_filter_search_suggestions();
