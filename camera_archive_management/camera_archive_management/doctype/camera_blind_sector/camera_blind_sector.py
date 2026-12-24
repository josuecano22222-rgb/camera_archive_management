from __future__ import annotations

from frappe.model.document import Document

from camera_archive_management.utils.permissions import refuse_direct_change


class CameraBlindSector(Document):
	def validate(self) -> None:
		refuse_direct_change(self)

	def on_trash(self) -> None:
		refuse_direct_change(self)
