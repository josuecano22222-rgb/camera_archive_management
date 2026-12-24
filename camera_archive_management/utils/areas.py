"""Outline of a Camera Area: what a person drew, or else the linked boundary."""

from __future__ import annotations

import json

import frappe

from camera_archive_management.geo.fov import plain_geometry


def boundary_outline(boundary: str) -> dict | None:
	geojson = frappe.get_all(
		"Geo Boundary Geometry",
		filters={"parent": boundary, "parenttype": "Geo Boundary", "geometry_role": "Resolution"},
		pluck="geojson",
		order_by="idx asc",
		limit=1,
	)
	return _read(geojson[0]) if geojson else None


def area_outline(area: str) -> dict | None:
	"""Return the GeoJSON outline of an area. The caller checks that the user may read the area."""
	row = frappe.db.get_value("Camera Area", area, ["area_geometry", "geo_boundary"], as_dict=True)
	if not row:
		return None
	if row.area_geometry:
		return _read(row.area_geometry)
	return boundary_outline(row.geo_boundary) if row.geo_boundary else None


def _read(value: str) -> dict | None:
	try:
		return plain_geometry(json.loads(value))
	except (TypeError, ValueError) as exc:
		frappe.logger("camera_archive_management.geo").warning("Unreadable outline skipped (%s)", exc)
		return None
