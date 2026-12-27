"""Field of view and data quality of a Camera record."""

from __future__ import annotations

import json
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from camera_archive_management.geo import fov
from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.geo.geometry import point_in_geometry
from camera_archive_management.utils.database import find_same
from camera_archive_management.utils.settings import int_setting

# What moves or reshapes the view. A verification is only about these values.
VIEW_FIELDS = (
	"latitude",
	"longitude",
	"fov_enabled",
	"fov_shape",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"near_range_m",
)
EDITABLE_FIELDS = (
	*VIEW_FIELDS,
	"fov_source",
	"fov_confidence",
	"tilt_deg",
	"mount_height_m",
	"location_source",
	"location_accuracy_m",
)


def camera_point(doc) -> tuple[float, float] | None:
	try:
		latitude, longitude = validate_pair(doc.get("latitude"), doc.get("longitude"))
	except ValueError:
		return None
	return None if latitude is None or longitude is None else (float(latitude), float(longitude))


def compute_view(doc) -> dict | None:
	"""Return the GeoJSON of what the camera sees, or raise ValueError with the reason why not."""
	point = camera_point(doc)
	if not point:
		raise ValueError(_("Set the camera's coordinates before you show its field of view."))
	if doc.get("fov_shape") == "Polygon":
		if not doc.get("fov_geometry"):
			raise ValueError(_("Draw the polygon of the field of view on the coverage map."))
		return fov.drawn_polygon(doc.get("fov_geometry"))
	return fov.build_geometry(
		*point,
		bearing=flt(doc.get("bearing_deg")),
		width=360.0 if doc.get("fov_shape") == "360" else flt(doc.get("horizontal_fov_deg")),
		view_range=flt(doc.get("view_range_m")),
		near_range=flt(doc.get("near_range_m")),
		blind=[(flt(row.start_bearing) % 360, flt(row.end_bearing) % 360) for row in doc.blind_sectors],
	)


def validate_view(doc) -> None:
	"""Check the view fields and rebuild the geometry that every analysis uses. Runs on each save."""
	_validate_numbers(doc)
	if not cint(doc.fov_enabled):
		# A drawn polygon is work of a person, so it stays for when the view is shown again.
		if doc.fov_shape != "Polygon":
			doc.fov_geometry = None
		doc.fov_reach_m = doc.fov_area_m2 = 0
		return
	doc.fov_shape = doc.fov_shape or "Wedge"
	if doc.fov_shape == "360":
		doc.horizontal_fov_deg = 360
	try:
		geometry = compute_view(doc)
	except ValueError as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError, title=_("Field of View"))
	doc.fov_geometry = json.dumps(geometry, separators=(",", ":"))
	doc.fov_reach_m = round(fov.reach_m(*camera_point(doc), geometry), 1)
	doc.fov_area_m2 = round(fov.area_m2(geometry), 1)
	doc.fov_source = doc.fov_source or "Manual"


def _as_number(value) -> float:
	"""Empty is 0. A text that is no number gives NaN, which fits no limit; ``flt`` would make it 0."""
	if value in (None, ""):
		return 0.0
	try:
		return float(value)
	except (TypeError, ValueError):
		return float("nan")


def _validate_numbers(doc) -> None:
	if flt(doc.bearing_deg) == 360:
		doc.bearing_deg = 0
	limits = [
		(doc, "bearing_deg", 0, 359.999),
		(doc, "horizontal_fov_deg", 0, 360),
		(doc, "view_range_m", 0, fov.MAX_RANGE_M),
		(doc, "near_range_m", 0, fov.MAX_RANGE_M),
		(doc, "tilt_deg", -90, 90),
		(doc, "mount_height_m", 0, 500),
		(doc, "location_accuracy_m", 0, 100_000),
		(doc, "focal_length_mm", 0, 1000),
	]
	limits += [(row, name, 0, 360) for row in doc.blind_sectors for name in ("start_bearing", "end_bearing")]
	for row in doc.fov_presets:
		limits += [
			(row, "bearing_deg", 0, 360),
			(row, "horizontal_fov_deg", 0, 360),
			(row, "view_range_m", 0, fov.MAX_RANGE_M),
		]
	for source, fieldname, low, high in limits:
		if not low <= _as_number(source.get(fieldname)) <= high:
			label = _(source.meta.get_label(fieldname))
			message = _("{0} must be from {1} to {2}.").format(label, low, f"{high:g}")
			if source is not doc:
				message = _("Row {0}: {1}").format(source.idx, message)
			frappe.throw(message, frappe.ValidationError)
	if sum(cint(row.is_default) for row in doc.fov_presets) > 1:
		frappe.throw(_("Only one view preset can be the default."), frappe.ValidationError)
	if doc.last_verified_on and getdate(doc.last_verified_on) > getdate(today()):
		frappe.throw(_("A verification date cannot be in the future."), frappe.ValidationError)
	validate_targets(doc)


