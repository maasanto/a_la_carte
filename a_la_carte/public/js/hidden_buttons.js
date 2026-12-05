// Keeps the buttons that create what a turned-off feature hides, such as Create > Delivery Note on a
// Sales Order with Stock off, out of the forms. ERPNext adds them in its own refresh, sometimes after
// a server call, so instead of removing them afterwards this declines to add them. Loaded as the
// doctype_js of every form a feature names; it wraps `add_custom_button` once for all of them.
if (!frappe.ui.form.Form.prototype.a_la_carte_hides_buttons) {
	const add_custom_button = frappe.ui.form.Form.prototype.add_custom_button;

	Object.assign(frappe.ui.form.Form.prototype, {
		a_la_carte_hides_buttons: true,
		add_custom_button(label, ...args) {
			const hidden = frappe.boot.a_la_carte_hidden_buttons?.[this.doctype] || [];
			// An empty selection, not undefined: callers chain on the button they get back.
			if (hidden.some((hidden_label) => __(hidden_label) === label)) return $();
			return add_custom_button.call(this, label, ...args);
		},
	});
}
