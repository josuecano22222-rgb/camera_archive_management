from __future__ import annotations

import frappe

from camera_archive_management.utils.database import same_text
from camera_archive_management.utils.localization import camera_translation as _
from camera_archive_management.utils.localization import display_value, provenance
from camera_archive_management.utils.reporting import add_limit_warning, report_filters, take_limited_rows


def execute(filters=None):
	filters = report_filters(filters)
	conditions = {}
	if filters.get("camera_area"):
		conditions["city"] = filters.camera_area
	if filters.get("status"):
		conditions["status"] = filters.status
	from_source = {}
	if filters.get("lookup_source"):
		from_source = same_text(frappe.qb.DocType("Camera").lookup_source, filters.lookup_source)
	if filters.get("only_ambiguous"):
		conditions["lookup_ambiguous"] = 1

	query = frappe.qb.get_query(
		"Camera",
		filters=[conditions, from_source],
		fields=[
			"name",
			"camera_name",
			"camera_type",
			"city",
			"status",
			"latitude",
			"longitude",
			"address",
			"siraj_boundary",
			"lookup_source",
			"lookup_confidence",
			"lookup_ambiguous",
			"lookup_resolved_at",
		],
		limit=10001,
		ignore_permissions=False,
	)
	# Cameras that were never looked up come last. PostgreSQL would put them first by itself.
	camera, descending = frappe.qb.DocType("Camera"), frappe.qb.desc
	query = query.orderby(camera.lookup_ambiguous, order=descending).orderby(
		camera.lookup_resolved_at.isnull()
	)
	query = query.orderby(camera.lookup_resolved_at, order=descending).orderby(
		camera.camera_name, camera.name
	)
	rows, rows_truncated = take_limited_rows(query.run(as_dict=True), 10000)

	data = []
	by_source = {}
	for row in rows:
		r = dict(row)
		has_coordinates = (
			r.get("latitude") is not None
			and r.get("longitude") is not None
			and str(r.get("latitude")).strip() != ""
			and str(r.get("longitude")).strip() != ""
		)
		r["has_coordinates"] = 1 if has_coordinates else 0
		r["lookup_source"] = provenance(r.get("lookup_source"))
		r["status"] = display_value("status", r.get("status"))
		if filters.get("only_missing_coordinates") and has_coordinates:
			continue
		if filters.get("only_missing_admin_area") and r.get("siraj_boundary"):
			continue
		source = row.get("lookup_source")
		source = source.strip() if isinstance(source, str) else ""
		by_source[source] = by_source.get(source, 0) + 1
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
			"fieldname": "city",
			"label": _("City"),
			"fieldtype": "Link",
			"options": "CAM City",
			"width": 140,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "has_coordinates", "label": _("Has Coordinates"), "fieldtype": "Check", "width": 110},
		{"fieldname": "latitude", "label": _("Latitude (exact string)"), "fieldtype": "Data", "width": 160},
		{"fieldname": "longitude", "label": _("Longitude (exact string)"), "fieldtype": "Data", "width": 160},
		{"fieldname": "address", "label": _("Address"), "fieldtype": "Data", "width": 240},
		{
			"fieldname": "siraj_boundary",
			"label": _("Siraj Boundary"),
			"fieldtype": "Link",
			"options": "Admin Boundary",
			"width": 180,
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
	missing_admin = sum(1 for r in data if not r.get("siraj_boundary"))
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
			"label": _("Missing Siraj Boundary"),
			"value": missing_admin,
			"indicator": "orange" if missing_admin else "green",
		},
		{"label": _("Resolved"), "value": resolved, "indicator": "blue"},
	]
	add_limit_warning(report_summary, 10000, rows_truncated)

	# Group raw provenance first: an arbitrary value equal to a translated label is still distinct.
	labels = sorted(by_source, key=lambda value: (-by_source[value], value))[:12]
	chart = {
		"data": {
			"labels": [provenance(value) if value else _("Unspecified") for value in labels],
			"datasets": [{"name": _("Cameras"), "values": [by_source[l] for l in labels]}],
		},
		"type": "donut",
		"colors": ["#2563eb", "#16a34a", "#f59e0b", "#ef4444", "#8b5cf6", "#06b6d4", "#64748b"],
	}

	return columns, data, None, chart, report_summary
