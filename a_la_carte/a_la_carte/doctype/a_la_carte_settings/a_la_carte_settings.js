const MENU_STYLE = `
.alc-intro { color: var(--text-muted); margin: 0 0 16px; max-width: 640px; }
.alc-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: 12px; }
.alc-card {
	display: flex; align-items: flex-start; gap: 12px; min-width: 0; margin: 0; padding: 16px;
	border: 1px solid var(--border-color); border-radius: var(--border-radius-lg);
	background: var(--card-bg); box-shadow: var(--shadow-sm); cursor: pointer;
	transition: border-color 0.15s, opacity 0.15s;
}
.alc-card:hover { border-color: var(--gray-300); }
.alc-card.is-off .alc-card-icon, .alc-card.is-off .alc-card-title { opacity: 0.5; }
.alc-card.is-busy { pointer-events: none; }
.alc-card.is-busy .alc-card-icon, .alc-card.is-busy .alc-switch, .alc-card.is-busy .alc-card-description { opacity: 0.6; }
.alc-card.is-blocked { cursor: default; }
.alc-card-icon {
	flex: none; display: grid; place-items: center; width: 36px; height: 36px;
	border-radius: var(--border-radius-md); background: var(--control-bg); color: var(--text-color);
}
.alc-card-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.alc-card-title { font-weight: 600; color: var(--text-color); }
.alc-card-description { color: var(--text-muted); font-size: var(--text-sm); line-height: 1.45; overflow-wrap: anywhere; }
.alc-card-links { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px; }
.alc-card-status { display: inline-flex; align-items: center; gap: 6px; color: var(--text-light); font-size: var(--text-xs); }
.alc-card-status .es-spinner { width: 12px; height: 12px; }
.alc-card .switch-control { flex: none; margin-top: 2px; }
.alc-card-footprint { color: var(--text-light); font-size: var(--text-xs); }
.alc-card-footprint a { color: var(--text-muted); text-decoration: underline; }
.alc-progress { display: block; width: 100%; height: 6px; margin-top: 4px; border-radius: var(--border-radius-full); background: var(--gray-200); overflow: hidden; }
.alc-progress-bar { display: block; width: 0; height: 100%; background: var(--gray-900); transition: width 0.2s; }
.alc-switch { position: relative; flex: none; width: 32px; height: 18px; margin-top: 2px; }
.alc-switch input { position: absolute; inset: 0; margin: 0; opacity: 0; cursor: pointer; }
.alc-switch-track { position: absolute; inset: 0; border-radius: var(--border-radius-full); background: var(--gray-300); transition: background 0.15s; }
.alc-switch-track::after {
	content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%;
	background: var(--white, #fff); box-shadow: var(--shadow-sm); transition: transform 0.15s;
}
.alc-switch input:checked + .alc-switch-track { background: var(--gray-900); }
.alc-switch input:checked + .alc-switch-track::after { transform: translateX(14px); }
.alc-switch input:focus-visible + .alc-switch-track { outline: 2px solid var(--gray-500); outline-offset: 2px; }
`;

frappe.ui.form.on("A La Carte Settings", {
	refresh(frm) {
		frm.disable_save();
		render_menu(frm);
	},
});

function render_menu(frm) {
	frappe.dom.set_style(MENU_STYLE, "a-la-carte-menu");

	const $menu = $(`<div>
		<p class="alc-intro">${__(
			"Turn off what this company does not use. Nothing is deleted: turn a feature back on and everything reappears."
		)}</p>
		<div class="alc-grid"></div>
	</div>`);
	const $grid = $menu.find(".alc-grid");
	for (const row of frm.doc.features || []) {
		$grid.append(feature_card(frm, row));
	}

	frm.get_field("menu").$wrapper.empty().append($menu);
}

function feature_card(frm, row) {
	const title = frappe.utils.escape_html(__(row.title));
	const blocked_by = turned_off_requirements(frm, row);
	const is_on = row.enabled && !blocked_by.length;
	const status = blocked_by.length
		? __("Hidden while {0} is off", [blocked_by.join(", ")])
		: is_on
		? __("On the menu")
		: __("Hidden");

	const $card = $(`<label class="alc-card ${is_on ? "" : "is-off"} ${blocked_by.length ? "is-blocked" : ""}">
		<span class="alc-card-icon">${frappe.utils.icon(row.icon || "utensils-crossed", "md")}</span>
		<span class="alc-card-body">
			<span class="alc-card-title">${title}</span>
			<span class="alc-card-description">${frappe.utils.escape_html(__(row.description || ""))}</span>
			${dependency_badges(frm, row)}
			${footprint(row, is_on)}
			<span class="alc-card-status">${frappe.utils.escape_html(status)}</span>
		</span>
		<span class="switch-control">
			<span class="input-area">
				<input type="checkbox" role="switch" aria-label="${title}" ${is_on ? "checked" : ""} ${blocked_by.length ? "disabled" : ""}>
			</span>
			<span class="switch-visual" aria-hidden="true"><span class="switch-thumb"></span></span>
		</span>
	</label>`);

	$card.find("input").on("change", (event) => toggle_feature(frm, row, $card, event.target));
	return $card;
}

