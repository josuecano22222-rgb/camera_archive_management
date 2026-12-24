from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_datetime

from camera_archive_management.utils.audit import log_view_once

HOLD_ROLES = {"CAM Archive Manager", "System Manager"}
MAX_EXHIBITS = 500


class CameraIncidentCase(Document):
	def onload(self) -> None:
		if cint(self.legal_hold) or self.severity == "Critical":
			log_view_once(self.title, (self.doctype, self.name))

	def validate(self) -> None:
		if self.date_from and self.date_to and get_datetime(self.date_from) > get_datetime(self.date_to):
			frappe.throw(_("The case ends before it starts."), frappe.ValidationError)
		before = self.get_doc_before_save()
		self._protect(before)
		self._fill_exhibits(before)
		if cint(self.is_archived) and self.status != "Closed":
			frappe.throw(_("Close the case before you archive it."), frappe.ValidationError)

	def _protect(self, before) -> None:
		held = bool(before and cint(before.legal_hold))
		if held != bool(cint(self.legal_hold)) and not HOLD_ROLES & set(frappe.get_roles()):
			frappe.throw(_("Only an Archive Manager can place or lift a legal hold."), frappe.PermissionError)
		if cint(self.legal_hold) and not (self.legal_hold_reason or "").strip():
			frappe.throw(_("Give the reason for the legal hold."), frappe.ValidationError)
		if not before:
			return
		if cint(before.is_archived) and cint(self.is_archived):
			frappe.throw(
				_("This case is archived. Take it out of the archive before you change it."),
				frappe.ValidationError,
			)
		if held and cint(self.legal_hold):
			kept = {(row.motion_event or "", row.camera or "") for row in self.exhibits}
			if any((row.motion_event or "", row.camera or "") not in kept for row in before.exhibits):
				frappe.throw(
					_("This case is on legal hold, so its exhibits cannot be removed."),
					frappe.ValidationError,
				)

	def _fill_exhibits(self, before) -> None:
		if len(self.exhibits) > MAX_EXHIBITS:
			frappe.throw(
				_("A case can hold at most {0} exhibits.").format(MAX_EXHIBITS), frappe.ValidationError
			)
		known = {(row.motion_event, row.camera) for row in before.exhibits} if before else set()
		seen, labels = set(), set()
		for row in self.exhibits:
			if not row.motion_event and not row.camera:
				frappe.throw(
					_("Row {0}: choose a motion event or a camera.").format(row.idx), frappe.ValidationError
				)
			if (row.motion_event, row.camera) not in known:
				# Linking a record must not be a way to read it.
				for doctype, name in (("Motion Event", row.motion_event), ("Camera", row.camera)):
					if name:
						frappe.get_doc(doctype, name).check_permission("read")
			if row.motion_event:
				event = frappe.db.get_value(
					"Motion Event", row.motion_event, ["camera", "detected_at", "docstatus"], as_dict=True
				)
				if (row.motion_event, row.camera) not in known and event.docstatus == 2:
					frappe.throw(
						_("Row {0}: the motion event is cancelled.").format(row.idx), frappe.ValidationError
					)
				row.camera, row.detected_at = event.camera, event.detected_at
			else:
				row.detected_at = None
			key = row.motion_event or f"camera {row.camera}"
			if key in seen:
				frappe.throw(
					_("Row {0}: this exhibit is listed twice.").format(row.idx), frappe.ValidationError
				)
			seen.add(key)
			label = (row.exhibit_label or "").strip()
			if label and label.casefold() in labels:
				frappe.throw(
					_("Row {0}: exhibit label {1} is used twice.").format(row.idx, label),
					frappe.ValidationError,
				)
			row.exhibit_label = label
			labels.add(label.casefold())
		number = 0
		for row in self.exhibits:
			while not row.exhibit_label:
				number += 1
				if f"ex-{number:03d}" not in labels:
					row.exhibit_label = f"EX-{number:03d}"
					labels.add(row.exhibit_label.casefold())

	def on_trash(self) -> None:
		if cint(self.legal_hold):
			frappe.throw(_("This case is on legal hold and cannot be deleted."), frappe.ValidationError)
