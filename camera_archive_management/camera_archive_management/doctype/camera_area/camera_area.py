from __future__ import annotations

import json

import frappe
from frappe import _

from camera_archive_management.geo.fov import drawn_polygon
from camera_archive_management.utils.area_tree import AreaTree
from camera_archive_management.utils.camera_fov import validate_targets


class CameraArea(AreaTree):
	def validate(self) -> None:
		if self.parent_camera_area == self.name:
			frappe.throw(_("A Camera Area cannot be its own parent."), frappe.ValidationError)
		if self.parent_camera_area:
			parent = frappe.db.get_value("Camera Area", self.parent_camera_area, "is_group")
			if parent is None:
				frappe.throw(_("Parent Camera Area does not exist."), frappe.ValidationError)
			if not parent:
				frappe.throw(_("Parent Camera Area must be a group."), frappe.ValidationError)
		if self.area_geometry:
			try:
				self.area_geometry = json.dumps(drawn_polygon(self.area_geometry), separators=(",", ":"))
			except ValueError as exc:
				frappe.throw(_(str(exc)), frappe.ValidationError, title=_("Area Outline"))
		validate_targets(self)
