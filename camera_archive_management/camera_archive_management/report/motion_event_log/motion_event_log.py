from __future__ import annotations

import frappe
from frappe.utils import getdate

from camera_archive_management.utils.localization import camera_translation as _
from camera_archive_management.utils.localization import display_value
from camera_archive_management.utils.reporting import add_limit_warning, movement_filters, report_filters


def execute(filters=None):
	filters = report_filters(filters)
	start = getdate(filters.from_date) if filters.get("from_date") else None
	end = getdate(filters.to_date) if filters.get("to_date") else None
	if start and end and end < start:
		frappe.throw(_("To Date must not be earlier than From Date."), frappe.ValidationError)

	conditions = movement_filters(start, end)
	for fieldname in ("camera", "vehicle", "motion_type"):
		if filters.get(fieldname):
			conditions[fieldname] = filters[fieldname]

	# get_list enforces DocType and record-level User Permissions/custom query conditions.
	rows = frappe.get_list(
		"Motion Event",
		filters=conditions,
		fields=[
			"name",
			"detected_at",
			"motion_type",
			"camera",
			"camera_name_snapshot",
			"administrative_area_snapshot",
			"vehicle",
			"address_snapshot",
			"latitude_snapshot",
			"longitude_snapshot",
			"importance",
		],
		order_by="detected_at desc, name desc",
		limit=5001,
	)
	truncated = len(rows) > 5000
	rows = rows[:5000]

	columns = [
		{
			"fieldname": "name",
			"label": _("Event"),
			"fieldtype": "Link",
			"options": "Motion Event",
			"width": 160,
		},
		{"fieldname": "detected_at", "label": _("Detected At"), "fieldtype": "Datetime", "width": 160},
		{"fieldname": "motion_type", "label": _("Movement"), "fieldtype": "Data", "width": 90},
		{"fieldname": "camera", "label": _("Camera"), "fieldtype": "Link", "options": "Camera", "width": 150},
		{"fieldname": "camera_name_snapshot", "label": _("Camera Name"), "fieldtype": "Data", "width": 180},
		{
			"fieldname": "administrative_area_snapshot",
			"label": _("City / Locality"),
			"fieldtype": "Data",
			"width": 140,
		},
		{
			"fieldname": "vehicle",
			"label": _("Vehicle"),
			"fieldtype": "Link",
			"options": "CAM Vehicle",
			"width": 150,
		},
		{"fieldname": "address_snapshot", "label": _("Address"), "fieldtype": "Data", "width": 260},
		{"fieldname": "latitude_snapshot", "label": _("Latitude"), "fieldtype": "Data", "width": 130},
		{"fieldname": "longitude_snapshot", "label": _("Longitude"), "fieldtype": "Data", "width": 130},
		{"fieldname": "importance", "label": _("Importance"), "fieldtype": "Data", "width": 90},
	]
	data = [dict(row) for row in rows]
	for row in data:
		for field in ("motion_type", "importance"):
			row[field] = display_value(field, row.get(field))
	summary = [{"label": _("Visible Events"), "value": len(data), "indicator": "blue"}]
	add_limit_warning(summary, 5000, truncated)
	return columns, data, None, None, summary
