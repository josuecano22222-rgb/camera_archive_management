"""Movement counts for the reports, calculated by the database."""

from __future__ import annotations

import frappe
from frappe.query_builder import Case
from frappe.query_builder.functions import Coalesce, Count, Max, Sum
from pypika.functions import NullIf


def movement_statistics(filters: dict, group_by: str | None = None) -> dict[str, frappe._dict]:
	"""Count the movements the user may read per ``camera``, ``vehicle`` or ``area``.

	The result has one row per group, so no event is left out however many there are. Without
	``group_by`` the totals are returned under the key ``""``. The same key collects the events
	whose camera has no area or is not readable for the user.
	"""
	event = _readable("Motion Event", ["camera", "vehicle", "motion_type", "detected_at"], filters, "event")
	query = frappe.qb.from_(event)
	if group_by == "area":
		camera = _readable("Camera", ["name", "area"], {}, "camera")
		query = query.left_join(camera).on(camera.name == event.camera)
		group = Coalesce(camera.area, "")
	elif group_by in ("camera", "vehicle"):
		group = Coalesce(event[group_by], "")
	elif group_by is None:
		group = None
	else:
		raise ValueError(f"Movements cannot be grouped by {group_by}.")

	query = query.select(
		Count("*").as_("total_events"),
		Sum(Case().when(event.motion_type == "Entry", 1).else_(0)).as_("entries"),
		Sum(Case().when(event.motion_type == "Exit", 1).else_(0)).as_("exits"),
		Count(NullIf(event.vehicle, "")).as_("identified_events"),
		Count(NullIf(event.vehicle, "")).distinct().as_("unique_vehicles"),
		Count(NullIf(event.camera, "")).distinct().as_("unique_cameras"),
		Max(event.detected_at).as_("last_event"),
	)
	if group is not None:
		query = query.select(group.as_("group_key")).groupby(group)

	statistics = {}
	for row in query.run(as_dict=True):
		# SUM is a decimal in MariaDB, and NULL when nothing matched.
		row.entries, row.exits = int(row.entries or 0), int(row.exits or 0)
		statistics[row.pop("group_key", None) or ""] = row
	return statistics


def _readable(doctype: str, fields: list[str], filters: dict, alias: str):
	"""Return a subquery with the rows of ``doctype`` that the user's permissions allow."""
	return frappe.qb.get_query(doctype, fields=fields, filters=filters, ignore_permissions=False).as_(alias)
