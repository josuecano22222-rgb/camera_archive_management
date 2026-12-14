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

	vehicle_filters = {}
	if filters.get("vehicle"):
		vehicle_filters["name"] = filters.vehicle
	if filters.get("vehicle_type"):
		vehicle_filters["vehicle_type"] = filters.vehicle_type
	if filters.get("status"):
		vehicle_filters["status"] = filters.status

	vehicles = frappe.get_list(
		"CAM Vehicle",
		filters=vehicle_filters,
		fields=["name", "vehicle_name", "vehicle_number", "vehicle_type", "status", "is_demo_record"],
		order_by="vehicle_name asc, name asc",
		limit=10001,
	)
	vehicles, vehicles_truncated = take_limited_rows(vehicles, 10000)
	allowed = {v.name for v in vehicles}

	event_conditions = {}
	if start and end:
		event_conditions["detected_at"] = ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]
	elif start:
		event_conditions["detected_at"] = [">=", f"{start} 00:00:00"]
	elif end:
		event_conditions["detected_at"] = ["<=", f"{end} 23:59:59"]
	if filters.get("vehicle"):
		event_conditions["vehicle"] = filters.vehicle

	events = frappe.get_list(
		"Motion Event",
		filters=event_conditions,
		fields=["name", "vehicle", "camera", "motion_type", "detected_at", "address_snapshot"],
		order_by="detected_at desc, name desc",
		limit=20001,
	)
	events, events_truncated = take_limited_rows(events, 20000)

	by_vehicle = {}
	for v in vehicles:
		by_vehicle[v.name] = {
			"vehicle": v.name,
			"vehicle_name": v.vehicle_name,
			"vehicle_number": v.vehicle_number,
			"vehicle_type": v.vehicle_type,
			"status": v.status,
			"total_events": 0,
			"entries": 0,
			"exits": 0,
			"cameras_seen": set(),
			"last_seen": None,
			"last_camera": None,
			"last_address": None,
			"is_demo_record": v.is_demo_record,
		}

	for ev in events:
		vid = ev.get("vehicle")
		if not vid or vid not in allowed:
			continue
		row = by_vehicle[vid]
		row["total_events"] += 1
		if ev.get("motion_type") == "Entry":
			row["entries"] += 1
		elif ev.get("motion_type") == "Exit":
			row["exits"] += 1
		if ev.get("camera"):
			row["cameras_seen"].add(ev["camera"])
		detected = ev.get("detected_at")
		if detected and (not row["last_seen"] or detected > row["last_seen"]):
			row["last_seen"] = detected
			row["last_camera"] = ev.get("camera")
			row["last_address"] = ev.get("address_snapshot")

	data = []
	for row in by_vehicle.values():
		data.append(
			{
				"vehicle": row["vehicle"],
				"vehicle_name": row["vehicle_name"],
				"vehicle_number": row["vehicle_number"],
				"vehicle_type": row["vehicle_type"],
				"status": row["status"],
				"total_events": row["total_events"],
				"entries": row["entries"],
				"exits": row["exits"],
				"cameras_seen": len(row["cameras_seen"]),
				"last_seen": row["last_seen"],
				"last_camera": row["last_camera"],
				"last_address": row["last_address"],
				"is_demo_record": row["is_demo_record"],
			}
		)

	data.sort(key=lambda r: (-r["total_events"], str(r["vehicle_name"] or ""), str(r["vehicle"])))

	columns = [
		{
			"fieldname": "vehicle",
			"label": _("Vehicle"),
			"fieldtype": "Link",
			"options": "CAM Vehicle",
			"width": 150,
		},
		{"fieldname": "vehicle_name", "label": _("Vehicle Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "vehicle_number", "label": _("Vehicle Number"), "fieldtype": "Data", "width": 130},
		{
			"fieldname": "vehicle_type",
			"label": _("Vehicle Type"),
			"fieldtype": "Link",
			"options": "Vehicle Type",
			"width": 130,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "total_events", "label": _("Total Events"), "fieldtype": "Int", "width": 110},
		{"fieldname": "entries", "label": _("Entries"), "fieldtype": "Int", "width": 90},
		{"fieldname": "exits", "label": _("Exits"), "fieldtype": "Int", "width": 80},
		{"fieldname": "cameras_seen", "label": _("Cameras Seen"), "fieldtype": "Int", "width": 110},
		{"fieldname": "last_seen", "label": _("Last Seen"), "fieldtype": "Datetime", "width": 160},
		{
			"fieldname": "last_camera",
			"label": _("Last Camera"),
			"fieldtype": "Link",
			"options": "Camera",
			"width": 140,
		},
		{"fieldname": "last_address", "label": _("Last Address"), "fieldtype": "Data", "width": 220},
		{"fieldname": "is_demo_record", "label": _("Demo"), "fieldtype": "Check", "width": 70},
	]

	total_events = sum(r["total_events"] for r in data)
	active = sum(1 for r in data if r["total_events"] > 0)
	entries = sum(r["entries"] for r in data)
	exits = sum(r["exits"] for r in data)
	report_summary = [
		{"label": _("Vehicles"), "value": len(data), "indicator": "blue"},
		{"label": _("Vehicles With Activity"), "value": active, "indicator": "green"},
		{"label": _("Total Events"), "value": total_events, "indicator": "orange"},
		{"label": _("Entries"), "value": entries, "indicator": "blue"},
		{"label": _("Exits"), "value": exits, "indicator": "gray"},
	]
	add_limit_warning(report_summary, 10000, vehicles_truncated)
	add_limit_warning(report_summary, 20000, events_truncated)

	top = [r for r in data if r["total_events"] > 0][:15]
	chart = {
		"data": {
			"labels": [r["vehicle_name"] or r["vehicle"] for r in top],
			"datasets": [
				{"name": _("Entries"), "values": [r["entries"] for r in top]},
				{"name": _("Exits"), "values": [r["exits"] for r in top]},
			],
		},
		"type": "bar",
		"colors": ["#2563eb", "#f59e0b"],
	}

	return columns, data, None, chart, report_summary
