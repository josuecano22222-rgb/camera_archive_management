"""Rename locality records to readable place names while preserving every Link."""

from __future__ import annotations

import frappe

_DOCTYPES = (
	"CAM Governorate",
	"CAM City",
	"CAM Street",
)


def _temporary_name(doctype: str, index: int) -> str:
	prefix = doctype.replace("CAM ", "CAM-").replace(" ", "-").upper()
	candidate = f"CAM-LOCATION-ID-TMP-{prefix}-{frappe.generate_hash(length=8)}-{index}"
	while frappe.db.exists(doctype, candidate):
		candidate = f"CAM-LOCATION-ID-TMP-{prefix}-{frappe.generate_hash(length=8)}-{index}"
	return candidate


def _rename_catalog(doctype: str) -> int:
	"""Stage IDs first so swaps and collisions cannot overwrite linked documents."""
	rows = frappe.get_all(doctype, fields=["name"], order_by="name asc", limit=0)
	if not rows:
		return 0

	temporary_names = []
	for index, row in enumerate(rows, start=1):
		temporary_name = _temporary_name(doctype, index)
		frappe.rename_doc(
			doctype,
			row.name,
			temporary_name,
			show_alert=False,
			rebuild_search=False,
		)
		temporary_names.append(temporary_name)

	for temporary_name in temporary_names:
		doc = frappe.get_doc(doctype, temporary_name)
		doc.name = None
		doc.run_method("autoname")
		frappe.rename_doc(
			doctype,
			temporary_name,
			doc.name,
			show_alert=False,
			rebuild_search=False,
		)

	frappe.clear_cache(doctype=doctype)
	return len(rows)


def execute() -> None:
	"""Rename governorates, then cities, then streets so parent Links stay coherent."""
	counts = {doctype: _rename_catalog(doctype) for doctype in _DOCTYPES}
	frappe.logger("camera_archive_management.location_ids").info(
		"Renamed locality catalog IDs to human-readable names: %s", counts
	)
