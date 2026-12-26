"""What the active cameras do not see: the targets of each area, and the share of its outline."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint

from camera_archive_management.utils.areas import boundary_outline
from camera_archive_management.utils.coverage import analyze, check_targets, targets_of
from camera_archive_management.utils.reporting import add_limit_warning, report_filters, take_limited_rows

# Each area is measured once an hour at most, but the first time costs up to a second.
MAX_AREAS = 50


def execute(filters=None):
	filters = frappe._dict(filters or {})
	boundary = filters.pop("boundary", None) or filters.get("camera_area")
	filters.pop("camera_area", None)
	filters = report_filters(filters)
	demo = bool(cint(filters.get("include_demo")))
	from camera_archive_management.geo import siraj

	siraj.require_camera_reader()
	if boundary:
		from camera_archive_management.utils.database import stored_name

		boundary = stored_name("Admin Boundary", boundary)
	if boundary:
		wanted = [boundary] if frappe.db.exists("Admin Boundary", boundary) else []
	else:
		wanted = frappe.get_all(
			"Admin Boundary Geom",
			filters={"parenttype": "Admin Boundary", "precision": "full"},
			pluck="parent",
			order_by="parent asc",
			limit=0,
		)
		wanted = list(dict.fromkeys(wanted))
	areas, truncated = take_limited_rows(wanted, MAX_AREAS)

	rows, chart = [], []
	targets_seen = targets_known = 0
	for area in areas:
		outline = boundary_outline(area)
		if outline:
			try:
				result = analyze(outline, include_demo=demo)
			except ValueError as exc:
				rows.append({"area": area, "item": _("Whole area"), "result": _(str(exc)), "gap": 1})
			else:
				chart.append((area, result["covered_pct"]))
				rows.append(
					{
						"area": area,
						"item": _("Whole area"),
						"result": _("Measured roughly") if result["coarse"] else _("Measured"),
						"covered_pct": result["covered_pct"],
						"overlap_pct": result["overlap_pct"],
						"uncovered_m2": result["uncovered_m2"],
						"seen_by": len(result["cameras"]),
						"gap": int(result["covered_pct"] < 100),
					}
				)
		for target in check_targets(targets_of(boundary=area), include_demo=demo):
			state = target["state"]
			targets_known += state != "no_position"
			targets_seen += state == "seen"
			rows.append(
				{
					"area": area,
					"item": " ".join(
						part for part in (_(target["target_type"]), target["description"]) if part
					),
					"priority": _(target["priority"]) if target["priority"] else "",
					"result": {
						"seen": _("Covered"),
						"gap": _("Not covered"),
						"no_position": _("No position"),
					}[state],
					"seen_by": len(target["seen_by"]),
					"gap": int(state != "seen"),
				}
			)
	if cint(filters.get("only_gaps")):
		rows = [row for row in rows if row["gap"]]

	columns = [
		{
			"fieldname": "area",
			"label": _("Siraj Boundary"),
			"fieldtype": "Link",
			"options": "Admin Boundary",
			"width": 200,
		},
		{"fieldname": "item", "label": _("Checked"), "fieldtype": "Data", "width": 220},
		{"fieldname": "priority", "label": _("Priority"), "fieldtype": "Data", "width": 100},
		{"fieldname": "result", "label": _("Result"), "fieldtype": "Data", "width": 160},
		{"fieldname": "covered_pct", "label": _("Covered %"), "fieldtype": "Percent", "width": 110},
		{
			"fieldname": "overlap_pct",
			"label": _("Seen by Two or More %"),
			"fieldtype": "Percent",
			"width": 170,
		},
		{"fieldname": "uncovered_m2", "label": _("Not Covered (m²)"), "fieldtype": "Float", "width": 140},
		{"fieldname": "seen_by", "label": _("Cameras"), "fieldtype": "Int", "width": 90},
	]
	missed = targets_known - targets_seen
	summary = [
		{"label": _("Boundaries"), "value": len(areas), "indicator": "blue"},
		{"label": _("Targets Covered"), "value": targets_seen, "indicator": "green"},
		{"label": _("Targets Not Covered"), "value": missed, "indicator": "red" if missed else "green"},
	]
	add_limit_warning(summary, MAX_AREAS, truncated)
	chart.sort(key=lambda row: row[1])
	picture = {
		"data": {
			"labels": [area for area, _share in chart[:15]],
			"datasets": [{"name": _("Covered %"), "values": [share for _area, share in chart[:15]]}],
		},
		"type": "bar",
		"colors": ["#0f766e"],
	}
	# The numbers come from drawn shapes. Say so where people read them.
	message = _("Walls, trees and light are not known. Check a view on the spot.")
	return columns, rows, message, picture if chart else None, summary
