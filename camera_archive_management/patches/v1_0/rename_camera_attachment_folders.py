"""Name the photo folders by Camera ID instead of the camera's IP address or email.

Every Desk user can list folder names. The patch changes File rows only and can be repeated.
"""

from __future__ import annotations

import frappe

from camera_archive_management.utils.camera_attachments import rename_camera_folders


def execute() -> None:
	renamed = rename_camera_folders()
	frappe.logger("camera_archive_management.attachments").info("Renamed %s Camera folders", renamed)
