from __future__ import annotations

from collections.abc import Collection

import frappe
from frappe import _
from frappe.utils import getdate

from camera_archive_management.utils.database import same_text
from camera_archive_management.utils.files import is_safe_frappe_file_url, known_readable
from camera_archive_management.utils.localization import display_value
from camera_archive_management.utils.reporting import (
	add_limit_warning,
	movement_filters,
	report_filters,
	take_limited_rows,
)


def _visible_image(value: str | None) -> str | None:
	return _load_visible_image_map({value}).get(value)


def _load_visible_image_map(urls: set[str], readable: Collection[tuple[str, str]] = ()) -> dict[str, str]:
	"""Batch-resolve readable File URLs once per report run to avoid N+1 queries."""
	safe_urls = sorted(url for url in urls if is_safe_frappe_file_url(url))
	if not safe_urls:
		return {}
	by_url: dict[str, list] = {}
	for offset in range(0, len(safe_urls), 500):
		chunk = safe_urls[offset : offset + 500]
		rows = frappe.get_all(
			"File",
			filters={"file_url": ["in", chunk]},
			fields=["name", "file_url", "is_private", "attached_to_doctype", "attached_to_name"],
			order_by="file_url asc, name asc",
			limit=0,
		)
		for row in rows:
			by_url.setdefault(row.file_url, []).append(row)
	return {
		url: url
		for url, rows in by_url.items()
		# Vehicles with an identical image share its URL, each with an own File row.
		if known_readable(rows, readable)
		or any(frappe.has_permission("File", "read", row.name, throw=False) for row in rows)
	}


