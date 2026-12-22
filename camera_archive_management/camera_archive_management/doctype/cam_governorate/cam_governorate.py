from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from camera_archive_management.camera_archive_management.doctype.location_naming import (
	set_human_location_name,
)
from camera_archive_management.utils.database import find_same


class CAMGovernorate(Document):
	def autoname(self) -> None:
		set_human_location_name(self, "governorate_name", [self.country])

	def validate(self) -> None:
		self.governorate_name = (self.governorate_name or "").strip()
		self.code = (self.code or "").strip() or None
		if not self.governorate_name or not self.country:
			frappe.throw(_("Governorate name and country are required."), frappe.ValidationError)
		if not self.is_new():
			previous = self.get_doc_before_save()
			if (
				previous
				and previous.country != self.country
				and (
					frappe.db.exists("CAM City", {"governorate": self.name})
					or frappe.db.exists("Camera", {"province": self.name})
				)
			):
				frappe.throw(
					_("A Governorate with linked cities or cameras cannot be moved to another country."),
					frappe.ValidationError,
				)
			if (
				previous
				and previous.is_active
				and not self.is_active
				and (
					frappe.db.exists("CAM City", {"governorate": self.name, "is_active": 1})
					or frappe.db.exists("Camera", {"province": self.name})
				)
			):
				frappe.throw(
					_("A Governorate with active cities or linked cameras cannot be deactivated."),
					frappe.ValidationError,
				)
		if find_same(
			"CAM Governorate",
			{"governorate_name": self.governorate_name},
			{"country": self.country},
			other_than=self.name,
		):
			frappe.throw(
				_("This Governorate already exists in the selected country."), frappe.DuplicateEntryError
			)
