from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import getdate

from camera_archive_management.utils.localization import display_value
from camera_archive_management.utils.movement_statistics import movement_statistics
from camera_archive_management.utils.reporting import (
	add_limit_warning,
	movement_filters,
	report_filters,
	take_limited_rows,
)


def execute(filters=None):
	filters = report_filters(filters)
	start = getdate(filters.from_date) if filters.get("from_date") else None
	end = getdate(filters.to_date) if filters.get("to_date") else None
	if start and end and end < start:
		frappe.throw(_("To Date must not be earlier than From Date."))

	event_conditions = movement_filters(start, end)
	if filters.get("camera"):
		event_conditions["camera"] = filters.camera

	# camera metadata
	camera_filters = {}
	if filters.get("camera"):
		camera_filters["name"] = filters.camera
	if filters.get("camera_area"):
		camera_filters["city"] = filters.camera_area
	if filters.get("status"):
		camera_filters["status"] = filters.status

	cameras = frappe.get_list(
		"Camera",
		filters=camera_filters,
		fields=[
			"name",
			"camera_name",
			"status",
			"city",
			"camera_type",
			"latitude",
			"longitude",
			"is_demo_record",
		],
		order_by="camera_name asc, name asc",
		limit=10001,
	)
	cameras, cameras_truncated = take_limited_rows(cameras, 10000)
	statistics = movement_statistics(event_conditions, "camera") if cameras else {}

	data = []
	for camera in cameras:
		stats = statistics.get(camera.name) or frappe._dict()
		total_events = stats.total_events or 0
		identified_events = stats.identified_events or 0
		data.append(
			{
				"camera": camera.name,
				"camera_name": camera.camera_name,
				"status": display_value("status", camera.status),
				"area": camera.city,
				"camera_type": camera.camera_type,
				"total_events": total_events,
				"entries": stats.entries or 0,
				"exits": stats.exits or 0,
				"unique_vehicles": stats.unique_vehicles or 0,
				"identified_events": identified_events,
				"unidentified_events": total_events - identified_events,
				"last_event": stats.last_event,
				"latitude": camera.latitude,
				"longitude": camera.longitude,
				"is_demo_record": camera.is_demo_record,
			}
		)

	data.sort(key=lambda r: (-r["total_events"], str(r["camera_name"] or ""), str(r["camera"])))

	columns = [
		{"fieldname": "camera", "label": _("Camera"), "fieldtype": "Link", "options": "Camera", "width": 140},
		{"fieldname": "camera_name", "label": _("Camera Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "area",
			"label": _("City"),
			"fieldtype": "Link",
			"options": "CAM City",
			"width": 140,
		},
		{
			"fieldname": "camera_type",
			"label": _("Type"),
			"fieldtype": "Link",
			"options": "Camera Type",
			"width": 120,
		},
		{"fieldname": "total_events", "label": _("Total Events"), "fieldtype": "Int", "width": 110},
		{"fieldname": "entries", "label": _("Entries"), "fieldtype": "Int", "width": 90},
		{"fieldname": "exits", "label": _("Exits"), "fieldtype": "Int", "width": 80},
		{"fieldname": "unique_vehicles", "label": _("Unique Vehicles"), "fieldtype": "Int", "width": 120},
		{"fieldname": "identified_events", "label": _("Identified"), "fieldtype": "Int", "width": 100},
		{"fieldname": "unidentified_events", "label": _("Unidentified"), "fieldtype": "Int", "width": 110},
		{"fieldname": "last_event", "label": _("Last Event"), "fieldtype": "Datetime", "width": 160},
		{"fieldname": "latitude", "label": _("Latitude"), "fieldtype": "Data", "width": 120},
		{"fieldname": "longitude", "label": _("Longitude"), "fieldtype": "Data", "width": 120},
		{"fieldname": "is_demo_record", "label": _("Demo"), "fieldtype": "Check", "width": 70},
	]

	total_events = sum(r["total_events"] for r in data)
	active_cameras = sum(1 for camera in cameras if camera.get("status") == "Active")
	cameras_with_activity = sum(1 for r in data if r["total_events"] > 0)
	unidentified = sum(r["unidentified_events"] for r in data)

	report_summary = [
		{"label": _("Cameras"), "value": len(data), "indicator": "blue"},
		{"label": _("Active Cameras"), "value": active_cameras, "indicator": "green"},
		{"label": _("Cameras With Activity"), "value": cameras_with_activity, "indicator": "blue"},
		{"label": _("Total Events"), "value": total_events, "indicator": "orange"},
		{
			"label": _("Unidentified Events"),
			"value": unidentified,
			"indicator": "red" if unidentified else "green",
		},
	]
	add_limit_warning(report_summary, 10000, cameras_truncated)

	top = [r for r in data if r["total_events"] > 0][:15]
	chart = {
		"data": {
			"labels": [r["camera_name"] or r["camera"] for r in top],
			"datasets": [
				{"name": _("Entries"), "values": [r["entries"] for r in top]},
				{"name": _("Exits"), "values": [r["exits"] for r in top]},
			],
		},
		"type": "bar",
		"colors": ["#2563eb", "#f59e0b"],
	}

	return columns, data, None, chart, report_summary
