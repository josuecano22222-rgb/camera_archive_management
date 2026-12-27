from __future__ import annotations

import frappe

from camera_archive_management.utils.localization import camera_translation as _
from camera_archive_management.utils.localization import group_value
from camera_archive_management.utils.reporting import add_limit_warning, report_filters, take_limited_rows


def execute(filters=None):
	filters = report_filters(filters)
	group_by = filters.get("group_by") or "City"
	if group_by == "Camera Area":
		group_by = "City"
	group_field = {"City": "city", "Camera Type": "camera_type", "Status": "status"}.get(group_by, "city")

	conditions = {}
	if filters.get("camera_area"):
		conditions["city"] = filters.camera_area
	if filters.get("camera_type"):
		conditions["camera_type"] = filters.camera_type
	if filters.get("status"):
		conditions["status"] = filters.status

	rows = frappe.get_list(
		"Camera",
		filters=conditions,
		fields=[
			"name",
			"status",
			"camera_type",
			"city",
			"latitude",
			"longitude",
			"siraj_boundary",
			"lookup_ambiguous",
			"is_demo_record",
		],
		order_by="modified desc",
		limit=10001,
	)
	rows, rows_truncated = take_limited_rows(rows, 10000)

	buckets: dict[str, dict] = {}
	for row in rows:
		key = row.get(group_field) or ""
		bucket = buckets.setdefault(
			key,
			{
				"group": key,
				"total_cameras": 0,
				"active": 0,
				"inactive": 0,
				"maintenance": 0,
				"with_coordinates": 0,
				"missing_coordinates": 0,
				"with_admin_area": 0,
				"ambiguous_location": 0,
				"demo_records": 0,
			},
		)
		bucket["total_cameras"] += 1
		status = (row.get("status") or "").strip()
		if status == "Active":
			bucket["active"] += 1
		elif status == "Inactive":
			bucket["inactive"] += 1
		elif status == "Maintenance":
			bucket["maintenance"] += 1

		if row.get("latitude") and row.get("longitude"):
			bucket["with_coordinates"] += 1
		else:
			bucket["missing_coordinates"] += 1
		if row.get("siraj_boundary"):
			bucket["with_admin_area"] += 1
		if row.get("lookup_ambiguous"):
			bucket["ambiguous_location"] += 1
		if row.get("is_demo_record"):
			bucket["demo_records"] += 1

	data = sorted(buckets.values(), key=lambda r: (-r["total_cameras"], str(r["group"])))
	for row in data:
		row["group"] = group_value(group_field, row["group"]) if row["group"] else _("Unspecified")

	columns = [
		{"fieldname": "group", "label": _(group_by), "fieldtype": "Data", "width": 220},
		{"fieldname": "total_cameras", "label": _("Total Cameras"), "fieldtype": "Int", "width": 120},
		{"fieldname": "active", "label": _("Active"), "fieldtype": "Int", "width": 90},
		{"fieldname": "inactive", "label": _("Inactive"), "fieldtype": "Int", "width": 90},
		{"fieldname": "maintenance", "label": _("Maintenance"), "fieldtype": "Int", "width": 110},
		{"fieldname": "with_coordinates", "label": _("With Coordinates"), "fieldtype": "Int", "width": 130},
		{
			"fieldname": "missing_coordinates",
			"label": _("Missing Coordinates"),
			"fieldtype": "Int",
			"width": 150,
		},
		{"fieldname": "with_admin_area", "label": _("With Siraj Boundary"), "fieldtype": "Int", "width": 130},
		{
			"fieldname": "ambiguous_location",
			"label": _("Ambiguous Location"),
			"fieldtype": "Int",
			"width": 140,
		},
		{"fieldname": "demo_records", "label": _("Demo Records"), "fieldtype": "Int", "width": 110},
	]

	total = len(rows)
	active = sum(1 for r in rows if r.get("status") == "Active")
	inactive = sum(1 for r in rows if r.get("status") == "Inactive")
	maintenance = sum(1 for r in rows if r.get("status") == "Maintenance")
	missing_coords = sum(1 for r in rows if not (r.get("latitude") and r.get("longitude")))

	report_summary = [
		{"label": _("Total Cameras"), "value": total, "indicator": "blue"},
		{"label": _("Active"), "value": active, "indicator": "green"},
		{"label": _("Inactive"), "value": inactive, "indicator": "gray"},
		{"label": _("Maintenance"), "value": maintenance, "indicator": "orange"},
		{
			"label": _("Missing Coordinates"),
			"value": missing_coords,
			"indicator": "red" if missing_coords else "green",
		},
	]
	add_limit_warning(report_summary, 10000, rows_truncated)

	chart = {
		"data": {
			"labels": [d["group"] for d in data[:20]],
			"datasets": [
				{"name": _("Active"), "values": [d["active"] for d in data[:20]]},
				{"name": _("Inactive"), "values": [d["inactive"] for d in data[:20]]},
				{"name": _("Maintenance"), "values": [d["maintenance"] for d in data[:20]]},
			],
		},
		"type": "bar",
		"colors": ["#16a34a", "#94a3b8", "#f59e0b"],
	}

	return columns, data, None, chart, report_summary
