"""Administrative outlines supplied by Siraj; Camera Archive does not own geography."""

from __future__ import annotations

import json

import frappe

from camera_archive_management.geo.fov import plain_geometry


def _siraj_boundary_name(legacy):
	if not legacy:
		return None
	if frappe.db.exists("Admin Boundary", legacy):
		return legacy
	row = frappe.db.get_value(
		"Geo Boundary", legacy, ["dataset", "boundary_code", "siraj_boundary"], as_dict=True
	)
	if not row:
		return None
	if row.siraj_boundary:
		return row.siraj_boundary
	dataset = frappe.db.get_value("Geo Dataset", row.dataset, "siraj_dataset")
	if not dataset:
		return None
	return frappe.db.get_value("Admin Boundary", {"dataset": dataset, "pcode": row.boundary_code}, "name")


def boundary_outline(boundary):
	name = _siraj_boundary_name(boundary)
	if not name:
		return None
	rows = frappe.get_all(
		"Admin Boundary Geom",
		filters={"parent": name, "parenttype": "Admin Boundary", "precision": "full"},
		fields=["geom_geojson", "geom_wkb_hex"],
		order_by="idx asc",
		limit=1,
	)
	if not rows:
		return None
	row = rows[0]
	if row.geom_geojson:
		return _read(row.geom_geojson)
	if row.geom_wkb_hex:
		try:
			from shapely import wkb
			from shapely.geometry import mapping

			return plain_geometry(mapping(wkb.loads(bytes.fromhex(row.geom_wkb_hex))))
		except (ImportError, ValueError, TypeError):
			frappe.logger("camera_archive_management.geo").warning(
				"Siraj boundary %s has unreadable WKB", name
			)
	return None


def area_outline(area):
	"""Resolve a CAM City to a uniquely matched Siraj boundary, if available."""
	city = frappe.db.get_value("CAM City", area, ["city_name", "code", "country"], as_dict=True)
	if not city:
		return None
	from camera_archive_management.geo import siraj

	siraj.require_camera_reader()
	cameras = frappe.get_list(
		"Camera", filters={"city": area, "siraj_boundary": ["is", "set"]}, fields=["siraj_boundary"], limit=0
	)
	linked = {row.siraj_boundary for row in cameras if row.siraj_boundary}
	if len(linked) == 1:
		outline = boundary_outline(next(iter(linked)))
		if outline:
			return outline
	filters = {"name_en": city.city_name}
	if city.country and frappe.get_meta("Admin Boundary").has_field("country"):
		filters["country"] = city.country
	matches = frappe.get_all("Admin Boundary", filters=filters, pluck="name", limit=2)
	if len(matches) == 1:
		return boundary_outline(matches[0])
	return None


def _read(value):
	try:
		return plain_geometry(json.loads(value) if isinstance(value, str) else value)
	except (TypeError, ValueError) as exc:
		frappe.logger("camera_archive_management.geo").warning("Unreadable outline skipped (%s)", exc)
		return None
