"""Permission-filtered map payloads for the Camera Archive Desk map."""

from __future__ import annotations

import json
from collections.abc import Collection
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe import _

from camera_archive_management.geo import natural_earth, siraj
from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.utils.camera_filters import (
	STATUSES,
	as_flag,
	camera_filters,
	parse_bbox,
	within_bbox,
)
from camera_archive_management.utils.database import stored_name
from camera_archive_management.utils.files import is_safe_frappe_file_url, known_readable
from camera_archive_management.utils.ports import port_list, port_text
from camera_archive_management.utils.reporting import NOT_CANCELLED, take_limited_rows

MAX_CAMERAS = 500
MAX_EVENTS = 2000
# Upper bound for one list-view MapView request. The adapters fetch through this endpoint instead
# of the paged list data, so the cap is independent of the list page size; crossing it is
# reported to the client (``truncated``) rather than silently dropping records.
MAX_MAP_FEATURES = 5000
CORE_COUNTRY_DATASET_ID = "natural-earth-admin0-110m"
MAX_CORE_COUNTRY_BOUNDARIES = 200
VIEW_SUMMARY_FIELDS = (
	"fov_enabled",
	"fov_shape",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"fov_source",
	"fov_confidence",
	"last_verified_on",
	"data_completeness_pct",
)


def _view_summary(row) -> dict:
	"""The view in numbers for the details card. The map loads the shapes separately, when shown."""
	enabled = bool(row.get("fov_enabled"))
	return {
		"fov_enabled": enabled,
		"fov_shape": (row.get("fov_shape") or "") if enabled else "",
		"bearing_deg": row.get("bearing_deg") if enabled and row.get("fov_shape") == "Wedge" else None,
		"horizontal_fov_deg": row.get("horizontal_fov_deg") if enabled else None,
		"view_range_m": row.get("view_range_m") if enabled else None,
		"fov_source": row.get("fov_source") or "",
		"fov_confidence": row.get("fov_confidence") or "",
		"last_verified_on": str(row.last_verified_on) if row.get("last_verified_on") else "",
		"data_completeness_pct": row.get("data_completeness_pct") or 0,
	}


@frappe.whitelist(methods=["GET"])
def get_core_country_boundaries() -> dict:
	"""Return Siraj's public-domain generalized country outlines for map context."""
	if frappe.session.user == "Guest" or not frappe.has_permission("Camera", "read"):
		frappe.throw(_("Sign in with Camera read permission to use the map."), frappe.PermissionError)
	data = natural_earth.load_layer(natural_earth.COUNTRY_LAYER)
	features = data.get("features") or []
	if len(features) >= MAX_CORE_COUNTRY_BOUNDARIES:
		frappe.throw(_("Country boundary count exceeded its safe map payload limit."), frappe.ValidationError)
	return {
		"type": "FeatureCollection",
		"features": [
			{
				"type": "Feature",
				"properties": {
					**(feature.get("properties") or {}),
					"name": (feature.get("properties") or {}).get("NAME") or "",
					"code": natural_earth.iso_code(feature.get("properties") or {}),
					"label": (feature.get("properties") or {}).get("NAME") or "",
				},
				"geometry": feature.get("geometry"),
			}
			for feature in features
			if feature.get("geometry")
		],
	}


def has_app_permission() -> bool:
	"""Return True if the active session may open Camera Archive Management from /desk."""
	if not frappe.session.user or frappe.session.user == "Guest":
		return False
	return any(
		bool(frappe.has_permission(doctype, "read", throw=False))
		for doctype in ("Camera", "Motion Event", "CAM Vehicle")
	)


