from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document


class CameraType(Document):
	def validate(self) -> None:
		self.type_name = (self.type_name or "").strip()
		if not self.type_name:
			frappe.throw(_("Camera Type name is required."), frappe.ValidationError)
