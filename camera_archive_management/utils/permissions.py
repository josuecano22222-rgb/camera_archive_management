"""Record-level access to motion events and incident cases, and the legal hold."""

from __future__ import annotations

import frappe
from frappe import _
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


def _unreadable_exhibits(user: str):
	"""Cases that hold an exhibit of a camera that this user may not read."""
	readable = frappe.qb.get_query("Camera", fields=["name"], ignore_permissions=False, user=user)
	exhibit = frappe.qb.DocType("Case Event Link")
	return (
		frappe.qb.from_(exhibit)
		.select(exhibit.parent)
		.where((exhibit.parenttype == "Camera Incident Case") & exhibit.camera.isnotnull())
		.where((exhibit.camera != "") & exhibit.camera.notin(readable))
	)


def case_query_conditions(user: str | None = None, doctype: str | None = None):
	"""A case shows what its cameras recorded, so it needs access to every one of them."""
	user = user or frappe.session.user
	if not _has_camera_limits(user):
		return None
	return frappe.qb.DocType("Camera Incident Case").name.notin(_unreadable_exhibits(user))


def has_case_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if not _has_camera_limits(user):
		return True
	cameras = {row.camera for row in doc.get("exhibits") or [] if row.camera}
	if not cameras:
		return True
	readable = frappe.get_list(
		"Camera", filters={"name": ["in", sorted(cameras)]}, pluck="name", limit=0, user=user
	)
	return cameras <= set(readable)


def file_query_conditions(user: str | None = None, doctype: str | None = None):
	"""Leave out files of events and cases that this user may not read.

	Frappe limits the list of files by User Permissions on the DocType they are attached to. Events and
	cases are limited through their cameras, so the list would show the names of their files. The hook
	of Frappe on File still applies; both conditions must hold.
	"""
	user = user or frappe.session.user
	if not _has_camera_limits(user):
		return None
	file = frappe.qb.DocType("File")
	event = frappe.qb.DocType("Motion Event")
	readable = frappe.qb.get_query("Camera", fields=["name"], ignore_permissions=False, user=user)
	hidden_events = (
		frappe.qb.from_(event)
		.select(event.name)
		.where(event.camera.isnotnull() & (event.camera != "") & event.camera.notin(readable))
	)
	return (
		file.attached_to_doctype.isnull()
		| file.attached_to_doctype.notin(["Motion Event", "Camera Incident Case"])
		| file.attached_to_name.isnull()
		| ((file.attached_to_doctype == "Motion Event") & file.attached_to_name.notin(hidden_events))
		| (
			(file.attached_to_doctype == "Camera Incident Case")
			& file.attached_to_name.notin(_unreadable_exhibits(user))
		)
	)


def has_map_view_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	"""A saved map view belongs to one person."""
	user = user or frappe.session.user
	return doc.is_new() or doc.owner == user or user == "Administrator"


# --- legal hold -----------------------------------------------------------------------------------


def holding_case(doctype: str, name: str | None) -> str | None:
	"""Return a case on legal hold that lists this Motion Event or Camera, or this case itself."""
	if name and doctype == "Camera Incident Case":
		return name if frappe.db.get_value(doctype, name, "legal_hold") else None
	if not name or doctype not in ("Motion Event", "Camera"):
		return None
	exhibit, case = frappe.qb.DocType("Case Event Link"), frappe.qb.DocType("Camera Incident Case")
	column = exhibit.motion_event if doctype == "Motion Event" else exhibit.camera
	rows = (
		frappe.qb.from_(exhibit)
		.join(case)
		.on(case.name == exhibit.parent)
		.select(case.name)
		.where((column == name) & (exhibit.parenttype == "Camera Incident Case") & (case.legal_hold == 1))
		.limit(1)
		.run()
	)
	return rows[0][0] if rows else None


def refuse_if_held(doc, method: str | None = None) -> None:
	"""Refuse to delete or cancel a record that a legal hold keeps. Hook for events, cameras and files."""
	target = (doc.doctype, doc.name)
	if doc.doctype == "File":
		target = (doc.attached_to_doctype, doc.attached_to_name)
		if None in target:
			return
		if doc.content_hash and frappe.db.exists(
			"File",
			{
				"attached_to_doctype": target[0],
				"attached_to_name": target[1],
				"content_hash": doc.content_hash,
				"name": ["!=", doc.name],
			},
		):
			return  # The same content stays attached, as when a public photo becomes a private one.
	_refuse_held(*target)


def _refuse_held(doctype: str, name: str | None) -> None:
	case = holding_case(doctype, name)
	if case:
		frappe.throw(
			_("Case {0} is on legal hold and lists this record, so it must be kept.").format(case),
			frappe.ValidationError,
			title=_("Legal Hold"),
		)


def refuse_merge_if_held(doc, method: str | None, old: str, new: str, merge: bool = False) -> None:
	"""Refuse to merge a held record into another one. Hook for ``before_rename``.

	A merge first points every link at the other record and then deletes this one, so the check on
	deletion would no longer find the case.
	"""
	if merge:
		_refuse_held(doc.doctype, old)


# What a person recorded. A submitted event cannot change; a held draft must not either.
RECORDED_FIELDS = (
	"camera",
	"detected_at",
	"motion_type",
	"vehicle",
	"vehicle_color",
	"person_count",
	"subject_description",
	"confidence",
	"reference_no",
	"evidence_file",
	"notes",
)


def refuse_to_rewrite_if_held(doc, method: str | None = None) -> None:
	"""Keep what a held draft event says. Submitting it stays possible."""
	before = doc.get_doc_before_save()
	# The desk sends an empty text where the database holds nothing.
	if before and any(
		doc.has_value_changed(field) and (before.get(field) or doc.get(field)) for field in RECORDED_FIELDS
	):
		_refuse_held(doc.doctype, doc.name)


def refuse_direct_change(doc) -> None:
	"""Refuse to save or delete a table row on its own.

	The API of Frappe can write one row without its parent. Then the parent never checks the row: not the
	legal hold, not the access to the linked record, not the limits of its values. Saving the parent does
	not call ``validate`` of its rows.
	"""
	frappe.throw(
		_("Change this row in its {0}.").format(_(doc.parenttype or "Document")), frappe.PermissionError
	)


def refuse_to_detach_if_held(doc, method: str | None = None) -> None:
	"""Refuse to move a held file to another record, or to point it at other content.

	Otherwise two steps would get around the hold: detach the file, then delete it.
	"""
	before = doc.get_doc_before_save()
	if not before or frappe.flags.in_patch or frappe.flags.in_migrate:
		return
	if any(
		(before.get(field) or "") != (doc.get(field) or "")
		for field in ("attached_to_doctype", "attached_to_name", "file_url", "content_hash")
	):
		refuse_if_held(before)
