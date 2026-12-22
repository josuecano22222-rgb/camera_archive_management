"""Install concurrency-safe unique constraints after DocType tables exist."""

from __future__ import annotations

import frappe
from frappe import _

from camera_archive_management.setup.database import add_unique_code, same_codes


def execute() -> None:
	for doctype, code, constraint in (
		("Geo Admin Area", "code", "uniq_cam_geo_admin_code"),
		("Geo Boundary", "boundary_code", "uniq_cam_geo_boundary_code"),
		("Geo Gazetteer Place", "place_code", "uniq_cam_geo_place_code"),
	):
		if not frappe.db.table_exists(doctype):
			continue
		duplicates = same_codes(doctype, "dataset", code)
		if duplicates:
			frappe.throw(
				_(
					"Cannot install {0} dataset/code uniqueness constraint; resolve duplicates first: {1!r}"
				).format(doctype, duplicates),
				frappe.ValidationError,
			)
		add_unique_code(doctype, "dataset", code, constraint_name=constraint)
