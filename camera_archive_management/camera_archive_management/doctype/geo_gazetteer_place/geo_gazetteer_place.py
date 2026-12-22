from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.utils.database import find_same


class GeoGazetteerPlace(Document):
	def validate(self) -> None:
		self.place_code = (self.place_code or "").strip()
		self.place_name = (self.place_name or "").strip()
		if not self.place_code or not self.place_name:
			frappe.throw(_("Gazetteer place code and name are required."), frappe.ValidationError)
		if find_same(
			"Geo Gazetteer Place",
			{"place_code": self.place_code},
			{"dataset": self.dataset},
			other_than=self.name,
		):
			frappe.throw(
				_("Gazetteer place code already exists in this dataset."), frappe.DuplicateEntryError
			)
		try:
			latitude, longitude = validate_pair(self.latitude, self.longitude)
		except ValueError as exc:
			frappe.throw(str(exc), frappe.ValidationError)
		if latitude is None or longitude is None:
			frappe.throw(_("Gazetteer place requires latitude and longitude."), frappe.ValidationError)
		if self.admin_area:
			linked_dataset = frappe.db.get_value("Geo Admin Area", self.admin_area, "dataset")
			if linked_dataset != self.dataset:
				frappe.throw(
					_("Gazetteer admin area must belong to the same dataset."), frappe.ValidationError
				)
