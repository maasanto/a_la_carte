// Keeps what a turned-off feature hides out of the search bar (Ctrl+K). Frappe has no switch for
// "not offered in search" that leaves a doctype usable, so this filters the suggestions each
// `frappe.search.utils` source returns. A source this Frappe does not have is skipped; the tests
// check that none the site has goes unwrapped.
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

function a_la_carte_filter_search_suggestions() {
	const hidden = frappe.boot?.a_la_carte_hidden_from_search || {};
	const names = new Set(Object.values(hidden).flat());
	const search_sources = frappe.search?.utils;
	if (!names.size || !search_sources) return;

	let workspace_labels;
	const is_hidden = (suggestion) => {
		workspace_labels ??= a_la_carte_hidden_workspace_labels(hidden);
		return (
			names.has(suggestion?.match) ||
			a_la_carte_route_parts(suggestion?.route).some((part) => names.has(part)) ||
			workspace_labels.has(suggestion?.value)
		);
	};

	for (const source of A_LA_CARTE_SUGGESTION_SOURCES) {
		const original = search_sources[source];
		if (typeof original !== "function") continue;

		search_sources[source] = function (...args) {
			const suggestions = original.apply(this, args);
			return Array.isArray(suggestions)
				? suggestions.filter((suggestion) => !is_hidden(suggestion))
				: suggestions;
		};
	}
}

a_la_carte_filter_search_suggestions();
