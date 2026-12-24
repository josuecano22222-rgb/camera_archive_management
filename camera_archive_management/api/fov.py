"""Local coverage endpoints: what cameras see, who sees a point, and how well an area is covered."""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import cint, flt

from camera_archive_management.geo import fov
from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.geo.geometry import compass_8, point_in_geometry
from camera_archive_management.utils.areas import area_outline
from camera_archive_management.utils.camera_filters import (
	as_flag,
	camera_filters,
	parse_bbox,
	text_list,
	within_bbox,
)
from camera_archive_management.utils.camera_fov import (
	EDITABLE_FIELDS,
	completeness,
	is_verified,
	same_serial,
	verification_cutoff,
)
from camera_archive_management.utils.coverage import (
	analyze,
	check_targets,
	load_views,
	readable_outline,
	scenario_view,
	targets_of,
)
from camera_archive_management.utils.database import find_same, stored_name
from camera_archive_management.utils.limits import limit_per_user

MAX_MAP_VIEWS = 500
MIN_VISIBLE_PIXELS = 3
MAX_SCENARIO = 20
NEAR_MISS_DEG = 0.002
_METERS_PER_PIXEL_AT_ZOOM_0 = 156_543.03


def _authorize() -> None:
	if frappe.session.user == "Guest" or not frappe.has_permission("Camera", "read"):
		frappe.throw(_("Sign in with Camera read permission to use the map."), frappe.PermissionError)


def _point(latitude, longitude) -> tuple[float, float]:
	try:
		lat, lon = validate_pair(latitude, longitude)
	except ValueError as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)
	if lat is None or lon is None:
		frappe.throw(_("Choose a point on the map."), frappe.ValidationError)
	return float(lat), float(lon)


@frappe.whitelist(methods=["GET"])
@limit_per_user(240)
def map_views(
	bbox: str,
	zoom: int | str = 15,
	camera: str | None = None,
	camera_status: str | None = None,
	area: str | None = None,
	camera_type: str | None = None,
	importance: str | None = None,
	account: str | None = None,
	fov_state: str | None = None,
	include_demo: int | str | bool | None = 0,
) -> dict:
	"""Return the view shapes for one section of the map, reduced to what this zoom level can show."""
	_authorize()
	section = parse_bbox(bbox)
	if not section:
		frappe.throw(_("The map section must be west, south, east, north."), frappe.ValidationError)
	zoom = max(0, min(22, cint(zoom)))
	rows, truncated = load_views(
		section,
		camera_filters(
			camera=camera,
			status=camera_status,
			area=area,
			camera_type=camera_type,
			importance=importance,
			account=account,
			fov_state=fov_state,
			include_demo=as_flag(include_demo, "include_demo"),
		),
		limit=MAX_MAP_VIEWS,
	)
	cutoff = verification_cutoff()
	tolerance = 0.5 * 360 / (256 * 2**zoom)
	features, too_small = [], 0
	for row in rows:
		if row.fov_reach_m * 2 / (_METERS_PER_PIXEL_AT_ZOOM_0 / 2**zoom) < MIN_VISIBLE_PIXELS:
			too_small += 1
			continue
		features.append(
			{
				"name": row.name,
				"label": row.camera_name or row.name,
				"status": row.status,
				"latitude": row.latitude,
				"longitude": row.longitude,
				"shape": row.fov_shape,
				"bearing_deg": row.bearing_deg,
				"horizontal_fov_deg": row.horizontal_fov_deg,
				"view_range_m": row.view_range_m,
				"area_m2": row.fov_area_m2,
				"confidence": row.fov_confidence or "",
				"verified": is_verified(row.last_verified_on, cutoff),
				"geometry": fov.simplify(row.geometry, tolerance),
			}
		)
	return {"views": features, "truncated": truncated, "too_small": too_small, "limit": MAX_MAP_VIEWS}


def _why_not(row, bearing: float, distance: float) -> str:
	if distance > (row.view_range_m or row.fov_reach_m):
		return "too_far"
	if row.near_range_m and distance < row.near_range_m:
		return "too_close"
	if row.fov_shape == "Wedge" and fov.angle_between(bearing, row.bearing_deg) > row.horizontal_fov_deg / 2:
		return "other_direction"
	return "outside_drawn_view" if row.fov_shape == "Polygon" else "blind_sector"


