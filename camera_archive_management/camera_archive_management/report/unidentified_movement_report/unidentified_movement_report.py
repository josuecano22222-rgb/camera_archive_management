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

	conditions = {"vehicle": ["in", ["", None]]}
	if start and end:
		conditions["detected_at"] = ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]
	elif start:
		conditions["detected_at"] = [">=", f"{start} 00:00:00"]
	elif end:
		conditions["detected_at"] = ["<=", f"{end} 23:59:59"]
	if filters.get("camera"):
		conditions["camera"] = filters.camera
	if filters.get("motion_type"):
		conditions["motion_type"] = filters.motion_type
	area_filter = (filters.get("camera_area") or "").strip()
	if area_filter:
		conditions["camera_area_snapshot"] = area_filter

	events = frappe.get_list(
		"Motion Event",
		filters=conditions,
		fields=[
			"name",
			"detected_at",
			"camera",
			"camera_name_snapshot",
			"camera_area_snapshot",
			"motion_type",
			"address_snapshot",
			"latitude_snapshot",
			"longitude_snapshot",
			"importance",
			"location_ambiguous_snapshot",
		],
		order_by="detected_at desc, name desc",
		limit=10001,
	)
	events, events_truncated = take_limited_rows(events, 10000)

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
		{"fieldname": "camera", "label": _("Camera"), "fieldtype": "Link", "options": "Camera", "width": 140},
		{"fieldname": "camera_name_snapshot", "label": _("Camera Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "camera_area_snapshot", "label": _("Area"), "fieldtype": "Data", "width": 140},
		{"fieldname": "address_snapshot", "label": _("Address Snapshot"), "fieldtype": "Data", "width": 240},
		{"fieldname": "latitude_snapshot", "label": _("Latitude"), "fieldtype": "Data", "width": 120},
		{"fieldname": "longitude_snapshot", "label": _("Longitude"), "fieldtype": "Data", "width": 120},
		{"fieldname": "importance", "label": _("Importance"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "location_ambiguous_snapshot",
			"label": _("Ambiguous"),
			"fieldtype": "Check",
			"width": 90,
		},
	]

	data = [dict(row) for row in events]

	entries = sum(1 for r in data if r.get("motion_type") == "Entry")
	exits = sum(1 for r in data if r.get("motion_type") == "Exit")
	cameras = len({r.get("camera") for r in data if r.get("camera")})
	report_summary = [
		{"label": _("Unidentified Events"), "value": len(data), "indicator": "red" if data else "green"},
		{"label": _("Entries"), "value": entries, "indicator": "blue"},
		{"label": _("Exits"), "value": exits, "indicator": "orange"},
		{"label": _("Cameras Affected"), "value": cameras, "indicator": "gray"},
	]
	add_limit_warning(report_summary, 10000, events_truncated)

	# chart by day (last 30 buckets max) - simple grouping
	by_day = {}
	for r in data:
		d = str(r.get("detected_at"))[:10] if r.get("detected_at") else _("Unknown")
		by_day.setdefault(d, 0)
		by_day[d] += 1
	labels = sorted(by_day.keys())[-30:]
	chart = {
		"data": {
			"labels": labels,
			"datasets": [{"name": _("Unidentified Movements"), "values": [by_day[l] for l in labels]}],
		},
		"type": "line",
		"colors": ["#ef4444"],
	}

	return columns, data, None, chart, report_summary
