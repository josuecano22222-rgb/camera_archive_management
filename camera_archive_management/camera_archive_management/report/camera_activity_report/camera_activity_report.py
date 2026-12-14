from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import getdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	start = getdate(filters.from_date) if filters.get("from_date") else None
	end = getdate(filters.to_date) if filters.get("to_date") else None
	if start and end and end < start:
		frappe.throw(_("To Date must not be earlier than From Date."))

	event_conditions = {}
	if start and end:
		event_conditions["detected_at"] = ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]
	elif start:
		event_conditions["detected_at"] = [">=", f"{start} 00:00:00"]
	elif end:
		event_conditions["detected_at"] = ["<=", f"{end} 23:59:59"]
	if filters.get("camera"):
		event_conditions["camera"] = filters.camera

	events = frappe.get_list(
		"Motion Event",
		filters=event_conditions,
		fields=["name", "camera", "vehicle", "motion_type", "detected_at"],
		order_by="detected_at desc, name desc",
		limit=20000,
	)

	# camera metadata
	camera_filters = {}
	if filters.get("camera"):
		camera_filters["name"] = filters.camera
	if filters.get("camera_area"):
		camera_filters["area"] = filters.camera_area
	if filters.get("status"):
		camera_filters["status"] = filters.status

	cameras = frappe.get_list(
		"Camera",
		filters=camera_filters,
		fields=[
			"name",
			"camera_name",
			"status",
			"area",
			"camera_type",
			"latitude",
			"longitude",
			"is_demo_record",
		],
		order_by="camera_name asc, name asc",
		limit=10000,
	)
	allowed = {c.name for c in cameras}

	by_camera: dict[str, dict] = {}
	for c in cameras:
		by_camera[c.name] = {
			"camera": c.name,
			"camera_name": c.camera_name,
			"status": c.status,
			"area": c.area,
			"camera_type": c.camera_type,
			"total_events": 0,
			"entries": 0,
			"exits": 0,
			"unique_vehicles": set(),
			"identified_events": 0,
			"unidentified_events": 0,
			"last_event": None,
			"latitude": c.latitude,
			"longitude": c.longitude,
			"is_demo_record": c.is_demo_record,
		}

	for ev in events:
		cam = ev.get("camera")
		if not cam or (allowed and cam not in allowed):
			continue
		row = by_camera.setdefault(
			cam,
			{
				"camera": cam,
				"camera_name": cam,
				"status": "",
				"area": "",
				"camera_type": "",
				"total_events": 0,
				"entries": 0,
				"exits": 0,
				"unique_vehicles": set(),
				"identified_events": 0,
				"unidentified_events": 0,
				"last_event": None,
				"latitude": None,
				"longitude": None,
				"is_demo_record": 0,
			},
		)
		row["total_events"] += 1
		if ev.get("motion_type") == "Entry":
			row["entries"] += 1
		elif ev.get("motion_type") == "Exit":
			row["exits"] += 1
		if ev.get("vehicle"):
			row["unique_vehicles"].add(ev["vehicle"])
			row["identified_events"] += 1
		else:
			row["unidentified_events"] += 1
		if not row["last_event"] or ev.get("detected_at") > row["last_event"]:
			row["last_event"] = ev.get("detected_at")

	data = []
	for row in by_camera.values():
		data.append(
			{
				"camera": row["camera"],
				"camera_name": row["camera_name"],
				"status": row["status"],
				"area": row["area"],
				"camera_type": row["camera_type"],
				"total_events": row["total_events"],
				"entries": row["entries"],
				"exits": row["exits"],
				"unique_vehicles": len(row["unique_vehicles"]),
				"identified_events": row["identified_events"],
				"unidentified_events": row["unidentified_events"],
				"last_event": row["last_event"],
				"latitude": row["latitude"],
				"longitude": row["longitude"],
				"is_demo_record": row["is_demo_record"],
			}
		)

	data.sort(key=lambda r: (-r["total_events"], str(r["camera_name"] or ""), str(r["camera"])))

	columns = [
		{"fieldname": "camera", "label": _("Camera"), "fieldtype": "Link", "options": "Camera", "width": 140},
		{"fieldname": "camera_name", "label": _("Camera Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "area",
			"label": _("Area"),
			"fieldtype": "Link",
			"options": "Camera Area",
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
	active_cameras = sum(1 for r in data if r["status"] == "Active")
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
