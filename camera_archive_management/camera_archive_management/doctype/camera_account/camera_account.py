from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document


class CameraAccount(Document):
	def validate(self) -> None:
		self.account_name = (self.account_name or "").strip()
		if not self.account_name:
			frappe.throw(_("Account Name is required."), frappe.ValidationError)
