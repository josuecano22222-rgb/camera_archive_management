"""Install additive, app-owned reference catalogs without overwriting site customizations."""

from __future__ import annotations

import json
from pathlib import Path

import frappe
from frappe import _

from camera_archive_management.utils.database import find_same

_APP_ROOT = Path(__file__).parents[1]
_REFERENCE_PATH = _APP_ROOT / "data" / "core_reference_data.json"


def _seed_classifications() -> dict[str, int]:
	if not _REFERENCE_PATH.is_file():
		frappe.throw(_("The Camera Archive core reference catalog is missing."), frappe.ValidationError)
	catalog = json.loads(_REFERENCE_PATH.read_text(encoding="utf-8"))
	created = {"camera_types": 0, "vehicle_types": 0}
	for doctype, key in (("Camera Type", "camera_types"), ("Vehicle Type", "vehicle_types")):
		for row in catalog[key]:
			name = row["type_name"]
			if find_same(doctype, {"name": name}):
				continue
			doc = frappe.get_doc(
				{
					"doctype": doctype,
					"type_name": name,
					"description": row["description"],
					"is_active": 1,
				}
			)
			doc.insert(ignore_permissions=True)
			created[key] += 1
	return created


def seed_core_reference_data() -> dict[str, int]:
	"""Create only Camera classifications; Siraj owns all new geographic data."""
	return _seed_classifications()