@frappe.whitelist(methods=["GET", "POST"])
def get_custom_map_coords(
	doctype: str, filters: str | dict | list | None = None, type: str | None = None
) -> dict:
	"""Return permission-filtered point markers for DocTypes with nonstandard coordinate fields."""
	coordinate_fields = {
		"Geo Boundary": ("centroid_lat", "centroid_lon"),
		"Admin Boundary": ("centroid_lat", "centroid_lon"),
		"Motion Event": ("latitude_snapshot", "longitude_snapshot"),
		"Camera": ("latitude", "longitude"),
	}
	if not isinstance(doctype, str) or doctype not in coordinate_fields:
		frappe.throw(_("Map coordinates are not available for this DocType."), frappe.ValidationError)
	if doctype in ("Geo Boundary", "Admin Boundary"):
		siraj.require_camera_reader()
	elif not frappe.has_permission(doctype, "read"):
		frappe.throw(_("You do not have permission to read this DocType."), frappe.PermissionError)
	query_doctype = "Admin Boundary" if doctype == "Geo Boundary" else doctype

	if isinstance(filters, str):
		filters = frappe.parse_json(filters)
	if filters is not None and not isinstance(filters, (list, dict)):
		frappe.throw(_("Map filters must be a list or object."), frappe.ValidationError)

	latitude_field, longitude_field = coordinate_fields[doctype]
	fields = ["name", latitude_field, longitude_field]
	if doctype == "Camera":
		fields.extend(
			[
				"camera_name",
				"status",
				"camera_type",
				"importance",
				"area",
				"country",
				"province",
				"city",
				"street",
				"serial_number",
				"registration_code",
				"camera_number",
				"installation_date",
				"address",
				"ip_address",
				"port",
				"geo_admin_area",
				"geo_boundary",
				"siraj_boundary",
				"siraj_place",
				"field_of_view",
				*VIEW_SUMMARY_FIELDS,
				"description",
				"lookup_source",
				"lookup_confidence",
				"lookup_ambiguous",
				"lookup_resolved_at",
				"camera_photos_json",
				"primary_image",
				"is_demo_record",
			]
		)
	elif doctype == "Motion Event":
		fields.extend(
			[
				"camera",
				"camera_name_snapshot",
				"camera_type_snapshot",
				"administrative_area_snapshot",
				"motion_type",
				"detected_at",
				"vehicle",
				"is_demo_record",
			]
		)
	if doctype == "Geo Boundary":
		from camera_archive_management.utils.areas import _siraj_boundary_name

		def translate(key, value):
			if key == "name" and isinstance(value, str):
				return key, _siraj_boundary_name(value) or value
			if key == "boundary_code":
				return "pcode", value
			if key == "label":
				return "name_en", value
			if key == "dataset" and isinstance(value, str):
				return key, frappe.db.get_value("Geo Dataset", value, "siraj_dataset") or value
			return key, value

		if isinstance(filters, dict):
			filters = dict(translate(key, value) for key, value in filters.items())
		elif isinstance(filters, list):
			translated = []
			for row in filters:
				if isinstance(row, (tuple, list)) and len(row) == 4 and row[0] == "Geo Boundary":
					key, value = translate(row[1], row[3])
					translated.append(["Admin Boundary", key, row[2], value])
				elif isinstance(row, (tuple, list)) and len(row) == 3:
					key, value = translate(row[0], row[2])
					translated.append([key, row[1], value])
				else:
					translated.append(row)
			filters = translated
	if query_doctype == "Admin Boundary":
		fields.extend(["pcode", "name_en"])
		with siraj.geography_reader():
			rows = frappe.get_list(
				query_doctype,
				filters=filters or [],
				fields=fields,
				order_by="name asc",
				limit=MAX_MAP_FEATURES + 1,
			)
	else:
		rows = frappe.get_list(
			query_doctype,
			filters=filters or [],
			fields=fields,
			order_by="name asc",
			limit=MAX_MAP_FEATURES + 1,
		)
	truncated = len(rows) > MAX_MAP_FEATURES
	rows = rows[:MAX_MAP_FEATURES]
	skipped = 0
	gallery_by_camera = {row.name: _camera_gallery(row) for row in rows} if doctype == "Camera" else {}
	vehicles_by_name = {}
	vehicle_type_images = {}
	vehicle_movement_totals = {}
	if doctype == "Motion Event" and frappe.has_permission("Motion Event", "read"):
		vehicle_names = sorted({row.get("vehicle") for row in rows if row.get("vehicle")})
		if vehicle_names:
			count_rows = frappe.get_list(
				"Motion Event",
				filters={"vehicle": ["in", vehicle_names], **NOT_CANCELLED},
				fields=["vehicle", {"COUNT": "name", "as": "total"}],
				group_by="vehicle",
				order_by=None,  # Frappe v16 cannot sort grouped rows on PostgreSQL.
				limit=0,
			)
			vehicle_movement_totals = {row.vehicle: _safe_map_count(row.total) for row in count_rows}
	if doctype == "Motion Event" and frappe.has_permission("CAM Vehicle", "read"):
		vehicle_names = sorted({row.get("vehicle") for row in rows if row.get("vehicle")})
		vehicle_rows = (
			frappe.get_list(
				"CAM Vehicle",
				filters={"name": ["in", vehicle_names]},
				fields=["name", "vehicle_name", "vehicle_type", "vehicle_number", "vehicle_image", "status"],
				order_by="vehicle_name asc, name asc",
				limit=5000,
			)
			if vehicle_names
			else []
		)
		vehicles_by_name = {vehicle.name: vehicle for vehicle in vehicle_rows}
		vehicle_types = sorted({row.vehicle_type for row in vehicle_rows if row.vehicle_type})
		if vehicle_types and frappe.has_permission("Vehicle Type", "read"):
			type_rows = frappe.get_list(
				"Vehicle Type",
				filters={"name": ["in", vehicle_types]},
				fields=["name", "vehicle_type_image"],
				order_by="name asc",
				limit=500,
			)
			vehicle_type_images = {row.name: row.vehicle_type_image for row in type_rows}
	all_urls = {photo["url"] for photos in gallery_by_camera.values() for photo in photos}
	for vehicle in vehicles_by_name.values():
		if vehicle.vehicle_image:
			all_urls.add(vehicle.vehicle_image)
		if vehicle_type_images.get(vehicle.vehicle_type):
			all_urls.add(vehicle_type_images[vehicle.vehicle_type])
	file_map = _load_file_map(all_urls)
	readable = {("Camera", name) for name in gallery_by_camera}
	readable.update(("CAM Vehicle", name) for name in vehicles_by_name)
	readable.update(("Vehicle Type", name) for name in vehicle_type_images)
	features = []
	for row in rows:
		try:
			latitude, longitude = validate_pair(row.get(latitude_field), row.get(longitude_field))
		except ValueError:
			skipped += 1
			continue
		if latitude is None or longitude is None:
			skipped += 1
			continue
		properties = {"name": row.name}
		if query_doctype == "Admin Boundary":
			properties.update(
				{"label": row.get("name_en") or row.get("pcode") or row.name, "code": row.get("pcode") or ""}
			)
		if doctype == "Camera":
			photos = []
			for photo in gallery_by_camera.get(row.name, []):
				url = _clean_image_url(photo["url"], file_map, readable)
				photos.append(
					{
						"url": url,
						"caption": photo.get("caption") or "",
						"description": photo.get("description") or "",
						"primary": bool(photo.get("is_primary")),
						"unavailable": not bool(url),
					}
				)
			properties.update(
				{
					"label": row.camera_name or row.name,
					"status": row.status or "",
					"is_demo_record": bool(row.is_demo_record),
					"camera_type": row.camera_type or "",
					"importance": row.importance or "",
					"area": row.get("city") or "",
					"city": row.get("city") or "",
					"province": row.get("province") or "",
					"country": row.get("country") or "",
					"street": row.get("street") or "",
					"serial_number": row.serial_number or "",
					"registration_code": row.get("registration_code") or "",
					"camera_number": row.camera_number or "",
					"installation_date": str(row.installation_date) if row.installation_date else "",
					"address": row.address or "",
					"ip_address": row.ip_address or "",
					"port": port_text(row.port),
					"ports": port_list(row.port),
					"latitude": str(latitude),
					"longitude": str(longitude),
					"geo_admin_area": row.geo_admin_area or "",
					"geo_boundary": row.geo_boundary or "",
					"siraj_boundary": row.get("siraj_boundary") or "",
					"siraj_place": row.get("siraj_place") or "",
					"field_of_view": row.field_of_view or "",
					**_view_summary(row),
					"description": row.description or "",
					"lookup_source": row.lookup_source or "",
					"lookup_confidence": row.lookup_confidence,
					"lookup_ambiguous": bool(row.lookup_ambiguous),
					"lookup_resolved_at": str(row.lookup_resolved_at) if row.lookup_resolved_at else "",
					"photos": photos,
				}
			)
		elif doctype == "Motion Event":
			vehicle = vehicles_by_name.get(row.get("vehicle"))
			vehicle_image = _clean_image_url(vehicle.vehicle_image, file_map, readable) if vehicle else None
			vehicle_type_image = (
				_clean_image_url(vehicle_type_images.get(vehicle.vehicle_type), file_map, readable)
				if vehicle
				else None
			)
			properties.update(
				{
					"camera": row.get("camera") or "",
					"camera_name": row.get("camera_name_snapshot") or row.get("camera") or "",
					"camera_type": row.get("camera_type_snapshot") or "",
					"camera_area": row.get("administrative_area_snapshot") or "",
					"motion_type": row.get("motion_type") or "",
					"detected_at": str(row.get("detected_at") or ""),
					"vehicle": row.get("vehicle") or "",
					"vehicle_name": vehicle.vehicle_name if vehicle else (row.get("vehicle") or ""),
					"vehicle_type": vehicle.vehicle_type if vehicle else "",
					"vehicle_number": vehicle.vehicle_number if vehicle else "",
					"vehicle_status": vehicle.status if vehicle else "",
					"vehicle_image": vehicle_image or vehicle_type_image,
					"vehicle_image_source": "vehicle"
					if vehicle_image
					else ("type" if vehicle_type_image else "fallback"),
					"vehicle_movement_count": vehicle_movement_totals.get(row.get("vehicle"), 0),
					"is_demo_record": bool(row.get("is_demo_record")),
					"latitude": str(latitude),
					"longitude": str(longitude),
				}
			)
		features.append(
			{
				"type": "Feature",
				"properties": properties,
				"geometry": {
					"type": "Point",
					"coordinates": [float(longitude), float(latitude)],
				},
			}
		)
	return {
		"type": "FeatureCollection",
		"features": features,
		# GeoJSON foreign members: Leaflet ignores them; the list adapters show a notice.
		"truncated": truncated,
		"limit": MAX_MAP_FEATURES,
		"skipped": skipped,
	}


