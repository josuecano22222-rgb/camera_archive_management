"""Write down what the app has stored on a site, to compare it before and after an upgrade or a restore.

	cd sites && ../env/bin/python site_state.py write SITE state.json
	python3 site_state.py compare before.json after.json

Works on Frappe v15 and v16, on MariaDB and on PostgreSQL. It only reads the fields listed below, none
of which holds a credential. File records are left out, because an upgrade moves photos to a private
file with a new record.
"""

from __future__ import annotations

import hashlib
import json
import sys

FIELDS = {
	"CAM Vehicle": ["vehicle_name", "vehicle_number", "vehicle_type", "status"],
	"Camera": ["camera_name", "camera_type", "status", "area", "latitude", "longitude", "address"],
	"Camera Area": ["area_name", "parent_camera_area", "is_group"],
	"Camera Nearby Camera": ["parent", "camera"],
	"Camera Type": ["type_name", "is_active"],
	"Geo Admin Area": ["dataset", "code", "label", "level", "parent_area"],
	"Geo Boundary": ["dataset", "boundary_code", "label", "level", "west", "south", "east", "north"],
	"Geo Boundary Geometry": ["parent", "geometry_role", "geojson"],
	"Geo Dataset": ["dataset_id", "label", "version", "import_status"],
	"Geo Gazetteer Place": ["dataset", "place_code", "place_name", "latitude", "longitude"],
	"Motion Event": [
		"docstatus",
		"camera",
		"vehicle",
		"motion_type",
		"detected_at",
		"latitude_snapshot",
		"longitude_snapshot",
		"address_snapshot",
	],
	"Motion Event Nearby Camera": ["parent", "camera", "distance_m"],
	"Vehicle Type": ["type_name", "is_active"],
}


def _areas(frappe):
	if frappe.db.exists("DocType", "Camera Area"):
		return frappe.get_all("Camera Area", fields=["name", *FIELDS["Camera Area"]], order_by=None, limit=0)
	filters = {
		"attached_to_doctype": "CAM Geo Settings",
		"attached_to_name": "CAM Geo Settings",
		"is_private": 1,
	}
	archive = frappe.db.get_value("File", {**filters, "file_name": "camera-area-history.json"}, "name")
	if not archive:
		archive = frappe.db.get_value(
			"File", {**filters, "file_name": ["like", "camera-area-history%.json"]}, "name"
		)
	if not archive:
		return []
	content = frappe.get_doc("File", archive).get_content()
	return [frappe._dict(row) for row in json.loads(content)["areas"]]


def write(site: str, path: str) -> None:
	import frappe

	frappe.init(site, sites_path=".")
	frappe.connect()
	state = {}
	for doctype, fields in FIELDS.items():
		rows = (
			_areas(frappe)
			if doctype == "Camera Area"
			else frappe.get_all(doctype, fields=["name", *fields], order_by=None, limit=0)
		)
		records = {}
		for row in rows:
			# An empty text and no text are the same in a form. Numbers can be Decimal or float.
			values = [_text(row.get(field)) for field in fields]
			records[row.name] = hashlib.sha256(json.dumps(values).encode()).hexdigest()[:16]
		state[doctype] = records
	# Both paths come from the command line of this CI helper, never from a request or a record.
	with open(path, "w", encoding="utf-8") as handle:  # nosemgrep: frappe-security-file-traversal
		json.dump(state, handle)
	print(site, frappe.db.db_type or "mariadb", {doctype: len(records) for doctype, records in state.items()})


def _text(value) -> str:
	if value is None:
		return ""
	return f"{float(value):.9g}" if isinstance(value, int | float) else str(value)


def compare(before_path: str, after_path: str) -> int:
	with (
		open(  # nosemgrep: frappe-security-file-traversal
			before_path, encoding="utf-8"
		) as before_file,
		open(after_path, encoding="utf-8") as after_file,  # nosemgrep: frappe-security-file-traversal
	):
		before, after = json.load(before_file), json.load(after_file)
	problems = []
	for doctype, records in before.items():
		found = after.get(doctype, {})
		lost = sorted(set(records) - set(found))
		new = sorted(set(found) - set(records))
		changed = sorted(name for name in records if name in found and records[name] != found[name])
		for what, names in (("lost", lost), ("new", new), ("changed", changed)):
			if names:
				problems.append(f"{doctype}: {len(names)} {what}, such as {', '.join(names[:3])}")
	counts = " ".join(f"{doctype}={len(records)}" for doctype, records in before.items())
	print(f"::notice title=Records compared::{counts}")
	for problem in problems:
		print(f"::error title=Records differ::{problem}")
	return 1 if problems else 0


if __name__ == "__main__":
	if sys.argv[1] == "write":
		write(*sys.argv[2:4])
	else:
		sys.exit(compare(*sys.argv[2:4]))
