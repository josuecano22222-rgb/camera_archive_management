from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document


class CAMExportLog(Document):
	"""One line of the audit trail. The app writes it; nobody changes or deletes it from the desk."""

	def validate(self) -> None:
		if not self.is_new():
			frappe.throw(_("The export log cannot be changed."), frappe.PermissionError)

	def on_trash(self) -> None:
		frappe.throw(_("The export log cannot be changed."), frappe.PermissionError)


def on_doctype_update() -> None:
	frappe.db.add_index("CAM Export Log", ["reference_doctype", "reference_name"])
