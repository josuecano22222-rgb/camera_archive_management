"""How much of an area the cameras see. The answer depends on the cameras that the user may read."""

from __future__ import annotations

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import flt

from camera_archive_management.geo import fov
from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.geo.geometry import point_in_geometry
from camera_archive_management.utils.areas import area_outline
from camera_archive_management.utils.camera_filters import camera_filters, within_bbox

MAX_VIEWS = 2000
MAX_GAP_BOXES = 1500
CACHE_SECONDS = 3600
VIEW_FIELDS = [
	"name",
	"camera_name",
	"status",
	"city",
	"latitude",
	"longitude",
	"fov_shape",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"near_range_m",
	"fov_reach_m",
	"fov_area_m2",
	"fov_source",
	"fov_confidence",
	"last_verified_on",
	"fov_geometry",
]


def load_views(
	bbox: tuple[float, float, float, float], filters: list | None = None, *, limit: int = MAX_VIEWS
) -> tuple[list, bool]:
	"""Return the cameras whose view can reach into the box, with ``geometry``, and whether some are left out."""
	filters = filters if filters is not None else camera_filters(status="Active", include_demo=True)
	rows = frappe.get_list(
		"Camera",
		filters=[*filters, {"fov_enabled": 1}, within_bbox(bbox, with_view=True)],
		fields=VIEW_FIELDS,
		order_by="camera_name asc, name asc",
		limit=limit + 1,
	)
	views = []
	for row in rows[:limit]:
		try:
			row.geometry = json.loads(row.pop("fov_geometry") or "null")
			fov.bounds(row.geometry)
		except (KeyError, IndexError, TypeError, ValueError):
			# Changed without the form. One damaged record must not stop the map.
			frappe.logger("camera_archive_management.geo").warning("Camera %s has no usable view", row.name)
			continue
		views.append(row)
	return views, len(rows) > limit


def _overlaps(first: tuple, second: tuple) -> bool:
	return first[0] <= second[2] and second[0] <= first[2] and first[1] <= second[3] and second[1] <= first[3]


def analyze(
	outline: dict, *, include_demo: bool = False, extra: list[tuple[str, dict]] | None = None
) -> dict:
	"""Measure the coverage of an outline by active cameras, and by views that are not saved."""
	box = fov.bounds(outline)
	rows, truncated = load_views(box, camera_filters(status="Active", include_demo=include_demo))
	views = [(row.name, row.geometry) for row in rows if _overlaps(fov.bounds(row.geometry), box)]
	labels = {row.name: row.camera_name or row.name for row in rows}
	views += extra or []
	digest = hashlib.sha256(json.dumps([outline, views], sort_keys=True).encode()).hexdigest()
	key = f"cam_coverage:{digest}"
	result = frappe.cache.get_value(key)
	if result is None:
		result = fov.coverage_grid(outline, views)
		result["gap_count"] = len(result["gaps"])
		result["gaps"] = result["gaps"][:MAX_GAP_BOXES]
		frappe.cache.set_value(key, result, expires_in_sec=CACHE_SECONDS)
	result = {**result, "truncated": truncated}
	result["cameras"] = sorted(
		(
			{"name": name, "label": labels.get(name, name), "scenario": name not in labels, **numbers}
			for name, numbers in result.pop("views").items()
		),
		key=lambda row: (-row["only_pct"], -row["covered_pct"], row["label"]),
	)
	smallest = min((row.fov_reach_m for row in rows if row.fov_reach_m), default=0)
	# A cell larger than a view can miss that view completely.
	result["coarse"] = bool(smallest and result["cell_m"] > smallest / 2)
	return result


def targets_of(area: str | None = None, boundary: str | None = None) -> list[dict]:
	if boundary:
		cameras = frappe.get_list("Camera", filters={"siraj_boundary": boundary}, pluck="name", limit=0)
	elif area:
		cameras = frappe.get_list("Camera", filters={"city": area}, pluck="name", limit=0)
	else:
		return []
	if not cameras:
		return []
	return frappe.get_all(
		"Camera Coverage Target",
		filters={"parent": ["in", cameras], "parenttype": "Camera", "parentfield": "coverage_targets"},
		fields=["target_type", "description", "priority", "latitude", "longitude", "idx"],
		order_by="parent asc, idx asc",
		limit=0,
	)


def check_targets(targets: list[dict], *, include_demo: bool = False, extra=None) -> list[dict]:
	"""Name the active cameras that see each target. Without a position there is nothing to check."""
	result = []
	for target in targets:
		row = {
			"target_type": target.target_type,
			"description": target.description or "",
			"priority": target.priority or "",
			"latitude": target.latitude or "",
			"longitude": target.longitude or "",
			"seen_by": [],
			"state": "no_position",
		}
		try:
			latitude, longitude = validate_pair(target.latitude, target.longitude)
		except ValueError:
			latitude = longitude = None
		if latitude is not None and longitude is not None:
			lat, lon = float(latitude), float(longitude)
			views, _truncated = load_views(
				(lon, lat, lon, lat), camera_filters(status="Active", include_demo=include_demo)
			)
			row["seen_by"] = [view.name for view in views if point_in_geometry(lon, lat, view.geometry)]
			row["seen_by"] += [
				name for name, geometry in extra or [] if point_in_geometry(lon, lat, geometry)
			]
			row["state"] = "seen" if row["seen_by"] else "gap"
		result.append(row)
	return result


def scenario_view(values: dict) -> dict:
	"""Build the view of a camera that is only tried out. Nothing is saved."""
	try:
		latitude, longitude = validate_pair(values.get("latitude"), values.get("longitude"))
		if latitude is None or longitude is None:
			raise ValueError("Place the scenario camera on the map first")
		if values.get("fov_shape") == "Polygon":
			return fov.drawn_polygon(values.get("fov_geometry"))
		return fov.build_geometry(
			float(latitude),
			float(longitude),
			bearing=flt(values.get("bearing_deg")) % 360,
			width=360.0 if values.get("fov_shape") == "360" else flt(values.get("horizontal_fov_deg")),
			view_range=flt(values.get("view_range_m")),
			near_range=flt(values.get("near_range_m")),
			blind=[
				(flt(row.get("start_bearing")) % 360, flt(row.get("end_bearing")) % 360)
				for row in values.get("blind_sectors") or []
			],
		)
	except (AttributeError, TypeError, ValueError) as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)


def readable_outline(area: str | None, boundary: str | None) -> dict:
	"""Return the outline of an area or boundary that the user may read, or say what is missing."""
	if bool(area) == bool(boundary):
		frappe.throw(_("Choose one city or one boundary."), frappe.ValidationError)
	from camera_archive_management.utils.areas import boundary_outline

	name = area or boundary
	if area:
		frappe.get_doc("CAM City", area).check_permission("read")
	else:
		from camera_archive_management.geo import siraj

		siraj.require_camera_reader()
		if not frappe.db.exists("Admin Boundary", boundary):
			from camera_archive_management.utils.areas import _siraj_boundary_name

			boundary = _siraj_boundary_name(boundary)
		if not boundary:
			frappe.throw(_("The Siraj boundary is not available."), frappe.ValidationError)
	outline = area_outline(area) if area else boundary_outline(boundary)
	if not outline:
		frappe.throw(
			_("{0} has no outline. Choose a Siraj Admin Boundary with geometry.").format(name),
			frappe.ValidationError,
			title=_("Area Outline"),
		)
	return outline
