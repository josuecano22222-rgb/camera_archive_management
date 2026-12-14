"""Move Camera File rows into private, native per-Camera folders.

The patch changes File relationships and privacy using Frappe's File DocType lifecycle;
physical files remain in Frappe's flat public/private files roots. It is repeatable:
Camera attachment references are verified before any old File row is removed.
"""

from __future__ import annotations

import frappe

from camera_archive_management.utils.camera_attachments import sync_camera_attachments


def execute() -> None:
	if not frappe.db.table_exists("Camera") or not frappe.db.table_exists("File"):
		return

	cameras = frappe.get_all("Camera", pluck="name", order_by="name asc", limit=0)
	for camera_name in cameras:
		camera = frappe.get_doc("Camera", camera_name)
		sync_camera_attachments(camera)

	frappe.logger("camera_archive_management.attachments").info(
		"Organized attachments for %s Camera records", len(cameras)
	)
