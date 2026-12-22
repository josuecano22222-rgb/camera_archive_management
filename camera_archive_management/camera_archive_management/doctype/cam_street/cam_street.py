from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from camera_archive_management.camera_archive_management.doctype.location_naming import (
	set_human_location_name,
)
from camera_archive_management.utils.database import find_same


class CAMStreet(Document):
	def autoname(self) -> None:
		context = []
		if self.city:
			city = frappe.db.get_value(
				"CAM City", self.city, ["city_name", "governorate", "country"], as_dict=True
			)
			if city:
				governorate_name = frappe.db.get_value(
					"CAM Governorate", city.governorate, "governorate_name"
				)
				context = [city.city_name, governorate_name, city.country]
		set_human_location_name(self, "street_name", context)

	def validate(self) -> None:
		self.street_name = (self.street_name or "").strip()
		self.code = (self.code or "").strip() or None
		if not self.street_name or not self.city:
			frappe.throw(_("Street name and City are required."), frappe.ValidationError)
		parent = frappe.db.get_value(
			"CAM City", self.city, ["country", "governorate", "is_active"], as_dict=True
		)
		if not parent:
			frappe.throw(_("Select a valid City for this Street."), frappe.ValidationError)
		if not parent.is_active:
			frappe.throw(_("A Street must belong to an active City."), frappe.ValidationError)
		self.country = parent.country
		self.governorate = parent.governorate
		if not self.is_new():
			previous = self.get_doc_before_save()
			if previous and previous.city != self.city and frappe.db.exists("Camera", {"street": self.name}):
				frappe.throw(
					_(
						"A Street assigned to cameras cannot be moved to another City; create a new Street instead."
					),
					frappe.ValidationError,
				)
			if (
				previous
				and previous.is_active
				and not self.is_active
				and frappe.db.exists("Camera", {"street": self.name})
			):
				frappe.throw(_("A Street assigned to cameras cannot be deactivated."), frappe.ValidationError)
		if find_same(
			"CAM Street", {"street_name": self.street_name}, {"city": self.city}, other_than=self.name
		):
			frappe.throw(_("This Street already exists in the selected City."), frappe.DuplicateEntryError)
