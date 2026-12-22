from __future__ import annotations

import frappe
from frappe import _

from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.utils.area_tree import AreaTree
from camera_archive_management.utils.database import find_same


class GeoAdminArea(AreaTree):
	def validate(self) -> None:
		self.code = (self.code or "").strip()
		self.label = (self.label or "").strip()
		if not self.code or len(self.code) > 140 or not self.label:
			frappe.throw(_("Administrative area code and label are required."), frappe.ValidationError)
		if self.parent_area == self.name:
			frappe.throw(_("An administrative area cannot be its own parent."), frappe.ValidationError)
		if self.parent_area:
			parent = frappe.db.get_value(
				"Geo Admin Area", self.parent_area, ["dataset", "is_group"], as_dict=True
			)
			if not parent or parent.dataset != self.dataset:
				frappe.throw(
					_("Parent administrative area must belong to the same dataset."), frappe.ValidationError
				)
			if not parent.is_group:
				frappe.throw(_("Parent administrative area must be a group."), frappe.ValidationError)
		try:
			validate_pair(self.latitude, self.longitude)
		except ValueError as exc:
			frappe.throw(str(exc), frappe.ValidationError)

		if find_same("Geo Admin Area", {"code": self.code}, {"dataset": self.dataset}, other_than=self.name):
			frappe.throw(_("This area code already exists within the dataset."), frappe.DuplicateEntryError)
