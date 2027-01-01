"""Normalize existing Camera port values to the multi-port text format.

The Port field changed from a single Int to a Data field that holds one or more ports
(ascending, de-duplicated, comma separated). Frappe's schema sync converts the column and
the stored integers, so this only rewrites values that are not already canonical.
"""

from __future__ import annotations

import frappe

from camera_archive_management.utils.ports import normalize_ports


def execute() -> None:
	if not frappe.db.table_exists("Camera"):
		return

	rows = frappe.get_all("Camera", fields=["name", "port"], order_by="name asc", limit=0)
	updated = 0
	for row in rows:
		if not row.port:
			continue
		try:
			normalized = normalize_ports(row.port)
		except ValueError:
			# Legacy Int values were validated on save; leave anything unexpected untouched.
			continue
		if normalized != str(row.port):
			frappe.db.set_value("Camera", row.name, "port", normalized)
			updated += 1
	if updated:
		frappe.db.commit()
