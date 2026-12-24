from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

MAX_STATE_BYTES = 20_000
MAX_VIEWS_PER_USER = 50


class CAMMapView(Document):
	def validate(self) -> None:
		self.view_name = (self.view_name or "").strip()
		if not self.view_name:
			frappe.throw(_("Give the view a name."), frappe.ValidationError)
		try:
			state = json.loads(self.view_state or "")
		except ValueError:
			state = None
		if not isinstance(state, dict) or len(self.view_state) > MAX_STATE_BYTES:
			frappe.throw(_("The saved map view is not valid."), frappe.ValidationError)
		others = frappe.get_all(
			"CAM Map View",
			filters={"owner": self.owner, "name": ["!=", self.name or ""]},
			fields=["name", "view_name"],
			limit=0,
		)
		if self.is_new() and len(others) >= MAX_VIEWS_PER_USER:
			frappe.throw(
				_("You can save at most {0} map views.").format(MAX_VIEWS_PER_USER), frappe.ValidationError
			)
		if any(row.view_name.casefold() == self.view_name.casefold() for row in others):
			frappe.throw(_("You already have a map view with this name."), frappe.ValidationError)

	def on_update(self) -> None:
		if cint(self.is_default):
			table = frappe.qb.DocType("CAM Map View")
			(
				frappe.qb.update(table)
				.set(table.is_default, 0)
				.where((table.owner == self.owner) & (table.name != self.name) & (table.is_default == 1))
			).run()
