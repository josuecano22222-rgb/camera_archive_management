"""Record who took archive data out of the system, or opened a sensitive case."""

from __future__ import annotations

import hashlib
import json

import frappe
from frappe.utils import now_datetime

VIEW_INTERVAL_SECONDS = 3600


def log_access(
	action: str,
	what: str,
	*,
	reference: tuple[str, str] | None = None,
	file_name: str | None = None,
	content: bytes | None = None,
	record_count: int = 0,
	details: dict | None = None,
) -> str:
	"""Add one entry. A download request is a GET, which Frappe rolls back, so ask it to commit."""
	entry = frappe.get_doc(
		{
			"doctype": "CAM Export Log",
			"user": frappe.session.user,
			"action": action,
			"logged_at": now_datetime(),
			"what": what[:140],
			"reference_doctype": reference[0] if reference else None,
			"reference_name": reference[1] if reference else None,
			"file_name": (file_name or "")[:140] or None,
			"record_count": record_count,
			"sha256": hashlib.sha256(content).hexdigest() if content is not None else None,
			"details": json.dumps(details or {}, ensure_ascii=False, indent=1, default=str, sort_keys=True),
		}
	)
	entry.flags.ignore_links = True
	entry.insert(ignore_permissions=True)
	frappe.local.flags.commit = True
	return entry.name


def log_view_once(what: str, reference: tuple[str, str]) -> None:
	"""Log that a user opened a record, at most once an hour for the same record."""
	from camera_archive_management.utils.database import in_read_only_mode

	if in_read_only_mode() or not getattr(frappe.local, "request", None):
		return
	key = f"cam_view_logged:{frappe.session.user}:{reference[0]}:{reference[1]}"
	if frappe.cache.get_value(key):
		return
	log_access("View", what, reference=reference)
	frappe.cache.set_value(key, 1, expires_in_sec=VIEW_INTERVAL_SECONDS)


def send_download(content: bytes, file_name: str) -> None:
	frappe.local.response.filename = file_name
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "attachment"
