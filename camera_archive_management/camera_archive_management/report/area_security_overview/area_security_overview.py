from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import getdate

from camera_archive_management.utils.reporting import add_limit_warning, take_limited_rows


def execute(filters=None):
	filters = frappe._dict(filters or {})
	start = getdate(filters.from_date) if filters.get("from_date") else None
	end = getdate(filters.to_date) if filters.get("to_date") else None
	if start and end and end < start:
		frappe.throw(_("To Date must not be earlier than From Date."))

	area_filters = {}
	if filters.get("camera_area"):
		area_filters["name"] = filters.camera_area
	areas = frappe.get_list(
		"Camera Area",
		filters=area_filters,
		fields=["name", "area_name", "parent_camera_area", "is_group", "is_demo_record"],
		order_by="area_name asc, name asc",
		limit=10001,
	)
	areas, areas_truncated = take_limited_rows(areas, 10000)
	area_names = {a.name for a in areas}
	# ensure we also show "Unspecified" bucket for cameras with no area
	by_area = {}
	for a in areas:
		by_area[a.name] = {
			"camera_area": a.name,
			"area_name": a.area_name or a.name,
			"parent_camera_area": a.parent_camera_area,
			"is_group": a.is_group,
			"total_cameras": 0,
			"active": 0,
			"inactive": 0,
			"maintenance": 0,
			"total_events": 0,
			"entries": 0,
			"exits": 0,
			"unique_vehicles": set(),
			"last_event": None,
			"is_demo_record": a.is_demo_record,
		}

	cameras = frappe.get_list(
		"Camera",
		fields=["name", "area", "status"],
		order_by="name asc",
		limit=10001,
	)
	cameras, cameras_truncated = take_limited_rows(cameras, 10000)
	camera_area_map = {}
	for cam in cameras:
		area = cam.area or _("Unspecified")
		camera_area_map[cam.name] = area
		if filters.get("camera_area") and area != filters.camera_area:
			continue
		row = by_area.setdefault(
			area,
			{
				"camera_area": area if area in area_names else "",
				"area_name": area,
				"parent_camera_area": "",
				"is_group": 0,
				"total_cameras": 0,
				"active": 0,
				"inactive": 0,
				"maintenance": 0,
				"total_events": 0,
				"entries": 0,
				"exits": 0,
				"unique_vehicles": set(),
				"last_event": None,
				"is_demo_record": 0,
			},
		)
		row["total_cameras"] += 1
		if cam.status == "Active":
			row["active"] += 1
		elif cam.status == "Inactive":
			row["inactive"] += 1
		elif cam.status == "Maintenance":
			row["maintenance"] += 1

	event_conditions = {}
	if start and end:
		event_conditions["detected_at"] = ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]
	elif start:
		event_conditions["detected_at"] = [">=", f"{start} 00:00:00"]
	elif end:
		event_conditions["detected_at"] = ["<=", f"{end} 23:59:59"]

	events = frappe.get_list(
		"Motion Event",
		filters=event_conditions,
		fields=["name", "camera", "vehicle", "motion_type", "detected_at"],
		order_by="detected_at desc, name desc",
		limit=20001,
	)
	events, events_truncated = take_limited_rows(events, 20000)
	for ev in events:
		area = camera_area_map.get(ev.get("camera")) or _("Unspecified")
		if filters.get("camera_area") and area != filters.camera_area:
			continue
		row = by_area.setdefault(
			area,
			{
				"camera_area": area if area in area_names else "",
				"area_name": area,
				"parent_camera_area": "",
				"is_group": 0,
				"total_cameras": 0,
				"active": 0,
				"inactive": 0,
				"maintenance": 0,
				"total_events": 0,
				"entries": 0,
				"exits": 0,
				"unique_vehicles": set(),
				"last_event": None,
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
		if ev.get("detected_at") and (not row["last_event"] or ev["detected_at"] > row["last_event"]):
			row["last_event"] = ev["detected_at"]

	data = []
	for row in by_area.values():
		data.append(
			{
				"camera_area": row["camera_area"],
				"area_name": row["area_name"],
				"parent_camera_area": row["parent_camera_area"],
				"is_group": row["is_group"],
				"total_cameras": row["total_cameras"],
				"active": row["active"],
				"inactive": row["inactive"],
				"maintenance": row["maintenance"],
				"total_events": row["total_events"],
				"entries": row["entries"],
				"exits": row["exits"],
				"unique_vehicles": len(row["unique_vehicles"]),
				"last_event": row["last_event"],
				"is_demo_record": row["is_demo_record"],
			}
		)

	data.sort(key=lambda r: (-r["total_events"], -r["total_cameras"], str(r["area_name"])))

	columns = [
		{
			"fieldname": "camera_area",
			"label": _("Camera Area"),
			"fieldtype": "Link",
			"options": "Camera Area",
			"width": 160,
		},
		{"fieldname": "area_name", "label": _("Area Name"), "fieldtype": "Data", "width": 180},
		{
			"fieldname": "parent_camera_area",
			"label": _("Parent Area"),
			"fieldtype": "Link",
			"options": "Camera Area",
			"width": 160,
		},
		{"fieldname": "total_cameras", "label": _("Total Cameras"), "fieldtype": "Int", "width": 110},
		{"fieldname": "active", "label": _("Active"), "fieldtype": "Int", "width": 80},
		{"fieldname": "inactive", "label": _("Inactive"), "fieldtype": "Int", "width": 80},
		{"fieldname": "maintenance", "label": _("Maintenance"), "fieldtype": "Int", "width": 100},
		{"fieldname": "total_events", "label": _("Total Events"), "fieldtype": "Int", "width": 110},
		{"fieldname": "entries", "label": _("Entries"), "fieldtype": "Int", "width": 80},
		{"fieldname": "exits", "label": _("Exits"), "fieldtype": "Int", "width": 80},
		{"fieldname": "unique_vehicles", "label": _("Unique Vehicles"), "fieldtype": "Int", "width": 120},
		{"fieldname": "last_event", "label": _("Last Event"), "fieldtype": "Datetime", "width": 160},
		{"fieldname": "is_demo_record", "label": _("Demo"), "fieldtype": "Check", "width": 70},
	]

	all_vehicles = set()
	for row in by_area.values():
		all_vehicles |= row["unique_vehicles"]
	report_summary = [
		{"label": _("Areas"), "value": len(data), "indicator": "blue"},
		{"label": _("Cameras"), "value": sum(r["total_cameras"] for r in data), "indicator": "green"},
		{"label": _("Events"), "value": sum(r["total_events"] for r in data), "indicator": "orange"},
		{"label": _("Unique Vehicles"), "value": len(all_vehicles), "indicator": "purple"},
	]
	add_limit_warning(report_summary, 10000, areas_truncated)
	add_limit_warning(report_summary, 10000, cameras_truncated)
	add_limit_warning(report_summary, 20000, events_truncated)

	top = data[:15]
	chart = {
		"data": {
			"labels": [r["area_name"] for r in top],
			"datasets": [
				{"name": _("Events"), "values": [r["total_events"] for r in top]},
				{"name": _("Cameras"), "values": [r["total_cameras"] for r in top]},
			],
		},
		"type": "bar",
		"colors": ["#f59e0b", "#2563eb"],
	}

	return columns, data, None, chart, report_summary