@frappe.whitelist(methods=["GET"])
@limit_per_user(60)
def cameras_seeing_point(
	latitude: str | float,
	longitude: str | float,
	camera_status: str | None = "all",
	include_demo: int | str | bool | None = 0,
) -> dict:
	"""Rank the cameras whose view contains a point, and explain each score.

	Nearby cameras that miss the point are named as well, with the reason.
	"""
	_authorize()
	lat, lon = _point(latitude, longitude)
	rows, truncated = load_views(
		# Wider than the point, so that a camera that just misses it can say why.
		(lon - NEAR_MISS_DEG, lat - NEAR_MISS_DEG, lon + NEAR_MISS_DEG, lat + NEAR_MISS_DEG),
		camera_filters(status=camera_status, include_demo=as_flag(include_demo, "include_demo")),
	)
	cutoff = verification_cutoff()
	seeing, missing = [], []
	for row in rows:
		camera_lat, camera_lon = _point(row.latitude, row.longitude)
		distance, bearing = fov.distance_and_bearing(camera_lat, camera_lon, lat, lon)
		item = {
			"name": row.name,
			"label": row.camera_name or row.name,
			"status": row.status,
			"area": row.area or "",
			"latitude": row.latitude,
			"longitude": row.longitude,
			"distance_m": round(distance, 1),
			"bearing_deg": round(bearing, 1),
			"compass": compass_8(bearing),
		}
		if point_in_geometry(lon, lat, row.geometry):
			score, reasons = fov.rank_view(
				lat,
				lon,
				{
					"shape": row.fov_shape,
					"bearing": row.bearing_deg,
					"width": row.horizontal_fov_deg,
					"reach": row.fov_reach_m,
					"status": row.status,
					"confidence": row.fov_confidence,
					"verified": str(row.last_verified_on)
					if is_verified(row.last_verified_on, cutoff)
					else None,
				},
				distance=distance,
				bearing=bearing,
			)
			seeing.append({**item, "score": score, "reasons": reasons})
		elif distance <= row.fov_reach_m * 1.5:
			missing.append({**item, "reason": _why_not(row, bearing, distance)})
	seeing.sort(key=lambda row: (-row["score"], row["distance_m"], row["name"]))
	missing.sort(key=lambda row: (row["distance_m"], row["name"]))
	return {"cameras": seeing, "missing": missing[:5], "truncated": truncated}


@frappe.whitelist(methods=["GET"])
def parse_position(text: str) -> dict:
	"""Read pasted coordinates or a map link. A link is only read as text and never opened."""
	_authorize()
	try:
		return fov.parse_coordinates(text)
	except ValueError as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError, title=_("Coordinates"))


@frappe.whitelist(methods=["GET"])
def estimate_view(
	sensor: str | None = None,
	focal_length_mm: float | str | None = None,
	preset: str | None = None,
	resolution_px: int | str | None = None,
	mount_height_m: float | str | None = None,
	tilt_deg: float | str | None = None,
) -> dict:
	"""Estimate a view from lens data, with the formulas that were used."""
	_authorize()
	try:
		result = fov.optics(
			sensor=sensor or None,
			focal_length_mm=flt(focal_length_mm) or None,
			preset=preset or None,
			resolution_px=cint(resolution_px) or None,
			mount_height_m=flt(mount_height_m) or None,
			tilt_deg=flt(tilt_deg) if tilt_deg not in (None, "") else None,
		)
		result["notes"] = [_(note) for note in result["notes"]]
		return result
	except ValueError as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError, title=_("View Calculator"))