function footprint(row, is_on) {
	const counts = JSON.parse(row.hides || "{}");
	const labels = {
		fields: (count) => __("{0} fields", [count]),
		// Without the context, hrms's org chart translation ("{0} collaborateurs") wins.
		reports: (count) => __("{0} reports", [count], "Report pages"),
		notifications: (count) => __("{0} notifications", [count]),
		menu_entries: (count) => __("{0} menu entries", [count]),
	};
	const parts = Object.entries(labels)
		.filter(([kind]) => counts[kind])
		.map(([kind, label]) => label(counts[kind]));
	const lines = [];
	if (parts.length) {
		lines.push(frappe.utils.escape_html(__("Hides {0}", [parts.join(", ")])));
	}
	if (row.kept_customized) {
		lines.push(frappe.utils.escape_html(__("{0} fields kept, already customized", [row.kept_customized])));
	}
	if (!is_on) {
		const url = `/app/a-la-carte-change?feature=${encodeURIComponent(row.feature)}`;
		lines.push(`<a href="${url}">${__("See changes")}</a>`);
	}
	return lines.length ? `<span class="alc-card-footprint">${lines.join(" · ")}</span>` : "";
}

function dependency_badges(frm, row) {
	const rows = frm.doc.features || [];
	const needs = rows.filter((other) => requirements_of(row).includes(other.feature));
	const dependents = rows.filter((other) => requirements_of(other).includes(row.feature));

	const badge = (label, title) =>
		`<span class="es-badge" data-size="sm" data-variant="outline" title="${frappe.utils.escape_html(title)}">
			<span class="es-badge__label">${frappe.utils.escape_html(label)}</span>
		</span>`;
	const badges = [
		...needs.map((other) =>
			badge(
				__("Needs {0}", [__(other.title)]),
				__("{0} is hidden while {1} is off", [__(row.title), __(other.title)])
			)
		),
		...dependents.map((other) =>
			badge(
				__("Also hides {0}", [__(other.title)]),
				__("Turning {0} off also hides {1}", [__(row.title), __(other.title)])
			)
		),
	];
	return badges.length ? `<span class="alc-card-links">${badges.join("")}</span>` : "";
}

function requirements_of(row) {
	return (row.requires || "").split(",").filter(Boolean);
}

function turned_off_requirements(frm, row) {
	return (frm.doc.features || [])
		.filter((other) => requirements_of(row).includes(other.feature) && !other.enabled)
		.map((other) => __(other.title));
}

function features_in_use_turned_off_with(frm, row) {
	const in_use = frm.doc.__onload?.in_use || [];
	const rows = frm.doc.features || [];
	const turned_off = [row];
	for (let i = 0; i < turned_off.length; i++) {
		const dependents = rows.filter(
			(other) => other.enabled && !turned_off.includes(other) && requirements_of(other).includes(turned_off[i].feature)
		);
		turned_off.push(...dependents);
	}
	return turned_off.filter((other) => in_use.includes(other.feature)).map((other) => __(other.title));
}

function confirm_hiding(titles) {
	return new Promise((resolve) =>
		frappe.confirm(
			__(
				"This site already has transactions in {0}. They are kept, and reappear once turned back on. Hide anyway?",
				[titles.join(", ")]
			),
			() => resolve(true),
			() => resolve(false)
		)
	);
}

async function toggle_feature(frm, row, $card, input) {
	const enabled = input.checked;
	const in_use = enabled ? [] : features_in_use_turned_off_with(frm, row);
	if (in_use.length && !(await confirm_hiding(in_use))) {
		input.checked = true;
		return;
	}

	$card.addClass("is-busy");
	const busy_label = enabled ? __("Bringing it back…") : __("Hiding…");
	$card.find(".alc-card-status").replaceWith(
		`<span class="alc-progress" role="progressbar" aria-label="${frappe.utils.escape_html(busy_label)}"
			aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><span class="alc-progress-bar"></span></span>`
	);
	const $progress = $card.find(".alc-progress");
	frappe.realtime.on("a_la_carte_progress", ({ percent }) => {
		$progress.attr("aria-valuenow", percent).find(".alc-progress-bar").css("width", `${percent}%`);
	});
	try {
		await frappe.call({
			method: "a_la_carte.a_la_carte.doctype.a_la_carte_settings.a_la_carte_settings.set_feature_enabled",
			args: { feature: row.feature, enabled },
		});
	} catch {
		frappe.realtime.off("a_la_carte_progress");
		await frm.reload_doc();
		return;
	}
	// The dock, the sidebars, the search bar and every form's fields were loaded with the page.
	window.location.reload();
}