def validate_targets(doc) -> None:
	for row in doc.get("coverage_targets") or []:
		try:
			latitude, longitude = validate_pair(row.latitude, row.longitude)
		except ValueError as exc:
			frappe.throw(_("Coverage target {0}: {1}").format(row.idx, _(str(exc))), frappe.ValidationError)
		if latitude is not None:
			row.latitude, row.longitude = str(latitude), str(longitude)


# --- completeness ---------------------------------------------------------------------------------


def _checks(doc) -> list[tuple[str, int, bool]]:
	return [
		("Coordinates", 20, bool(camera_point(doc))),
		("Field of View", 20, bool(cint(doc.fov_enabled))),
		("City", 10, bool(doc.get("city"))),
		("Verified field of view", 10, bool(cint(doc.fov_enabled) and doc.last_verified_on)),
		("Camera photo", 10, bool(doc.primary_image)),
		("Type", 5, bool(doc.camera_type)),
		("Serial Number", 5, bool(doc.serial_number)),
		("Street Address", 5, bool(doc.address or doc.street)),
		("Installation Date", 5, bool(doc.installation_date)),
		("Location accuracy", 5, bool(doc.location_source and flt(doc.location_accuracy_m))),
		("Mounting details", 5, bool(doc.mount_type and doc.indoor_outdoor and flt(doc.mount_height_m))),
	]


def completeness(doc) -> tuple[int, list[dict]]:
	"""Return the share of useful facts that are filled in, and what is missing with its weight."""
	checks = _checks(doc)
	return (
		sum(weight for _label, weight, done in checks if done),
		[{"label": _(label), "weight": weight} for label, weight, done in checks if not done],
	)


def verification_cutoff() -> date | None:
	"""A view verified before this day counts as unverified. None: a verification never expires."""
	days = int_setting("verification_max_age_days")
	return getdate(add_days(today(), -days)) if days > 0 else None


def is_verified(value, cutoff: date | None) -> bool:
	return bool(value) and (cutoff is None or getdate(value) >= cutoff)


# --- hints that never block a save ----------------------------------------------------------------


def same_serial(serial_number: str | None, other_than: str | None = None) -> str | None:
	"""Return a camera with this serial number that the user may know about."""
	if not serial_number or not str(serial_number).strip():
		return None
	name = find_same("Camera", {"serial_number": str(serial_number).strip()}, other_than=other_than)
	return name


def view_warnings(doc) -> list[str]:
	"""Return hints about the values that this save changes. A person decides what to do with them."""
	from camera_archive_management.utils.areas import area_outline

	before = doc.get_doc_before_save()

	def changed(*names: str) -> bool:
		return not before or any(str(before.get(name) or "") != str(doc.get(name) or "") for name in names)

	hints = []
	if doc.serial_number and changed("serial_number"):
		other = same_serial(doc.serial_number, other_than=doc.name)
		if other:
			readable = frappe.has_permission("Camera", "read", other)
			hints.append(
				_("Camera {0} has the same serial number.").format(other)
				if readable
				else _("Another camera has the same serial number.")
			)
	point = camera_point(doc)
	if doc.get("city") and point and changed("city", "latitude", "longitude"):
		outline = area_outline(doc.city)
		if outline and not point_in_geometry(point[1], point[0], outline):
			hints.append(_("The camera is outside the outline of the city {0}.").format(doc.city))
	view_changed = before and any(
		flt(before.get(name)) != flt(doc.get(name))
		if name not in ("fov_shape",)
		else (before.get(name) or "") != (doc.get(name) or "")
		for name in VIEW_FIELDS
	)
	if (
		view_changed
		and doc.last_verified_on
		and str(before.last_verified_on or "") == str(doc.last_verified_on)
	):
		hints.append(
			_("The position or view changed after it was verified on {0}. Verify it again.").format(
				frappe.format(doc.last_verified_on, {"fieldtype": "Date"})
			)
		)
	if before and cint(doc.fov_enabled) and doc.fov_shape == "Polygon" and changed("latitude", "longitude"):
		if before.get("fov_geometry") == doc.get("fov_geometry"):
			hints.append(_("The drawn view did not move with the camera. Check it on the coverage map."))
	return hints


def show_view_warnings(doc) -> None:
	if frappe.flags.in_import or frappe.flags.in_patch or doc.flags.get("no_hints"):
		return
	hints = view_warnings(doc)
	if hints:
		items = "".join(f"<li>{frappe.utils.escape_html(hint)}</li>" for hint in hints)
		message = f"<ul>{items}</ul>"
		frappe.msgprint(message, title=_("Please check"), indicator="orange")
