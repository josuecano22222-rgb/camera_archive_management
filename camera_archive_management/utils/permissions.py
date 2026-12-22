"""Record-level access to motion events."""

from __future__ import annotations

import frappe
from frappe.desk.reportview import build_match_conditions


def _camera_limits(user: str) -> str:
	"""Return SQL conditions for the cameras that this user may read, or nothing without limits."""
	if not frappe.has_permission("Camera", "read", user=user):
		# A role that sees events but no cameras. Only the permissions on Motion Event apply to it.
		return ""
	return build_match_conditions("Camera", user=user)


def motion_event_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Limit lists of events to the cameras that the user may read.

	An event links to its camera, but not to the area, country or account of that camera. A User
	Permission on one of those hides the camera, and would still show what the camera recorded.
	"""
	limits = _camera_limits(user or frappe.session.user)
	if not limits:
		return ""
	return f"`tabMotion Event`.`camera` in (select `tabCamera`.`name` from `tabCamera` where {limits})"


def has_motion_event_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	"""Apply the same limit to one event. Frappe uses this hook to refuse access, never to grant it."""
	user = user or frappe.session.user
	if not doc.get("camera") or not _camera_limits(user):
		return True
	return bool(frappe.get_list("Camera", filters={"name": doc.camera}, limit=1, user=user))
