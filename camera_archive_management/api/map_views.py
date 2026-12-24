"""Saved map views. Each view belongs to the person who saved it."""

from __future__ import annotations

import json

import frappe
from frappe import _

from camera_archive_management.utils.audit import log_access
from camera_archive_management.utils.camera_filters import as_flag


@frappe.whitelist(methods=["GET"])
def list_views() -> list[dict]:
	frappe.has_permission("CAM Map View", "read", throw=True)
	rows = frappe.get_all(
		"CAM Map View",
		filters={"owner": frappe.session.user},
		fields=["name", "view_name", "is_default", "view_state"],
		order_by="view_name asc",
		limit=0,
	)
	for row in rows:
		row.view_state = json.loads(row.view_state)
	return rows


@frappe.whitelist(methods=["POST"])
def save_view(view_name: str, view_state: str | dict, is_default: int | str | bool = 0) -> dict:
	"""Add a view, or replace the user's view with the same name."""
	view_name = (view_name or "").strip()
	mine = {
		row.view_name.casefold(): row.name
		for row in frappe.get_all(
			"CAM Map View", filters={"owner": frappe.session.user}, fields=["name", "view_name"], limit=0
		)
	}
	name = mine.get(view_name.casefold())
	doc = frappe.get_doc("CAM Map View", name) if name else frappe.new_doc("CAM Map View")
	doc.update(
		{
			"view_name": view_name,
			"view_state": view_state if isinstance(view_state, str) else json.dumps(view_state),
			"is_default": int(as_flag(is_default, "is_default")),
		}
	)
	doc.save()
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def delete_view(name: str) -> None:
	doc = frappe.get_doc("CAM Map View", name)
	doc.check_permission("delete")
	doc.delete()


@frappe.whitelist(methods=["POST"])
def log_map_export(file_format: str, sha256: str | None = None, details: str | dict | None = None) -> None:
	"""Record that the browser made a picture or print of the map."""
	if not frappe.has_permission("Camera", "read"):
		frappe.throw(_("Sign in with Camera read permission to use the map."), frappe.PermissionError)
	if file_format not in ("PNG", "Print"):
		frappe.throw(_("Unknown file format."), frappe.ValidationError)
	details = frappe.parse_json(details) if details else {}
	if not isinstance(details, dict) or len(json.dumps(details)) > 5000:
		frappe.throw(_("The export details are not valid."), frappe.ValidationError)
	log_access(
		"Export",
		_("Map ({0})").format(file_format),
		details={**details, "browser_sha256": (sha256 or "")[:64]},
	)