@frappe.whitelist(methods=["POST"])
def save_view(camera: str, values: str | dict, modified: str) -> dict:
	"""Save the position and view that a person set on the map. ``modified`` guards against lost edits."""
	values = frappe.parse_json(values)
	if not isinstance(values, dict):
		frappe.throw(_("The view must be an object."), frappe.ValidationError)
	unknown = set(values) - {*EDITABLE_FIELDS, "fov_geometry", "blind_sectors", "mark_verified"}
	if unknown:
		frappe.throw(_("Unknown fields: {0}").format(", ".join(sorted(unknown))), frappe.ValidationError)
	sectors = values.get("blind_sectors") or []
	if not isinstance(sectors, list) or not all(isinstance(row, dict) for row in sectors):
		frappe.throw(_("The blind sectors must be a list."), frappe.ValidationError)
	doc = frappe.get_doc("Camera", stored_name("Camera", camera))
	doc.check_permission("write")
	if str(doc.modified) != str(modified):
		frappe.throw(
			_("Someone changed this camera after you opened it. Reload it and try again."),
			frappe.TimestampMismatchError,
		)
	if "latitude" in values or "longitude" in values:
		# Latitude and longitude are what the person set; the hidden map point follows them.
		doc.location = None
	for fieldname, value in values.items():
		if fieldname == "blind_sectors":
			doc.set(
				"blind_sectors",
				[
					{key: row.get(key) for key in ("start_bearing", "end_bearing", "reason")}
					for row in sectors
				],
			)
		elif fieldname == "fov_geometry":
			doc.fov_geometry = value if isinstance(value, str) or value is None else json.dumps(value)
		elif fieldname != "mark_verified":
			doc.set(fieldname, value)
	if values.get("mark_verified"):
		doc.last_verified_on = frappe.utils.today()
		doc.verified_by = frappe.session.user
	doc.save()
	return camera_view(doc.name)


@frappe.whitelist(methods=["GET"])
def camera_view(camera: str) -> dict:
	"""Return what the map editor needs of one camera."""
	doc = frappe.get_doc("Camera", stored_name("Camera", camera))
	doc.check_permission("read")
	percent, missing = completeness(doc)
	return {
		"name": doc.name,
		"label": doc.camera_name,
		"modified": str(doc.modified),
		# Unlike doc.has_permission, this shows no message when the answer is no.
		"can_write": bool(frappe.has_permission("Camera", "write", doc)),
		"values": {
			**{field: doc.get(field) for field in EDITABLE_FIELDS},
			"fov_geometry": doc.fov_geometry,
			"blind_sectors": [
				{
					"start_bearing": row.start_bearing,
					"end_bearing": row.end_bearing,
					"reason": row.reason or "",
				}
				for row in doc.blind_sectors
			],
		},
		"presets": [
			{
				"preset_name": row.preset_name,
				"bearing_deg": row.bearing_deg,
				"horizontal_fov_deg": row.horizontal_fov_deg,
				"view_range_m": row.view_range_m,
				"is_default": row.is_default,
			}
			for row in doc.fov_presets
		],
		"last_verified_on": str(doc.last_verified_on or ""),
		"verified_by": doc.verified_by or "",
		"completeness": percent,
		"missing": missing,
	}


@frappe.whitelist(methods=["GET"])
def area_shape(area: str) -> dict:
	"""Return the outline and the defaults of an area."""
	doc = frappe.get_doc("Camera Area", stored_name("Camera Area", area))
	doc.check_permission("read")
	return {
		"name": doc.name,
		"outline": area_outline(doc.name),
		"targets": targets_of(doc.name),
		"defaults": {
			"country": doc.default_country,
			"province": doc.default_governorate,
			"city": doc.default_city,
			"camera_type": doc.default_camera_type,
			"view_range_m": doc.default_view_range_m,
		},
	}


@frappe.whitelist(methods=["GET", "POST"])
@limit_per_user(30)
def area_coverage(
	area: str | None = None,
	boundary: str | None = None,
	scenario: str | list | None = None,
	include_demo: int | str | bool | None = 0,
) -> dict:
	"""Measure the coverage of an area, with and without scenario cameras. Saves nothing."""
	_authorize()
	include_demo = as_flag(include_demo, "include_demo")
	area, boundary = stored_name("Camera Area", area), stored_name("Geo Boundary", boundary)
	outline = readable_outline(area, boundary)
	cameras = frappe.parse_json(scenario) if scenario else []
	if not isinstance(cameras, list) or len(cameras) > MAX_SCENARIO:
		frappe.throw(_("Use at most {0} scenario cameras.").format(MAX_SCENARIO), frappe.ValidationError)
	extra = [(_("Scenario {0}").format(i), scenario_view(row)) for i, row in enumerate(cameras, start=1)]
	result = analyze(outline, include_demo=include_demo, extra=extra)
	if extra:
		now = analyze(outline, include_demo=include_demo)
		result["without_scenario"] = {key: now[key] for key in ("covered_pct", "overlap_pct", "uncovered_m2")}
	return {
		**result,
		"name": area or boundary,
		"outline": outline,
		"targets": check_targets(targets_of(area), include_demo=include_demo, extra=extra) if area else [],
	}


