"""One set of camera filters for the map, the coverage layers and the exports."""

from __future__ import annotations

import math

import frappe
from frappe import _
from pypika.terms import Criterion

from camera_archive_management.utils.camera_fov import verification_cutoff
from camera_archive_management.utils.database import number, stored_name

STATUSES = ("Active", "Inactive", "Maintenance")
IMPORTANCE = ("Low", "Medium", "High", "Critical")
VIEW_STATES = ("has", "missing", "unverified")
_METERS_PER_DEGREE = 110_574.0


def parse_bbox(value) -> tuple[float, float, float, float] | None:
	"""Read "west,south,east,north". A map that shows the world more than once gives larger numbers."""
	if value in (None, ""):
		return None
	try:
		parts = [float(part) for part in (value.split(",") if isinstance(value, str) else value)]
	except (AttributeError, TypeError, ValueError):
		parts = []
	if (
		len(parts) != 4
		or not all(math.isfinite(part) for part in parts)
		or parts[0] > parts[2]
		or parts[1] > parts[3]
	):
		frappe.throw(_("The map section must be west, south, east, north."), frappe.ValidationError)
	west, south, east, north = parts
	return max(-180.0, west), max(-90.0, south), min(180.0, east), min(90.0, north)


def within_bbox(bbox: tuple[float, float, float, float], *, with_view: bool = False) -> Criterion:
	"""Cameras inside the section, or whose view can reach into it."""
	west, south, east, north = bbox
	Camera = frappe.qb.DocType("Camera")
	latitude, longitude = number(Camera.latitude), number(Camera.longitude)
	margin_y = margin_x = 0
	if with_view:
		cosine = max(0.01, math.cos(math.radians(min(89.0, max(abs(south), abs(north)) + 0.2))))
		margin_y = Camera.fov_reach_m / _METERS_PER_DEGREE
		margin_x = Camera.fov_reach_m / (_METERS_PER_DEGREE * cosine)
	return Criterion.all(
		[
			latitude >= south - margin_y,
			latitude <= north + margin_y,
			longitude >= west - margin_x,
			longitude <= east + margin_x,
		]
	)


def camera_filters(
	*,
	camera: str | None = None,
	status: str | None = None,
	area: str | None = None,
	camera_type: str | None = None,
	importance: str | None = None,
	account: str | None = None,
	fov_state: str | None = None,
	include_demo: bool = False,
) -> list:
	"""Return filters for ``frappe.get_list("Camera")``. Without a status or a camera: active ones."""
	for value, label in ((camera, "camera"), (area, "area"), (camera_type, "type"), (account, "account")):
		if value is not None and (not isinstance(value, str) or len(value) > 140):
			frappe.throw(_("Invalid {0} name.").format(label), frappe.ValidationError)
	if status not in (None, "", "all", *STATUSES):
		frappe.throw(_("Invalid camera status filter."), frappe.ValidationError)
	if importance not in (None, "", *IMPORTANCE):
		frappe.throw(_("Invalid priority filter."), frappe.ValidationError)
	if fov_state not in (None, "", *VIEW_STATES):
		frappe.throw(_("Invalid field of view filter."), frappe.ValidationError)

	exact = {}
	if camera:
		exact["name"] = stored_name("Camera", camera)
	if status in STATUSES:
		exact["status"] = status
	elif not camera and status != "all":
		exact["status"] = "Active"
	for fieldname, doctype, value in (
		("area", "Camera Area", area),
		("camera_type", "Camera Type", camera_type),
		("account", "Camera Account", account),
	):
		if value:
			exact[fieldname] = stored_name(doctype, value)
	if importance:
		exact["importance"] = importance
	if not include_demo:
		exact["is_demo_record"] = 0
	filters = [exact]
	if fov_state:
		exact["fov_enabled"] = 0 if fov_state == "missing" else 1
	if fov_state == "unverified":
		Camera = frappe.qb.DocType("Camera")
		cutoff = verification_cutoff()
		condition = Camera.last_verified_on.isnull()
		filters.append(condition | (Camera.last_verified_on < cutoff) if cutoff else condition)
	return filters


def text_list(value) -> list[str]:
	"""Read a list of record names from a request. Anything else gives an empty list."""
	value = frappe.parse_json(value) if value else []
	return value if isinstance(value, list) and all(isinstance(item, str) for item in value) else []


def as_flag(value, name: str) -> bool:
	if value in (True, 1, "1"):
		return True
	if value in (False, 0, "0", None, ""):
		return False
	frappe.throw(_("{0} must be 0 or 1.").format(name), frappe.ValidationError)
