from __future__ import annotations

import frappe
from frappe import _

from camera_archive_management.utils.reporting import add_limit_warning, take_limited_rows


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = {}
	if filters.get("camera_area"):
		conditions["area"] = filters.camera_area
	if filters.get("status"):
		conditions["status"] = filters.status
	if filters.get("lookup_source"):
		conditions["lookup_source"] = filters.lookup_source
	if filters.get("only_ambiguous"):
		conditions["lookup_ambiguous"] = 1

	rows = frappe.get_list(
		"Camera",
		filters=conditions,
		fields=[
			"name",
			"camera_name",
			"camera_type",
			"area",
			"status",
			"latitude",
			"longitude",
			"address",
			"geo_admin_area",
			"geo_boundary",
			"lookup_source",
			"lookup_confidence",
			"lookup_ambiguous",
			"lookup_resolved_at",
		],
		order_by="lookup_ambiguous desc, lookup_resolved_at desc, camera_name asc, name asc",
		limit=10001,
	)
	rows, rows_truncated = take_limited_rows(rows, 10000)

	data = []
	for row in rows:
		r = dict(row)
		has_coordinates = (
			r.get("latitude") is not None
			and r.get("longitude") is not None
			and str(r.get("latitude")).strip() != ""
			and str(r.get("longitude")).strip() != ""
		)
		r["has_coordinates"] = 1 if has_coordinates else 0
		if filters.get("only_missing_coordinates") and has_coordinates:
			continue
		if filters.get("only_missing_admin_area") and r.get("geo_admin_area"):
			continue
		data.append(r)

	columns = [
		{"fieldname": "name", "label": _("Camera"), "fieldtype": "Link", "options": "Camera", "width": 150},
		{"fieldname": "camera_name", "label": _("Camera Name"), "fieldtype": "Data", "width": 190},
		{
			"fieldname": "camera_type",
			"label": _("Camera Type"),
			"fieldtype": "Link",
			"options": "Camera Type",
			"width": 130,
		},
		{
			"fieldname": "area",
			"label": _("Camera Area"),
			"fieldtype": "Link",
			"options": "Camera Area",
			"width": 140,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "has_coordinates", "label": _("Has Coordinates"), "fieldtype": "Check", "width": 110},
		{"fieldname": "latitude", "label": _("Latitude (exact string)"), "fieldtype": "Data", "width": 160},
		{"fieldname": "longitude", "label": _("Longitude (exact string)"), "fieldtype": "Data", "width": 160},
		{"fieldname": "address", "label": _("Address"), "fieldtype": "Data", "width": 240},
		{
			"fieldname": "geo_admin_area",
			"label": _("Admin Area"),
			"fieldtype": "Link",
			"options": "Geo Admin Area",
			"width": 160,
		},
		{
			"fieldname": "geo_boundary",
			"label": _("Boundary"),
			"fieldtype": "Link",
			"options": "Geo Boundary",
			"width": 140,
		},
		{"fieldname": "lookup_source", "label": _("Provenance"), "fieldtype": "Data", "width": 130},
		{
			"fieldname": "lookup_confidence",
			"label": _("Confidence (0-1)"),
			"fieldtype": "Float",
			"width": 120,
		},
		{"fieldname": "lookup_ambiguous", "label": _("Ambiguous"), "fieldtype": "Check", "width": 90},
		{"fieldname": "lookup_resolved_at", "label": _("Resolved At"), "fieldtype": "Datetime", "width": 160},
	]

	total = len(data)
	with_coords = sum(1 for r in data if r.get("has_coordinates"))
	missing_coords = total - with_coords
	ambiguous = sum(1 for r in data if r.get("lookup_ambiguous"))
	missing_admin = sum(1 for r in data if not r.get("geo_admin_area"))
	resolved = sum(1 for r in data if r.get("lookup_resolved_at"))

	report_summary = [
		{"label": _("Cameras"), "value": total, "indicator": "blue"},
		{
			"label": _("With Coordinates"),
			"value": with_coords,
			"indicator": "green" if with_coords == total else "orange",
		},
		{
			"label": _("Missing Coordinates"),
			"value": missing_coords,
			"indicator": "red" if missing_coords else "green",
		},
		{"label": _("Ambiguous"), "value": ambiguous, "indicator": "red" if ambiguous else "green"},
		{
			"label": _("Missing Admin Area"),
			"value": missing_admin,
			"indicator": "orange" if missing_admin else "green",
		},
		{"label": _("Resolved"), "value": resolved, "indicator": "blue"},
	]
	add_limit_warning(report_summary, 10000, rows_truncated)

	# Chart: by lookup_source
	by_source = {}
	for r in data:
		src = (r.get("lookup_source") or _("Unspecified")).strip() or _("Unspecified")
		by_source[src] = by_source.get(src, 0) + 1
	labels = sorted(by_source.keys(), key=lambda k: (-by_source[k], k))[:12]
	chart = {
		"data": {
			"labels": labels,
			"datasets": [{"name": _("Cameras"), "values": [by_source[l] for l in labels]}],
		},
		"type": "donut",
		"colors": ["#2563eb", "#16a34a", "#f59e0b", "#ef4444", "#8b5cf6", "#06b6d4", "#64748b"],
	}

	return columns, data, None, chart, report_summary
