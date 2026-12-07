from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document


class CameraNearbyCamera(Document):
	def validate(self) -> None:
		if self.parent and self.camera == self.parent:
			frappe.throw(_("A Camera cannot be listed as its own nearby camera."), frappe.ValidationError)