def execute(filters=None):
	filters = report_filters(filters)
	start = getdate(filters.start_date) if filters.get("start_date") else None
	end = getdate(filters.end_date) if filters.get("end_date") else None
	if start and end and end < start:
		frappe.throw(_("End Date must not be earlier than Start Date."), frappe.ValidationError)
	if start and end and (end - start).days > 366:
		frappe.throw(_("Movement report range cannot exceed 367 days."), frappe.ValidationError)
	conditions = movement_filters(start, end)
	if filters.get("vehicle"):
		conditions["vehicle"] = filters.vehicle
	if filters.get("camera"):
		conditions["camera"] = filters.camera
	if filters.get("motion_type"):
		conditions["motion_type"] = filters.motion_type
	area_filter = (filters.get("camera_area") or "").strip()
	in_area = (
		same_text(frappe.qb.DocType("Motion Event").administrative_area_snapshot, area_filter)
		if area_filter
		else {}
	)

	events = frappe.get_list(
		"Motion Event",
		filters=[conditions, in_area],
		fields=[
			"name",
			"detected_at",
			"motion_type",
			"camera",
			"camera_name_snapshot",
			"administrative_area_snapshot",
			"vehicle",
			"latitude_snapshot",
			"longitude_snapshot",
			"address_snapshot",
			"importance",
			"location_ambiguous_snapshot",
		],
		order_by="detected_at desc, name asc",
		limit=5001,
	)
	events, events_truncated = take_limited_rows(events, 5000)

	vehicle_names = sorted({row.vehicle for row in events if row.get("vehicle")})
	can_read_vehicles = frappe.has_permission("CAM Vehicle", "read")
	vehicles = (
		frappe.get_list(
			"CAM Vehicle",
			filters={"name": ["in", vehicle_names]},
			fields=["name", "vehicle_name", "vehicle_number", "vehicle_type", "vehicle_image"],
			order_by="vehicle_name asc, name asc",
			limit=5000,
		)
		if vehicle_names and can_read_vehicles
		else []
	)
	by_name = {row.name: row for row in vehicles}
	type_names = sorted({row.vehicle_type for row in vehicles if row.get("vehicle_type")})
	can_read_vehicle_types = frappe.has_permission("Vehicle Type", "read")
	types = (
		frappe.get_list(
			"Vehicle Type",
			filters={"name": ["in", type_names]},
			fields=["name", "vehicle_type_image"],
			order_by="name asc",
			limit=5001,
		)
		if type_names and can_read_vehicle_types
		else []
	)
	type_image = {row.name: row.vehicle_type_image for row in types}
	candidate_urls = {
		url
		for vehicle in vehicles
		for url in (vehicle.get("vehicle_image"), type_image.get(vehicle.get("vehicle_type")))
		if url
	}
	readable = {("CAM Vehicle", name) for name in by_name} | {("Vehicle Type", name) for name in type_image}
	visible_images = _load_visible_image_map(candidate_urls, readable)

	columns = [
		{
			"fieldname": "name",
			"label": _("Motion Event"),
			"fieldtype": "Link",
			"options": "Motion Event",
			"width": 150,
		},
		{"fieldname": "detected_at", "label": _("Detected At"), "fieldtype": "Datetime", "width": 160},
		{"fieldname": "motion_type", "label": _("Movement"), "fieldtype": "Data", "width": 90},
		{"fieldname": "vehicle_name", "label": _("Vehicle"), "fieldtype": "Data", "width": 180},
		{"fieldname": "vehicle_number", "label": _("Vehicle Number"), "fieldtype": "Data", "width": 130},
		{"fieldname": "vehicle_image", "label": _("Vehicle Image"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "vehicle",
			"label": _("CAM Vehicle"),
			"fieldtype": "Link",
			"options": "CAM Vehicle",
			"width": 150,
		},
		{"fieldname": "camera", "label": _("Camera"), "fieldtype": "Link", "options": "Camera", "width": 140},
		{"fieldname": "camera_name_snapshot", "label": _("Camera Name"), "fieldtype": "Data", "width": 170},
		{
			"fieldname": "administrative_area_snapshot",
			"label": _("City / Locality"),
			"fieldtype": "Data",
			"width": 130,
		},
		{"fieldname": "latitude_snapshot", "label": _("Latitude (exact)"), "fieldtype": "Data", "width": 140},
		{
			"fieldname": "longitude_snapshot",
			"label": _("Longitude (exact)"),
			"fieldtype": "Data",
			"width": 140,
		},
		{"fieldname": "address_snapshot", "label": _("Address Snapshot"), "fieldtype": "Data", "width": 240},
		{"fieldname": "importance", "label": _("Importance"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "location_ambiguous_snapshot",
			"label": _("Ambiguous"),
			"fieldtype": "Check",
			"width": 90,
		},
	]

	data = []
	for event in events:
		vehicle = by_name.get(event.get("vehicle"))
		image = None
		if vehicle:
			image = visible_images.get(vehicle.get("vehicle_image"))
			if not image and vehicle.get("vehicle_type"):
				image = visible_images.get(type_image.get(vehicle.get("vehicle_type")))
		data.append(
			{
				"name": event.name,
				"detected_at": event.detected_at,
				"motion_type": display_value("motion_type", event.motion_type),
				"vehicle_name": vehicle.vehicle_name
				if vehicle
				else (event.get("vehicle") or _("Unidentified vehicle")),
				"vehicle_number": vehicle.vehicle_number if vehicle else "",
				"vehicle_image": image or "",
				"vehicle": event.get("vehicle"),
				"camera": event.camera,
				"camera_name_snapshot": event.get("camera_name_snapshot"),
				"administrative_area_snapshot": event.get("administrative_area_snapshot"),
				"latitude_snapshot": event.latitude_snapshot,
				"longitude_snapshot": event.longitude_snapshot,
				"address_snapshot": event.address_snapshot,
				"importance": display_value("importance", event.importance),
				"location_ambiguous_snapshot": event.get("location_ambiguous_snapshot"),
			}
		)

	total = len(data)
	entries = sum(1 for event in events if event.get("motion_type") == "Entry")
	exits = sum(1 for event in events if event.get("motion_type") == "Exit")
	unique_vehicles = len({r["vehicle"] for r in data if r.get("vehicle")})
	unique_cameras = len({r["camera"] for r in data if r.get("camera")})
	report_summary = [
		{"label": _("Events"), "value": total, "indicator": "blue"},
		{"label": _("Entries"), "value": entries, "indicator": "green"},
		{"label": _("Exits"), "value": exits, "indicator": "orange"},
		{"label": _("Unique Vehicles"), "value": unique_vehicles, "indicator": "purple"},
		{"label": _("Cameras"), "value": unique_cameras, "indicator": "gray"},
	]
	add_limit_warning(report_summary, 5000, events_truncated)

	by_day = {}
	for event in events:
		day = str(event.get("detected_at"))[:10] if event.get("detected_at") else _("Unknown")
		bucket = by_day.setdefault(day, {"Entry": 0, "Exit": 0})
		mt = event.get("motion_type")
		if mt in bucket:
			bucket[mt] += 1
		else:
			bucket[mt] = bucket.get(mt, 0) + 1
	labels = sorted(by_day.keys())[-45:]
	chart = {
		"data": {
			"labels": labels,
			"datasets": [
				{"name": _("Entry"), "values": [by_day[d].get("Entry", 0) for d in labels]},
				{"name": _("Exit"), "values": [by_day[d].get("Exit", 0) for d in labels]},
			],
		},
		"type": "line",
		"colors": ["#2563eb", "#f59e0b"],
	}

	return columns, data, None, chart, report_summary
