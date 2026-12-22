"""Areas that contain other areas."""

from __future__ import annotations

import frappe
from frappe.utils.nestedset import NestedSet, rebuild_tree


class AreaTree(NestedSet):
	"""Keep ``lft`` and ``rgt``, which tell Frappe the areas below the one in a User Permission."""

	def on_update(self) -> None:
		moved = self.has_value_changed(self.nsm_parent_field)
		super().on_update()
		if moved:
			# Frappe caches the permitted areas of each user, and renews that for the current user only.
			frappe.cache.delete_value("user_permissions")


def rebuild_area_tree(doctype: str) -> list[str]:
	"""Number all areas again. Return those that no top-level area leads to."""
	table = frappe.qb.DocType(doctype)
	parent = table[frappe.get_meta(doctype).nsm_parent_field]
	frappe.qb.update(table).set(table.lft, 0).set(table.rgt, 0).set(table.old_parent, parent).run()
	rebuild_tree(doctype)
	return frappe.get_all(doctype, filters={"rgt": 0}, pluck="name", order_by="name asc", limit=0)
