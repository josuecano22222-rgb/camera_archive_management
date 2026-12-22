from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from camera_archive_management.camera_archive_management.doctype.location_naming import (
	set_human_location_name,
)
from camera_archive_management.utils.database import find_same


class CAMCity(Document):
	def autoname(self) -> None:
		parent = None
		if self.governorate:
			parent = frappe.db.get_value(
				"CAM Governorate", self.governorate, ["governorate_name", "country"], as_dict=True
			)
		set_human_location_name(
			self,
			"city_name",
			[parent.governorate_name, parent.country] if parent else [],
		)

	def validate(self) -> None:
		self.city_name = (self.city_name or "").strip()
		self.code = (self.code or "").strip() or None
		if not self.city_name or not self.governorate:
			frappe.throw(_("City name and Governorate are required."), frappe.ValidationError)
		parent = frappe.db.get_value(
			"CAM Governorate", self.governorate, ["country", "is_active"], as_dict=True
		)
		if not parent:
			frappe.throw(_("Select a valid Governorate for this City."), frappe.ValidationError)
		if not parent.is_active:
			frappe.throw(_("A City must belong to an active Governorate."), frappe.ValidationError)
		self.country = parent.country
		if not self.is_new():
			previous = self.get_doc_before_save()
			if (
				previous
				and previous.governorate != self.governorate
				and (
					frappe.db.exists("CAM Street", {"city": self.name})
					or frappe.db.exists("Camera", {"city": self.name})
				)
			):
				frappe.throw(
					_("A City with linked streets or cameras cannot be moved to another Governorate."),
					frappe.ValidationError,
				)
			if (
				previous
				and previous.is_active
				and not self.is_active
				and (
					frappe.db.exists("CAM Street", {"city": self.name, "is_active": 1})
					or frappe.db.exists("Camera", {"city": self.name})
				)
			):
				frappe.throw(
					_("A City with active streets or linked cameras cannot be deactivated."),
					frappe.ValidationError,
				)
		if find_same(
			"CAM City", {"city_name": self.city_name}, {"governorate": self.governorate}, other_than=self.name
		):
			frappe.throw(
				_("This City already exists in the selected Governorate."), frappe.DuplicateEntryError
			)
