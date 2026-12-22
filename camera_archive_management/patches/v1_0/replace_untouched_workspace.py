"""Replace the workspace layout of version 1.x, unless somebody has edited it.

Version 1.x shipped the layout without dates, so its record got the time of the installation. Frappe
does not import a file that is older than the record, and kept the old layout with its hidden charts.
"""

from __future__ import annotations

import frappe
from frappe.modules.import_file import import_file_by_path

from camera_archive_management.setup.dashboard import workspace_file


def execute() -> None:
	dates = frappe.db.get_value(
		"Workspace", "Camera Archive Management", ["creation", "modified"], as_dict=True
	)
	# An edit changes the second date only. The files of 2.x have two different dates of their own.
	if dates and dates.creation == dates.modified:
		import_file_by_path(str(workspace_file()), force=True)