def _safe_map_count(value) -> int:
	try:
		return max(0, int(value or 0))
	except (TypeError, ValueError, OverflowError):
		return 0


def _clean_image_url(
	value: str | None, file_map: dict[str, list], readable: Collection[tuple[str, str]] = ()
) -> str | None:
	if not is_safe_frappe_file_url(value):
		return None
	# Records with an identical image share its URL, each with an own File row. One readable row is enough.
	rows = file_map.get(value, [])
	if known_readable(rows, readable) or any(
		frappe.has_permission("File", "read", row.name, throw=False) for row in rows
	):
		return value
	return None


def _camera_photo_sort_key(photo: dict) -> tuple[bool, int]:
	order = photo.get("sort_order", 0)
	if isinstance(order, bool) or not isinstance(order, int):
		order = 0
	return not bool(photo.get("is_primary")), order


def _camera_gallery(row) -> list[dict]:
	try:
		photos = json.loads(row.camera_photos_json or "[]")
	except (TypeError, json.JSONDecodeError):
		photos = []
	if not isinstance(photos, list):
		photos = []

	valid = [
		photo for photo in photos if isinstance(photo, dict) and is_safe_frappe_file_url(photo.get("url"))
	]
	if (
		row.primary_image
		and is_safe_frappe_file_url(row.primary_image)
		and not any(photo["url"] == row.primary_image for photo in valid)
	):
		valid.append(
			{"url": row.primary_image, "caption": "", "description": "", "is_primary": True, "sort_order": -1}
		)
	return sorted(valid, key=_camera_photo_sort_key)


