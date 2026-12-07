"""Deterministic lookup of the private ``File`` row behind a GeoJSON source URL."""

from __future__ import annotations

import frappe

# Frappe reuses an existing ``file_url`` when identical content is uploaded again with the same
# privacy (``File.save_file`` content-hash check), so several ``File`` rows can share one URL.
# An unordered lookup returns whichever row the database yields first, and Frappe v16 changed the
# implicit order from ``modified desc`` to ``creation desc``. Pin it explicitly.
SOURCE_FILE_ORDER = "creation asc, name asc"


def resolve_private_source_file(file_url: str, dataset_name: str | None = None) -> str | None:
	"""Return the name of the private File for ``file_url``, or None.

	Prefers the row attached to the given Geo Dataset, then the oldest private row with that URL
	(the original upload). Public rows are never returned.
	"""
	if not file_url:
		return None
	filters = {"file_url": file_url, "is_private": 1}
	if dataset_name:
		attached = frappe.db.get_value(
			"File",
			{**filters, "attached_to_doctype": "Geo Dataset", "attached_to_name": dataset_name},
			"name",
			order_by=SOURCE_FILE_ORDER,
		)
		if attached:
			return attached
	return frappe.db.get_value("File", filters, "name", order_by=SOURCE_FILE_ORDER)
