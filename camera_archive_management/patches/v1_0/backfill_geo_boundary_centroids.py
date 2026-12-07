"""Fill blank Geo Boundary centroids so seeded and imported boundaries appear on point maps."""

from __future__ import annotations

import frappe

from camera_archive_management.camera_archive_management.doctype.geo_boundary.geo_boundary import (
	format_label_point,
)


def execute() -> None:
	"""Idempotent: only rows with both centroid fields blank are touched; explicit values are kept."""
	blank = frappe.get_all(
		"Geo Boundary",
		filters=[["centroid_lat", "is", "not set"], ["centroid_lon", "is", "not set"]],
		pluck="name",
		order_by="name asc",
		limit=0,
	)
	if not blank:
		return
	geometries = frappe.get_all(
		"Geo Boundary Geometry",
		filters={"parenttype": "Geo Boundary", "parent": ["in", blank], "geometry_role": "Resolution"},
		fields=["parent", "geojson"],
		order_by="parent asc, idx asc",
		limit=0,
	)
	first_geometry: dict[str, str] = {}
	for row in geometries:
		first_geometry.setdefault(row.parent, row.geojson)
	updated = skipped = 0
	for name in blank:
		geojson = first_geometry.get(name)
		try:
			if not geojson:
				raise ValueError("no Resolution geometry")
			lat, lon = format_label_point(geojson)
		except ValueError:
			skipped += 1
			continue
		frappe.db.set_value(
			"Geo Boundary", name, {"centroid_lat": lat, "centroid_lon": lon}, update_modified=False
		)
		updated += 1
	frappe.logger("camera_archive_management.geo").info(
		"Backfilled %s Geo Boundary centroids; %s rows without a usable geometry were left blank.",
		updated,
		skipped,
	)
