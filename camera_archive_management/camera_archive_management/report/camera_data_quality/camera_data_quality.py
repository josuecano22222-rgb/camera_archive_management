"""Which camera records need work, and what is missing on each of them."""

from __future__ import annotations

from collections import Counter

import frappe
from frappe import _
from frappe.utils import cint

from camera_archive_management.utils.camera_fov import camera_point, is_verified, verification_cutoff
from camera_archive_management.utils.localization import display_value
from camera_archive_management.utils.reporting import add_limit_warning, report_filters, take_limited_rows

ROW_LIMIT = 10000


def execute(filters=None):
	filters = report_filters(filters)
	conditions = {}
	if filters.get("camera_area"):
		conditions["city"] = filters.camera_area
	if filters.get("status"):
		conditions["status"] = filters.status
	if not cint(filters.get("include_demo")):
		conditions["is_demo_record"] = 0
	cameras, truncated = take_limited_rows(
		frappe.get_list(
			"Camera",
			filters=conditions,
			fields=[
				"name",
				"camera_name",
				"city",
				"status",
				"serial_number",
				"location",
				"latitude",
				"longitude",
				"primary_image",
				"fov_enabled",
				"last_verified_on",
				"data_completeness_pct",
			],
			order_by="data_completeness_pct asc, camera_name asc, name asc",
			limit=ROW_LIMIT + 1,
		),
		ROW_LIMIT,
	)
	labels = {
		"position": _("No coordinates"),
		"view": _("No field of view"),
		"verified": _("Field of view not verified"),
		"photo": _("No photo"),
		"area": _("No city"),
		"serial": _("Serial number used twice"),
	}
	cutoff = verification_cutoff()
	serials = Counter(_plain(camera.serial_number) for camera in cameras if _plain(camera.serial_number))
	totals = Counter()
	rows = []
	for camera in cameras:
		found = {
			"position": not camera_point(camera),
			"view": not cint(camera.fov_enabled),
			"verified": bool(cint(camera.fov_enabled)) and not is_verified(camera.last_verified_on, cutoff),
			"photo": not camera.primary_image,
			"area": not camera.city,
			"serial": serials[_plain(camera.serial_number)] > 1,
		}
		problems = [key for key, present in found.items() if present]
		totals.update(problems)
		if filters.get("problem") and filters.problem not in problems:
			continue
		rows.append(
			{
				"camera": camera.name,
				"camera_name": camera.camera_name,
				"area": camera.city,
				"status": display_value("status", camera.status),
				"completeness": camera.data_completeness_pct,
				"last_verified_on": camera.last_verified_on,
				"problems": ", ".join(labels[key] for key in problems),
			}
		)

	columns = [
		{
			"fieldname": "camera",
			"label": _("Camera"),
			"fieldtype": "Link",
			"options": "Camera",
			"width": 130,
		},
		{"fieldname": "camera_name", "label": _("Camera Name"), "fieldtype": "Data", "width": 200},
		{
			"fieldname": "area",
			"label": _("City"),
			"fieldtype": "Link",
			"options": "CAM City",
			"width": 160,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{
			"fieldname": "completeness",
			"label": _("Data Completeness"),
			"fieldtype": "Percent",
			"width": 150,
		},
		{"fieldname": "last_verified_on", "label": _("Last Verified On"), "fieldtype": "Date", "width": 130},
		{"fieldname": "problems", "label": _("Problem"), "fieldtype": "Data", "width": 380},
	]
	average = sum(camera.data_completeness_pct or 0 for camera in cameras) / (len(cameras) or 1)
	summary = [
		{"label": _("Total Cameras"), "value": len(cameras), "indicator": "blue"},
		{
			"label": _("Average Completeness"),
			"value": f"{average:.0f}%",
			"datatype": "Data",
			"indicator": "green" if average >= 80 else "orange",
		},
	]
	summary += [
		{"label": label, "value": totals[key], "indicator": "red" if totals[key] else "green"}
		for key, label in labels.items()
	]
	add_limit_warning(summary, ROW_LIMIT, truncated)
	chart = {
		"data": {
			"labels": list(labels.values()),
			"datasets": [{"name": _("Cameras"), "values": [totals[key] for key in labels]}],
		},
		"type": "bar",
		"colors": ["#d97706"],
	}
	return columns, rows, None, chart, summary


def _plain(serial_number: str | None) -> str:
	return (serial_number or "").strip().casefold()
