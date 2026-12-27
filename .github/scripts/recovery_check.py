"""Prove that a backup brings back the whole archive, and that the restored site can be used.

	cd sites
	../env/bin/python recovery_check.py seed SITE           # one of everything the app stores
	../env/bin/python recovery_check.py write SITE a.json   # every column, file and map image
	../env/bin/python recovery_check.py use SITE            # work with the restored records
	python3 recovery_check.py compare a.json b.json

Run it on test sites only: ``seed`` adds records and enables a Siraj raster layer without online fetch.
The comparison covers all tables of the app, the File records of its DocTypes with their bytes, Siraj's
private raster cache and the keys of ``site_config.json`` that the restore guide tells people to carry over.
Only checksums are written.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

MODULE = "Camera Archive Management"
TITLE = "Recovery drill"
TILE = b"\x89PNG\r\n\x1a\n" + b"recovery drill tile"
CONFIG_KEYS = ("encryption_key", "siraj_tile_servers", "camera_archive_allow_demo_data")


def digest(value: bytes | str) -> str:
	return hashlib.sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def connect(site: str):
	import frappe

	frappe.init(site, sites_path=".")
	frappe.connect()
	# A script on a throwaway site, started from the shell: there is no other user to act for.
	frappe.set_user("Administrator")  # nosemgrep: frappe-setuser
	return frappe


def seed(site: str) -> None:
	frappe = connect(site)
	from camera_archive_management.api.cases import build_case_bundle
	from camera_archive_management.utils.audit import log_access

	def make(doctype: str, **values):
		return frappe.get_doc({"doctype": doctype, **values}).insert()

	gate = {"target_type": "Gate", "description": TITLE, "latitude": "36.1918", "longitude": "44.0124"}
	country = frappe.db.exists("Country", "Netherlands") or frappe.db.get_value(
		"Country", {"code": ["in", ["NL", "nl"]]}, "name"
	)
	if not country:
		country = make("Country", country_name="Netherlands", code="nl").name
	governorate = make("CAM Governorate", governorate_name=f"{TITLE} region", country=country).name
	city = make("CAM City", city_name=f"{TITLE} city", governorate=governorate).name
	camera = make(
		"Camera",
		camera_name=TITLE,
		city=city,
		coverage_targets=[gate],
		latitude="36.1915",
		longitude="44.0120",
		fov_enabled=1,
		fov_shape="Wedge",
		bearing_deg=45,
		horizontal_fov_deg=80,
		view_range_m=60,
		blind_sectors=[{"start_bearing": 50, "end_bearing": 60, "reason": "Wall"}],
	)
	event = make(
		"Motion Event",
		camera=camera.name,
		motion_type="Entry",
		detected_at="2026-01-02 10:00:00",
		track_id="T1",
	)
	# Bytes that a text conversion would damage.
	make(
		"File",
		file_name="recovery-drill.bin",
		content=bytes(range(256)) * 8,
		is_private=1,
		attached_to_doctype="Motion Event",
		attached_to_name=event.name,
	)
	event.reload()
	event.submit()
	case = make(
		"Camera Incident Case",
		title=TITLE,
		severity="High",
		legal_hold=1,
		legal_hold_reason="قرار المحكمة",
		exhibits=[{"motion_event": event.name}, {"camera": camera.name}],
	)
	make("CAM Map View", view_name=TITLE, view_state=json.dumps({"center": [36.19, 44.01], "zoom": 15}))
	content, manifest = build_case_bundle(case.name)
	log_access(
		"Export", "Case bundle", reference=(case.doctype, case.name), content=content,
		record_count=len(manifest["files"]),
	)  # fmt: skip
	folder = Path(frappe.get_site_path("private", "siraj_tile_cache", "usgs_topo", "base", "0", "0"))
	folder.mkdir(parents=True, exist_ok=True)
	(folder / "0.png").write_bytes(TILE)
	frappe.get_doc("Geo Settings").update({"enable_usgs_topo_layer": 1, "allow_tile_fetch": 0}).save()
	# There is no request that would commit, and the backup must hold these records.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	print("seeded", camera.name, event.name, case.name)


def write(site: str, path: str) -> None:
	frappe = connect(site)
	state = {}
	doctypes = frappe.get_all("DocType", {"module": MODULE}, ["name", "issingle"], order_by="name asc")
	for doctype in doctypes:
		if doctype.issingle:
			table = frappe.qb.DocType("Singles")
			rows = (
				frappe.qb.from_(table)
				.select(table.field.as_("name"), table.value)
				.where(table.doctype == doctype.name)
				.run(as_dict=True)
			)
		else:
			table = frappe.qb.DocType(doctype.name)
			rows = frappe.qb.from_(table).select(table.star).run(as_dict=True)
		state[doctype.name] = {
			row.name: digest(json.dumps(sorted((key, _text(value)) for key, value in row.items())))
			for row in rows
		}
	files, contents = {}, {}
	for row in frappe.get_all(
		"File",
		{"attached_to_doctype": ["in", [doctype.name for doctype in doctypes]]},
		[
			"name",
			"file_name",
			"file_url",
			"is_private",
			"attached_to_doctype",
			"attached_to_name",
			"content_hash",
		],
		order_by=None,
		limit=0,
	):
		files[row.name] = digest(json.dumps(sorted((key, _text(value)) for key, value in row.items())))
		disk = Path(frappe.get_doc("File", row.name).get_full_path())
		contents[row.name] = digest(disk.read_bytes()) if disk.is_file() else "missing on disk"
	state["File records"], state["File contents"] = files, contents
	tiles = Path(frappe.get_site_path("private", "siraj_tile_cache"))
	state["Map images"] = {
		str(path.relative_to(tiles)): digest(path.read_bytes()) for path in tiles.rglob("*") if path.is_file()
	}
	state["Site configuration"] = {
		key: digest(str(frappe.conf[key])) for key in CONFIG_KEYS if frappe.conf.get(key) is not None
	}
	# Both paths come from the command line of this CI helper, never from a request or a record.
	Path(path).write_text(json.dumps(state), encoding="utf-8")
	print(site, frappe.db.db_type, {name: len(records) for name, records in state.items() if records})


def _text(value) -> str:
	if value is None:
		return ""
	return f"{float(value):.9g}" if isinstance(value, int | float) else str(value)


def compare(before_path: str, after_path: str) -> int:
	before, after = (json.loads(Path(path).read_text(encoding="utf-8")) for path in (before_path, after_path))
	problems = []
	for name in sorted({*before, *after}):
		old, new = before.get(name, {}), after.get(name, {})
		different = sorted(key for key in {*old, *new} if old.get(key) != new.get(key))
		if different:
			problems.append(f"{name}: {len(different)} differ, such as {', '.join(different[:3])}")
	for name in (
		"Camera Incident Case",
		"Camera Coverage Target",
		"CAM Export Log",
		"File contents",
		"Map images",
	):
		if not before.get(name):
			problems.append(f"{name}: nothing to compare")
	records = sum(len(rows) for rows in before.values())
	print(f"::notice title=Recovery compared::{records} records, files and images in {len(before)} groups")
	for problem in problems:
		print(f"::error title=Recovery differs::{problem}")
	return 1 if problems else 0


def use(site: str) -> int:
	"""Work with the restored records the way the pages do."""
	frappe = connect(site)
	from camera_archive_management.api import cases, fov, map, map_views, tiles

	camera = frappe.get_doc("Camera", {"camera_name": TITLE})
	case = frappe.get_doc("Camera Incident Case", {"title": TITLE})
	results = {}

	content, manifest = cases.build_case_bundle(case.name)
	archive = zipfile.ZipFile(io.BytesIO(content))
	results["case bundle matches its checksums and holds the file"] = all(
		digest(archive.read(row["path"])) == row["sha256"] for row in manifest["files"]
	) and any(archive.read(row["path"]) == bytes(range(256)) * 8 for row in manifest["files"])

	event = frappe.get_doc("Motion Event", case.exhibits[0].motion_event)
	frappe.db.savepoint("held")
	try:
		event.cancel()
		results["legal hold still refuses to cancel"] = False
	except frappe.ValidationError:
		results["legal hold still refuses to cancel"] = True
	frappe.db.rollback(save_point="held")

	results["Siraj cached map image is served"] = tiles.tile("usgs_topo", 0, 0, 0).get_data() == TILE
	results["camera is on the map"] = camera.name in {row["name"] for row in map.map_payload()["cameras"]}
	results["camera sees a point in its view"] = camera.name in json.dumps(
		fov.cameras_seeing_point(latitude="36.19165", longitude="44.01212"), default=str
	)
	results["saved map view opens"] = any(row["view_name"] == TITLE for row in map_views.list_views())
	camera.reload()
	camera.bearing_deg = 90
	camera.save()
	results["view can be edited"] = bool(camera.fov_geometry)
	next_event = frappe.copy_doc(event)
	next_event.detected_at = "2026-01-02 11:00:00"
	next_event.insert()
	results["a new event gets an unused number"] = next_event.name != event.name
	frappe.db.rollback()
	for name, passed in results.items():
		print(f"::{'notice' if passed else 'error'} title=Restored site::{name}: {'yes' if passed else 'NO'}")
	return 0 if all(results.values()) else 1


if __name__ == "__main__":
	sys.exit({"seed": seed, "write": write, "compare": compare, "use": use}[sys.argv[1]](*sys.argv[2:]))
