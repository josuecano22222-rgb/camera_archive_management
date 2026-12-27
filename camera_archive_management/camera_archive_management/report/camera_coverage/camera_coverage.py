from __future__ import annotations

import frappe

from camera_archive_management.utils.database import same_text
from camera_archive_management.utils.localization import camera_translation as _
from camera_archive_management.utils.localization import group_value
from camera_archive_management.utils.reporting import add_limit_warning, report_filters, take_limited_rows

GROUP_BY_MAP = {
	"City": "city",
	"Camera Type": "camera_type",
	"Status": "status",
	"Lookup Source": "lookup_source",
}


def execute(filters=None):
	filters = report_filters(filters)
	group_label = filters.get("group_by") or "City"
	if group_label == "Camera Area":
		group_label = "City"
	group_field = GROUP_BY_MAP.get(group_label, "city")

	conditions = {}
	if filters.get("camera_area"):
		conditions["city"] = filters.camera_area
	if filters.get("camera_type"):
		conditions["camera_type"] = filters.camera_type
	if filters.get("status"):
		conditions["status"] = filters.status
	from_source = {}
	if filters.get("lookup_source"):
		from_source = same_text(frappe.qb.DocType("Camera").lookup_source, filters.lookup_source)

	cameras = frappe.get_list(
		"Camera",
		filters=[conditions, from_source],
		fields=[
			"name",
			"camera_name",
			"camera_type",
			"status",
			"city",
			"lookup_source",
			"latitude",
			"longitude",
			"lookup_ambiguous",
		],
		order_by="camera_name asc, name asc",
		limit=10001,
	)
	cameras, cameras_truncated = take_limited_rows(cameras, 10000)

	if filters.get("only_missing_coordinates"):
		cameras = [c for c in cameras if not (c.get("latitude") and c.get("longitude"))]

	buckets = {}
	for cam in cameras:
		key = cam.get(group_field) or ""
		row = buckets.setdefault(
			key,
			{
				"group_value": key,
				"total_cameras": 0,
				"active": 0,
				"inactive": 0,
				"maintenance": 0,
				"with_coordinates": 0,
				"missing_coordinates": 0,
				"ambiguous_location": 0,
			},
		)
		row["total_cameras"] += 1
		status = cam.get("status")
		if status == "Active":
			row["active"] += 1
		elif status == "Inactive":
			row["inactive"] += 1
		elif status == "Maintenance":
			row["maintenance"] += 1

		# Exact text, so "0" is a coordinate. A cleared field holds an empty text.
		if cam.get("latitude") and cam.get("longitude"):
			row["with_coordinates"] += 1
		else:
			row["missing_coordinates"] += 1

		if cam.get("lookup_ambiguous"):
			row["ambiguous_location"] += 1

	data = list(buckets.values())
	data.sort(key=lambda r: (-r["total_cameras"], str(r["group_value"])))

	# Percent coverage (coordinates completeness)
	for row in data:
		row["group_value"] = (
			group_value(group_field, row["group_value"]) if row["group_value"] else _("Unspecified")
		)
		total = row["total_cameras"] or 1
		row["coordinate_coverage_pct"] = round((row["with_coordinates"] / total) * 100, 1)

	columns = [
		{"fieldname": "group_value", "label": _(group_label), "fieldtype": "Data", "width": 220},
		{"fieldname": "total_cameras", "label": _("Total Cameras"), "fieldtype": "Int", "width": 120},
		{"fieldname": "active", "label": _("Active"), "fieldtype": "Int", "width": 90},
		{"fieldname": "inactive", "label": _("Inactive"), "fieldtype": "Int", "width": 90},
		{"fieldname": "maintenance", "label": _("Maintenance"), "fieldtype": "Int", "width": 100},
		{"fieldname": "with_coordinates", "label": _("With Coordinates"), "fieldtype": "Int", "width": 130},
		{
			"fieldname": "missing_coordinates",
			"label": _("Missing Coordinates"),
			"fieldtype": "Int",
			"width": 150,
		},
		{"fieldname": "ambiguous_location", "label": _("Ambiguous"), "fieldtype": "Int", "width": 100},
		{
			"fieldname": "coordinate_coverage_pct",
			"label": _("Coordinate Coverage %"),
			"fieldtype": "Percent",
			"width": 160,
		},
	]

	total_cameras = sum(r["total_cameras"] for r in data)
	active = sum(r["active"] for r in data)
	with_coords = sum(r["with_coordinates"] for r in data)
	missing = sum(r["missing_coordinates"] for r in data)
	report_summary = [
		{"label": _("Groups"), "value": len(data), "indicator": "blue"},
		{"label": _("Total Cameras"), "value": total_cameras, "indicator": "green"},
		{"label": _("Active"), "value": active, "indicator": "green"},
		{"label": _("With Coordinates"), "value": with_coords, "indicator": "blue"},
		{"label": _("Missing Coordinates"), "value": missing, "indicator": "red" if missing else "green"},
	]
	add_limit_warning(report_summary, 10000, cameras_truncated)

	chart = {
		"data": {
			"labels": [r["group_value"] for r in data[:15]],
			"datasets": [
				{"name": _("Active"), "values": [r["active"] for r in data[:15]]},
				{"name": _("Inactive"), "values": [r["inactive"] for r in data[:15]]},
				{"name": _("Maintenance"), "values": [r["maintenance"] for r in data[:15]]},
			],
		},
		"type": "bar",
		"colors": ["#16a34a", "#64748b", "#f59e0b"],
		"barOptions": {"stacked": 1},
	}

	return columns, data, None, chart, report_summary
