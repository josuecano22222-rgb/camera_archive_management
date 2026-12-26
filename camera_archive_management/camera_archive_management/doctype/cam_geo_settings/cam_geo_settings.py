from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document


class CAMGeoSettings(Document):
	def validate(self) -> None:
		if self.nearby_camera_radius is not None and not 0 <= int(self.nearby_camera_radius) <= 100_000:
			frappe.throw(
				_("Nearby-camera radius must be between 0 and 100000 meters."), frappe.ValidationError
			)
