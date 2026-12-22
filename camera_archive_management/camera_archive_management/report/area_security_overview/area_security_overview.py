from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import getdate

from camera_archive_management.utils.movement_statistics import movement_statistics
from camera_archive_management.utils.reporting import (
	add_limit_warning,
	movement_filters,
	report_filters,
	take_limited_rows,
)


def _empty_row(area: str, **values) -> dict:
	return {
		"camera_area": area,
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
		"unique_vehicles": 0,
		"last_event": None,
		"is_demo_record": 0,
		**values,
	}


def execute(filters=None):
	filters = report_filters(filters)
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
	by_area = {
		area.name: _empty_row(
			area.name,
			area_name=area.area_name or area.name,
			parent_camera_area=area.parent_camera_area,
			is_group=area.is_group,
			is_demo_record=area.is_demo_record,
		)
		for area in areas
	}

	def area_row(area: str) -> dict:
		"""Return the row for an area. Cameras without one share an "Unspecified" row."""
		if area not in by_area:
			by_area[area] = _empty_row("", area_name=area or _("Unspecified"))
		return by_area[area]

	camera_counts = frappe.get_list(
		"Camera",
		filters={"area": filters.camera_area} if filters.get("camera_area") else {},
		fields=["area", "status", {"COUNT": "name", "as": "total"}],
		group_by="area, status",
		order_by=None,
		limit=0,
	)
	for count in camera_counts:
		row = area_row(count.area or "")
		row["total_cameras"] += count.total
		if count.status in ("Active", "Inactive", "Maintenance"):
			row[count.status.lower()] += count.total

	event_conditions = movement_filters(start, end)
	for area, stats in movement_statistics(event_conditions, "area").items():
		# The queries above have found the area of the filter. Unlike Python they ignore upper and lower case.
		if filters.get("camera_area") and area not in by_area:
			continue
		row = area_row(area)
		for field in ("total_events", "entries", "exits", "unique_vehicles", "last_event"):
			row[field] = stats[field]

	data = list(by_area.values())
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

	if filters.get("camera_area"):
		unique_vehicles = sum(r["unique_vehicles"] for r in data)
	else:
		# One vehicle can visit several areas, so the total is not the sum of the rows.
		unique_vehicles = movement_statistics(event_conditions)[""].unique_vehicles
	report_summary = [
		{"label": _("Areas"), "value": len(data), "indicator": "blue"},
		{"label": _("Cameras"), "value": sum(r["total_cameras"] for r in data), "indicator": "green"},
		{"label": _("Events"), "value": sum(r["total_events"] for r in data), "indicator": "orange"},
		{"label": _("Unique Vehicles"), "value": unique_vehicles, "indicator": "purple"},
	]
	add_limit_warning(report_summary, 10000, areas_truncated)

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