def _load_file_map(urls: set[str]) -> dict[str, list]:
	"""Load every referenced File in bounded query batches, without capping gallery size."""
	if not urls:
		return {}
	result = {}
	ordered_urls = sorted(urls)
	for offset in range(0, len(ordered_urls), 500):
		rows = frappe.get_all(
			"File",
			filters={"file_url": ["in", ordered_urls[offset : offset + 500]]},
			fields=["name", "file_url", "is_private", "attached_to_doctype", "attached_to_name"],
			order_by="file_url asc, name asc",
			limit=0,
		)
		for row in rows:
			result.setdefault(row.file_url, []).append(row)
	return result


def _to_site_time(moment: datetime, *, end_of_range: bool) -> datetime:
	"""Convert an instant to the naive site time in which Frappe stores ``detected_at``.

	When clocks go back, one hour of site time happens twice and a stored value does not say
	which pass it belongs to. A bound inside that hour moves outwards by the length of the
	change, so the range may show a little too much but never hides an event.
	"""
	local = moment.astimezone(ZoneInfo(frappe.utils.get_system_timezone()))
	repeated = local.replace(fold=0).utcoffset() - local.replace(fold=1).utcoffset()
	if repeated > timedelta(0) and bool(local.fold) == end_of_range:
		local += repeated if end_of_range else -repeated
	return local.replace(tzinfo=None)


