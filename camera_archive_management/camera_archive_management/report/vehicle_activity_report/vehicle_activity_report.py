from __future__ import annotations

import frappe
from frappe.utils import getdate

from camera_archive_management.utils.localization import camera_translation as _
from camera_archive_management.utils.localization import display_value
from camera_archive_management.utils.movement_statistics import movement_statistics
from camera_archive_management.utils.reporting import (
	add_limit_warning,
	movement_filters,
	report_filters,
	take_limited_rows,
)


def _latest_events(statistics: dict, conditions: dict) -> dict:
	"""Find the event behind each vehicle's latest time, for its camera and address."""
	latest = {}
	names = sorted(statistics)
	for offset in range(0, len(names), 500):
		batch = names[offset : offset + 500]
		rows = frappe.get_list(
			"Motion Event",
			filters={
				**conditions,
				"vehicle": ["in", batch],
				"detected_at": ["in", sorted({str(statistics[name].last_event) for name in batch})],
			},
			fields=["vehicle", "camera", "detected_at", "address_snapshot"],
			order_by="detected_at desc, name desc",
			limit=0,
		)
		for row in rows:
			vehicle = statistics.get(row.vehicle)
			if vehicle and row.detected_at == vehicle.last_event:
				latest.setdefault(row.vehicle, row)
	return latest


def execute(filters=None):
	filters = report_filters(filters)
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

	event_conditions = movement_filters(start, end)
	if filters.get("vehicle"):
		event_conditions["vehicle"] = filters.vehicle
	statistics = movement_statistics(event_conditions, "vehicle") if vehicles else {}
	statistics = {v.name: statistics[v.name] for v in vehicles if v.name in statistics}
	latest_events = _latest_events(statistics, event_conditions)

	data = []
	for vehicle in vehicles:
		stats = statistics.get(vehicle.name) or frappe._dict()
		latest = latest_events.get(vehicle.name) or frappe._dict()
		data.append(
			{
				"vehicle": vehicle.name,
				"vehicle_name": vehicle.vehicle_name,
				"vehicle_number": vehicle.vehicle_number,
				"vehicle_type": vehicle.vehicle_type,
				"status": display_value("vehicle_status", vehicle.status),
				"total_events": stats.total_events or 0,
				"entries": stats.entries or 0,
				"exits": stats.exits or 0,
				"cameras_seen": stats.unique_cameras or 0,
				"last_seen": stats.last_event,
				"last_camera": latest.camera,
				"last_address": latest.address_snapshot,
				"is_demo_record": vehicle.is_demo_record,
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
