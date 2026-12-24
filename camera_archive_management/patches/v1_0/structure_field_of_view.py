"""Read the structured view of each camera from its old free text, where the meaning is clear.

The text itself stays as a note. A view needs a direction, an angle and a range; with only some of
them the numbers are kept but nothing is drawn, because the app must not invent the rest.
"""

from __future__ import annotations

import json

import frappe

from camera_archive_management.geo import fov
from camera_archive_management.utils.camera_fov import camera_point, completeness, compute_view
from camera_archive_management.utils.settings import save_missing_defaults


def execute() -> None:
	"""Idempotent: a camera with any structured value is left alone, apart from its completeness."""
	save_missing_defaults()
	read = drawn = 0
	for name in frappe.get_all("Camera", pluck="name", order_by="name asc", limit=0):
		camera = frappe.get_doc("Camera", name)
		values = {}
		untouched = not (
			camera.fov_enabled or camera.bearing_deg or camera.horizontal_fov_deg or camera.view_range_m
		)
		if untouched and camera.field_of_view:
			values = _structured(camera)
			read += bool(values)
			drawn += bool(values.get("fov_enabled"))
			camera.update(values)
		percent = completeness(camera)[0]
		if values or percent != (camera.data_completeness_pct or 0):
			frappe.db.set_value(
				"Camera", name, {**values, "data_completeness_pct": percent}, update_modified=False
			)
	frappe.logger("camera_archive_management.geo").info(
		"Read a field of view from the notes of %s cameras; %s of them are drawn.", read, drawn
	)


def _structured(camera) -> dict:
	values = fov.parse_legacy_fov(camera.field_of_view)
	if not values:
		return {}
	width = values.get("horizontal_fov_deg")
	if width == 360:
		values["bearing_deg"] = 0.0
	values.update(fov_shape="360" if width == 360 else "Wedge", fov_source="Imported", fov_confidence="Low")
	if not {"bearing_deg", "horizontal_fov_deg", "view_range_m"} <= set(values):
		return values
	camera.update({**values, "fov_enabled": 1})
	try:
		geometry = compute_view(camera)
	except ValueError:
		return values
	return {
		**values,
		"fov_enabled": 1,
		"fov_geometry": json.dumps(geometry, separators=(",", ":")),
		"fov_reach_m": round(fov.reach_m(*camera_point(camera), geometry), 1),
		"fov_area_m2": round(fov.area_m2(geometry), 1),
	}
