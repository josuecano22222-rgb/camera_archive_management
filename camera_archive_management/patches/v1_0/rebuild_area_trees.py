"""Number the area trees, so that a User Permission on an area includes the areas below it."""

from __future__ import annotations

import frappe

from camera_archive_management.utils.area_tree import rebuild_area_tree


def execute() -> None:
	for doctype in ("Camera Area", "Geo Admin Area"):
		unreachable = rebuild_area_tree(doctype)
		if unreachable:
			# Their parent is missing or lies below them. Only an administrator knows where they belong.
			frappe.log_error(title=f"{doctype}: areas without a valid parent", message="\n".join(unreachable))