@frappe.whitelist(methods=["GET"])
def possible_duplicates(
	camera_name: str | None = None,
	serial_number: str | None = None,
	latitude: str | None = None,
	longitude: str | None = None,
	area: str | None = None,
) -> list[dict]:
	"""Return hints for a camera that is not saved yet."""
	if not frappe.has_permission("Camera", "create"):
		frappe.throw(_("You do not have permission to create Cameras."), frappe.PermissionError)
	hints = []
	if camera_name and find_same("Camera", {"camera_name": camera_name.strip()}):
		hints.append({"blocks": True, "message": _("A camera with this name exists already.")})
	other = same_serial(serial_number)
	if other:
		message = (
			_("Camera {0} has the same serial number.").format(other)
			if frappe.has_permission("Camera", "read", other)
			else _("Another camera has the same serial number.")
		)
		hints.append({"blocks": False, "message": message})
	if latitude and longitude:
		lat, lon = _point(latitude, longitude)
		margin = 0.00005
		for row in frappe.get_list(
			"Camera",
			filters=[within_bbox((lon - margin, lat - margin, lon + margin, lat + margin))],
			fields=["name", "camera_name"],
			order_by="name asc",
			limit=3,
		):
			hints.append(
				{
					"blocks": False,
					"message": _("Camera {0} is at almost the same position.").format(
						row.camera_name or row.name
					),
				}
			)
		if area and frappe.has_permission("Camera Area", "read", area):
			outline = area_outline(area)
			if outline and not point_in_geometry(lon, lat, outline):
				hints.append(
					{
						"blocks": False,
						"message": _("The camera is outside the outline of the area {0}.").format(area),
					}
				)
	return hints


COMPARE_FIELDS = (
	"camera_name",
	"status",
	"area",
	"camera_type",
	"importance",
	"serial_number",
	"installation_date",
	"mount_type",
	"mount_height_m",
	"fov_shape",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"fov_area_m2",
	"fov_source",
	"fov_confidence",
	"last_verified_on",
	"data_completeness_pct",
)


@frappe.whitelist(methods=["GET"])
@limit_per_user(30)
def compare_cameras(cameras: str | list) -> dict:
	"""Put two to four cameras side by side, with the ground that each pair sees together."""
	names = text_list(cameras)
	if not 2 <= len(set(names)) <= 4:
		frappe.throw(_("Choose two to four cameras."), frappe.ValidationError)
	docs = []
	for name in dict.fromkeys(names):
		doc = frappe.get_doc("Camera", stored_name("Camera", name))
		doc.check_permission("read")
		docs.append(doc)
	meta = frappe.get_meta("Camera")
	rows = [
		{
			"label": _(meta.get_label(field)),
			"values": [frappe.format(doc.get(field), meta.get_field(field), doc=doc) or "" for doc in docs],
		}
		for field in COMPARE_FIELDS
	]
	pairs = []
	shapes = {
		doc.name: json.loads(doc.fov_geometry) for doc in docs if cint(doc.fov_enabled) and doc.fov_geometry
	}
	order = [doc.name for doc in docs if doc.name in shapes]
	for index, first in enumerate(order):
		for second in order[index + 1 :]:
			grid = fov.coverage_grid(shapes[first], [(second, shapes[second])])
			pairs.append(
				{
					"cameras": [first, second],
					"shared_m2": grid["covered_m2"],
					"share_of_first_pct": grid["covered_pct"],
				}
			)
	return {
		"cameras": [{"name": doc.name, "label": doc.camera_name} for doc in docs],
		"rows": rows,
		"pairs": pairs,
	}
