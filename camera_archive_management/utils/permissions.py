"""Record-level access to motion events."""

from __future__ import annotations

import frappe
from frappe.desk.reportview import build_match_conditions


def _has_camera_limits(user: str) -> bool:
	"""Whether some cameras are hidden from this user, by a User Permission for example."""
	# A role can see events but no cameras. Then only the permissions on Motion Event apply.
	return frappe.has_permission("Camera", "read", user=user) and bool(
		build_match_conditions("Camera", user=user)
	)


def motion_event_query_conditions(user: str | None = None, doctype: str | None = None):
	"""Limit lists of events to the cameras that the user may read.

	An event links to its camera, but not to the area, country or account of that camera. A User
	Permission on one of those hides the camera, and would still show what the camera recorded.

	The condition is a query and no SQL text. Frappe changes numbers in SQL text for PostgreSQL, even
	inside a name such as "Site =10".
	"""
	user = user or frappe.session.user
	if not _has_camera_limits(user):
		return None
	readable = frappe.qb.get_query("Camera", fields=["name"], ignore_permissions=False, user=user)
	return frappe.qb.DocType("Motion Event").camera.isin(readable)


def has_motion_event_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	"""Apply the same limit to one event. Frappe uses this hook to refuse access, never to grant it."""
	user = user or frappe.session.user
	if not doc.get("camera") or not _has_camera_limits(user):
		return True
	return bool(frappe.get_list("Camera", filters={"name": doc.camera}, limit=1, user=user))
