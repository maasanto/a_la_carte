"""A sidebar's site layer, as Frappe develop keys it and as Dokos v5 does.

Hiding one item of a sidebar for everyone means writing that sidebar's site layer. Frappe develop
has a name for each step: `SidebarAddress` says which sidebar a `Custom Sidebar` layer arranges,
`arrangement_of` reads the arrangement as one layer leaves it, `write_layer` stores it again, and
`drop_layers_saying_nothing` throws away the layer a change has emptied. Dokos v5 predates them.
There a layer is keyed by module rather than by the sidebar it changes, which arranges the same
thing wherever a module has one sidebar, and a save stores the whole arrangement instead of what
differs from the layer below.

This module is where that difference lives, so `reconcile` reads as one version's code: every name
below is Frappe's when the site has it, and the Dokos v5 equivalent when it does not.
"""

from importlib.util import find_spec

import frappe

# The module that keys a layer by the sidebar it changes, added on Frappe develop. Asking whether
# it exists names the one thing this depends on: a Dokos v5 site has neither it nor the semantics
# that came with it. The imports then run unguarded, so anything wrong inside the branch the site
# picked is raised instead of quietly falling back to the other one.
if find_spec("frappe.desk.doctype.custom_sidebar.address"):
	from frappe.desk.doctype.custom_sidebar.address import SidebarAddress
	from frappe.desk.doctype.custom_sidebar.custom_sidebar import (
		arrangement_of,
		drop_layers_saying_nothing,
		write_layer,
	)

	def drop_layer_saying_nothing(address: SidebarAddress, user: str | None) -> None:
		"""Delete the layer when it arranges nothing: a reduced layer says nothing by holding no
		rows."""
		layer = address.layer(user)
		if layer:
			drop_layers_saying_nothing([layer.name])

else:  # Dokos v5, before a layer was keyed by the sidebar it changes
	from frappe import _
	from frappe.desk.doctype.custom_sidebar.custom_sidebar import (
		_save_customization,
		get_customization,
		layer_arrangement,
		layers_below,
		resolve_arrangement,
	)
	from frappe.desk.doctype.sidebar.sidebar import filter_sidebar_items, get_module_base, item_key

	class SidebarAddress:
		"""The module whose layer arranges `sidebar`.

		v5 stores one layer per module, so two sidebars of one module share whichever layer the
		first of them writes, where Frappe develop arranges each sidebar on its own.
		"""

		def __init__(self, sidebar: str, module: str):
			self.sidebar = sidebar
			self.module = module

		@classmethod
		def of(cls, sidebar: str | None = None, module: str | None = None) -> SidebarAddress:
			"""The sidebar a caller names. A module names its own sidebar, as it did before."""
			if sidebar and not frappe.db.exists("Sidebar", sidebar):
				frappe.throw(_("{0} is not a sidebar.").format(frappe.bold(sidebar)))
			module = module or frappe.db.get_value("Sidebar", sidebar, "module") or sidebar
			if not module:
				frappe.throw(_("Name the sidebar to customize."))
			return cls(sidebar=sidebar or module, module=module)

		def layer(self, user: str | None):
			"""This sidebar's layer at one level: the module's, which is the only one there is."""
			return get_customization(self.module, user)

	def arrangement_of(address: SidebarAddress, user: str | None) -> list[dict]:
		"""`address`'s sidebar as its layer leaves it, keeping hidden items."""
		return layer_arrangement(address.module, user)

	def write_layer(address: SidebarAddress, user: str | None, items: list | str) -> None:
		"""Store one layer of `address`: the arrangement the caller is looking at, as it stands."""
		_save_customization(address.module, items, user)

	def drop_layer_saying_nothing(address: SidebarAddress, user: str | None) -> None:
		"""Delete the layer when it arranges nothing.

		v5 stores the whole arrangement on every save, so a layer left saying nothing still names
		every row of the sidebar. It arranges nothing once its rows say what the layer below says,
		hidden items and sections included, which is what makes it as empty as the layer
		`drop_layers_saying_nothing` deletes.

		A row's label and icon are compared too: v5 echoes the base's own back, which matches, while
		one an admin chose does not, so their layer is kept.
		"""
		layer = address.layer(user)
		if not layer or layer.label or layer.header_icon:
			return

		# The rows the arrangement was built from, resolved the way `layer_arrangement` resolves
		# them: the base, permission aside, then no layer at all.
		rows = filter_sidebar_items(
			get_module_base(address.module).rows,
			frappe.new_doc("Workspace"),
			check_permission=False,
		)
		resting, hidden = resolve_arrangement(rows, layers_below(address.module, user))

		def describe(item, is_hidden) -> tuple:
			"""Everything a v5 row can say: where it sits, whether it shows, and the two values it
			may override. A row the layer added has a key of its own and never matches the base."""
			return (
				item_key(item),
				int(is_hidden or 0),
				int(item.get("child") or 0),
				item.get("label") or "",
				item.get("icon") or "",
			)

		arranged = [describe(item, item.get("hidden")) for item in arrangement_of(address, user)]
		if arranged == [describe(item, hidden.get(item_key(item), 0)) for item in resting]:
			frappe.delete_doc("Custom Sidebar", layer.name, ignore_permissions=True, force=True)