def _parse_map_datetime(value: str, *, end_of_day: bool = False) -> datetime:
	"""Parse a range bound. A date or a datetime without an offset is already site time."""
	if not isinstance(value, str) or not value or len(value) > 64:
		frappe.throw(_("Map dates must be ISO date or datetime values."), frappe.ValidationError)
	try:
		if len(value) == 10:
			parsed = datetime.strptime(value, "%Y-%m-%d")
			if end_of_day:
				parsed = parsed.replace(hour=23, minute=59, second=59)
		else:
			parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
		if parsed.tzinfo is not None:
			parsed = _to_site_time(parsed, end_of_range=end_of_day)
		return parsed.replace(microsecond=0)
	except (TypeError, ValueError, OverflowError):
		frappe.throw(_("Map dates must be valid ISO dates or datetimes."), frappe.ValidationError)


def _date_filter(start: str | None, end: str | None) -> dict:
	start_datetime = _parse_map_datetime(start) if start else None
	end_datetime = _parse_map_datetime(end, end_of_day=True) if end else None
	if start_datetime and end_datetime and end_datetime < start_datetime:
		frappe.throw(_("end must be on or after start."), frappe.ValidationError)
	if start_datetime and end_datetime and end_datetime - start_datetime > timedelta(days=367):
		frappe.throw(_("Map date range is limited to 367 days."), frappe.ValidationError)
	if start_datetime and end_datetime:
		return {
			"detected_at": [
				"between",
				[start_datetime.strftime("%Y-%m-%d %H:%M:%S"), end_datetime.strftime("%Y-%m-%d %H:%M:%S")],
			]
		}
	if start_datetime:
		return {"detected_at": [">=", start_datetime.strftime("%Y-%m-%d %H:%M:%S")]}
	if end_datetime:
		return {"detected_at": ["<=", end_datetime.strftime("%Y-%m-%d %H:%M:%S")]}
	return {}


