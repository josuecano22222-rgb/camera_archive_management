from __future__ import annotations

from datetime import date

import frappe
from frappe import _

from camera_archive_management.utils.database import stored_choice, stored_name

# A corrected Motion Event is cancelled and amended, so both copies stay in the table. Every map,
# statistic and report counts drafts and submitted events, never the cancelled original.
NOT_CANCELLED = {"docstatus": ["<", 2]}
_LINKS = {
	"camera": "Camera",
	"camera_area": "CAM City",
	"boundary": "Admin Boundary",
	"camera_type": "Camera Type",
	"vehicle": "CAM Vehicle",
	"vehicle_type": "Vehicle Type",
}
_CHOICES = {"motion_type": "Motion Event", "status": "Camera"}


def report_filters(filters: dict | None) -> frappe._dict:
	"""Return the filters with names and choices as they are stored.

	The filter bar sends them like that. A saved link or an API call can have another spelling, which
	MariaDB finds and PostgreSQL does not.
	"""
	filters = frappe._dict(filters or {})
	for fieldname, doctype in _LINKS.items():
		if filters.get(fieldname):
			filters[fieldname] = stored_name(doctype, filters[fieldname])
	for fieldname, doctype in _CHOICES.items():
		if filters.get(fieldname):
			filters[fieldname] = stored_choice(doctype, fieldname, filters[fieldname])
	return filters


def take_limited_rows(rows: list, limit: int) -> tuple[list, bool]:
	"""Return at most ``limit`` rows and whether the query contained more."""
	return rows[:limit], len(rows) > limit


def add_limit_warning(summary: list[dict], limit: int, truncated: bool) -> None:
	"""Make report truncation visible instead of presenting a partial aggregate as complete."""
	if truncated:
		summary.append(
			{
				"label": _("Partial Results (limit {0})").format(limit),
				"value": limit,
				"indicator": "orange",
			}
		)


def movement_filters(start: date | None, end: date | None) -> dict:
	"""Motion Event filters for whole days of site time, without cancelled originals."""
	filters = dict(NOT_CANCELLED)
	if start and end:
		filters["detected_at"] = ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]
	elif start:
		filters["detected_at"] = [">=", f"{start} 00:00:00"]
	elif end:
		filters["detected_at"] = ["<=", f"{end} 23:59:59"]
	return filters