@frappe.whitelist(methods=["GET"])
def map_payload(
	camera: str | None = None,
	vehicle: str | None = None,
	event: str | None = None,
	start: str | None = None,
	end: str | None = None,
	include_demo: bool | int | str | None = 0,
	camera_status: str | None = None,
	area: str | None = None,
	camera_type: str | None = None,
	importance: str | None = None,
	account: str | None = None,
	fov_state: str | None = None,
	bbox: str | None = None,
) -> dict:
	"""Return bounded, permission-filtered camera photos and vehicle movements.

	``bbox`` limits the cameras to one section of the map. The map sends it only when an archive has
	more cameras than one answer can hold.
	"""
	if frappe.session.user == "Guest" or not frappe.has_permission("Camera", "read"):
		frappe.throw(_("Sign in with Camera read permission to use the map."), frappe.PermissionError)
	for value, label in ((camera, "camera"), (vehicle, "vehicle"), (event, "event"), (area, "area")):
		if value is not None and (not isinstance(value, str) or not value or len(value) > 140):
			frappe.throw(_("Invalid {0} name.").format(label), frappe.ValidationError)
	camera, vehicle = stored_name("Camera", camera), stored_name("CAM Vehicle", vehicle)
	event, area = stored_name("Motion Event", event), stored_name("CAM City", area)
	include_demo = as_flag(include_demo, "include_demo")
	section = parse_bbox(bbox)
	filters = camera_filters(
		camera=camera,
		status=camera_status,
		area=area,
		camera_type=camera_type,
		importance=importance,
		account=account,
		fov_state=fov_state,
		include_demo=include_demo,
	)
	camera_rows = frappe.get_list(
		"Camera",
		filters=[*filters, within_bbox(section)] if section else filters,
		fields=[
			"name",
			"camera_name",
			"status",
			"camera_type",
			"importance",
			"area",
			"country",
			"province",
			"city",
			"street",
			"serial_number",
			"registration_code",
			"camera_number",
			"installation_date",
			"address",
			"ip_address",
			"port",
			"latitude",
			"longitude",
			"geo_admin_area",
			"geo_boundary",
			"siraj_boundary",
			"siraj_place",
			"field_of_view",
			*VIEW_SUMMARY_FIELDS,
			"description",
			"lookup_source",
			"lookup_confidence",
			"lookup_ambiguous",
			"lookup_resolved_at",
			"camera_photos_json",
			"primary_image",
			"is_demo_record",
		],
		order_by="camera_name asc, name asc",
		limit=MAX_CAMERAS + 1,
	)
	camera_rows, cameras_truncated = take_limited_rows(camera_rows, MAX_CAMERAS)
	gallery_by_camera = {row.name: _camera_gallery(row) for row in camera_rows}

	event_rows = []
	events_truncated = False
	if frappe.has_permission("Motion Event", "read"):
		event_filters = {**_date_filter(start, end), **NOT_CANCELLED}
		if not include_demo:
			event_filters["is_demo_record"] = 0
		filter_events_by_camera_scope = bool(
			area or camera_type or importance or account or fov_state or camera_status in STATUSES
		)
		event_camera_names = [row.name for row in camera_rows] if filter_events_by_camera_scope else []
		if filter_events_by_camera_scope and (cameras_truncated or section):
			# Neither the marker cap nor the visible section may drop the movements of other cameras.
			event_camera_names = frappe.get_list(
				"Camera", filters=filters, pluck="name", order_by="name asc", limit=0
			)
		empty_camera_scope = filter_events_by_camera_scope and not event_camera_names
		if filter_events_by_camera_scope and not empty_camera_scope:
			event_filters["camera"] = ["in", event_camera_names]
		elif camera:
			event_filters["camera"] = camera
		if vehicle:
			event_filters["vehicle"] = vehicle
		if event:
			event_filters["name"] = event
		if not empty_camera_scope:
			event_rows = frappe.get_list(
				"Motion Event",
				filters=event_filters,
				fields=[
					"name",
					"camera",
					"camera_name_snapshot",
					"camera_type_snapshot",
					"administrative_area_snapshot",
					"geo_admin_area_snapshot",
					"location_source_snapshot",
					"location_confidence_snapshot",
					"location_ambiguous_snapshot",
					"location_resolved_at_snapshot",
					"motion_type",
					"detected_at",
					"vehicle",
					"latitude_snapshot",
					"longitude_snapshot",
					"address_snapshot",
					"importance",
					"notes",
					"is_demo_record",
					"track_id",
					"event_source",
					"confidence",
					"subject_description",
					"person_count",
					"vehicle_color",
					"reference_no",
				],
				# Newest first, so a crossed limit drops the oldest movements, not today's.
				order_by="detected_at desc, name desc",
				limit=MAX_EVENTS + 1,
			)
			event_rows, events_truncated = take_limited_rows(event_rows, MAX_EVENTS)

	nearby_by_event: dict[str, list[dict]] = {}
	if event_rows:
		nearby_rows = frappe.get_all(
			"Motion Event Nearby Camera",
			filters={"parent": ["in", [row.name for row in event_rows]]},
			fields=["parent", "camera", "distance_m", "bearing_compass", "area", "camera_status", "note"],
			order_by="parent asc, distance_m asc, idx asc",
			limit=MAX_EVENTS * 20,
		)
		nearby_names = sorted({row.camera for row in nearby_rows if row.camera})
		visible_nearby = (
			set(frappe.get_list("Camera", filters={"name": ["in", nearby_names]}, pluck="name", limit=0))
			if nearby_names
			else set()
		)
		for row in nearby_rows:
			if row.camera not in visible_nearby:
				continue
			nearby_by_event.setdefault(row.parent, []).append(
				{
					"camera": row.camera or "",
					"distance_m": str(row.distance_m) if row.distance_m is not None else "",
					"bearing": row.bearing_compass or "",
					"area": row.area or "",
					"camera_status": row.camera_status or "",
					"note": row.note or "",
				}
			)

	vehicle_names = sorted({row.vehicle for row in event_rows if row.vehicle})
	can_read_vehicles = frappe.has_permission("CAM Vehicle", "read")
	vehicles = (
		frappe.get_list(
			"CAM Vehicle",
			filters={"name": ["in", vehicle_names]},
			fields=["name", "vehicle_name", "vehicle_type", "vehicle_number", "vehicle_image", "status"],
			order_by="vehicle_name asc, name asc",
			limit=MAX_EVENTS,
		)
		if vehicle_names and can_read_vehicles
		else []
	)
	vehicle_by_name = {row.name: row for row in vehicles}
	type_names = sorted({row.vehicle_type for row in vehicles if row.vehicle_type})
	can_read_vehicle_types = frappe.has_permission("Vehicle Type", "read")
	vehicle_types = (
		frappe.get_list(
			"Vehicle Type",
			filters={"name": ["in", type_names]},
			fields=["name", "vehicle_type_image"],
			order_by="name asc",
			limit=500,
		)
		if type_names and can_read_vehicle_types
		else []
	)
	type_images = {row.name: row.vehicle_type_image for row in vehicle_types}

	all_urls = {photo["url"] for photos in gallery_by_camera.values() for photo in photos}
	all_urls.update(row.vehicle_image for row in vehicles if row.vehicle_image)
	all_urls.update(image for image in type_images.values() if image)
	file_map = _load_file_map(all_urls)
	readable = {("Camera", row.name) for row in camera_rows}
	readable.update(("CAM Vehicle", name) for name in vehicle_by_name)
	readable.update(("Vehicle Type", name) for name in type_images)
	photos_by_camera = {}
	for camera_name, items in gallery_by_camera.items():
		photos = []
		for item in items:
			photo_url = _clean_image_url(item["url"], file_map, readable)
			photos.append(
				{
					"url": photo_url,
					"caption": item.get("caption") or "",
					"description": item.get("description") or "",
					"primary": bool(item.get("is_primary")),
					"unavailable": not bool(photo_url),
				}
			)
		photos_by_camera[camera_name] = photos

	cameras = []
	for row in camera_rows:
		try:
			lat, lon = validate_pair(row.latitude, row.longitude)
		except ValueError:
			continue
		if lat is None or lon is None:
			continue
		cameras.append(
			{
				"name": row.name,
				"label": row.camera_name or row.name,
				"status": row.status,
				"is_demo_record": bool(row.is_demo_record),
				"camera_type": row.camera_type,
				"importance": row.importance or "",
				"area": row.get("city") or "",
				"city": row.get("city") or "",
				"province": row.get("province") or "",
				"country": row.get("country") or "",
				"street": row.get("street") or "",
				"serial_number": row.serial_number or "",
				"registration_code": row.get("registration_code") or "",
				"camera_number": row.camera_number or "",
				"installation_date": str(row.installation_date) if row.installation_date else "",
				"address": row.address or "",
				"ip_address": row.ip_address or "",
				"port": port_text(row.port),
				"ports": port_list(row.port),
				"latitude": str(lat),
				"longitude": str(lon),
				"geo_admin_area": row.geo_admin_area,
				"geo_boundary": row.geo_boundary,
				"siraj_boundary": row.get("siraj_boundary") or "",
				"siraj_place": row.get("siraj_place") or "",
				"field_of_view": row.field_of_view or "",
				**_view_summary(row),
				"description": row.description or "",
				"lookup_source": row.lookup_source or "",
				"lookup_confidence": row.lookup_confidence,
				"lookup_ambiguous": bool(row.lookup_ambiguous),
				"lookup_resolved_at": str(row.lookup_resolved_at) if row.lookup_resolved_at else "",
				"photos": photos_by_camera.get(row.name, []),
			}
		)

	movements = []
	for event in event_rows:
		try:
			lat, lon = validate_pair(event.latitude_snapshot, event.longitude_snapshot)
		except ValueError:
			continue
		if lat is None or lon is None:
			continue
		vehicle = vehicle_by_name.get(event.vehicle)
		vehicle_image = None
		vehicle_type_image = None
		if vehicle:
			vehicle_image = _clean_image_url(vehicle.vehicle_image, file_map, readable)
			vehicle_type_image = _clean_image_url(type_images.get(vehicle.vehicle_type), file_map, readable)
		movements.append(
			{
				"name": event.name,
				"camera": event.camera,
				"camera_name": event.get("camera_name_snapshot") or event.camera,
				"camera_type": event.get("camera_type_snapshot") or "",
				"camera_area": event.get("administrative_area_snapshot") or "",
				"geo_admin_area": event.get("geo_admin_area_snapshot") or "",
				"location_source": event.get("location_source_snapshot") or "",
				"location_confidence": event.get("location_confidence_snapshot"),
				"location_ambiguous": bool(event.get("location_ambiguous_snapshot")),
				"location_resolved_at": str(event.get("location_resolved_at_snapshot"))
				if event.get("location_resolved_at_snapshot")
				else "",
				"motion_type": event.motion_type,
				"is_demo_record": bool(event.is_demo_record),
				"detected_at": str(event.detected_at),
				"latitude": str(lat),
				"longitude": str(lon),
				"address": event.address_snapshot or "",
				"importance": event.importance or "",
				"notes": event.notes or "",
				"track_id": event.get("track_id") or "",
				"event_source": event.get("event_source") or "",
				"confidence": event.get("confidence") or "",
				"subject_description": event.get("subject_description") or "",
				"person_count": event.get("person_count") or 0,
				"vehicle_color": event.get("vehicle_color") or "",
				"reference_no": event.get("reference_no") or "",
				"vehicle": event.vehicle,
				"vehicle_name": vehicle.vehicle_name if vehicle else event.vehicle,
				"vehicle_number": vehicle.vehicle_number if vehicle else "",
				"vehicle_type": vehicle.vehicle_type if vehicle else "",
				"vehicle_status": vehicle.status if vehicle else "",
				"vehicle_image": vehicle_image or vehicle_type_image,
				"vehicle_image_source": "vehicle"
				if vehicle_image
				else ("type" if vehicle_type_image else "fallback"),
				"nearby_cameras": nearby_by_event.get(event.name, []),
			}
		)

	return {
		"cameras": cameras,
		"movements": movements,
		"limits": {"cameras": MAX_CAMERAS, "movements": MAX_EVENTS},
		"truncated": {"cameras": cameras_truncated, "movements": events_truncated},
		"tile_layers": [
			{"id": "standard/base", "label": "Standard", "attribution": "© OpenStreetMap contributors"},
			{"id": "aerial/base", "label": "Aerial", "attribution": "© Esri"},
			{"id": "hybrid/base", "label": "Hybrid", "attribution": "© Esri"},
		],
	}
