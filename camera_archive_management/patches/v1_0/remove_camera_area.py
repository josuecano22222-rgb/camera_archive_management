"""Retire the operational Camera Area while preserving its data and access boundaries."""

from __future__ import annotations

import json

import frappe
from frappe import _

APP = "camera_archive_management"
OLD = "Camera Area"
ARCHIVE = "camera-area-history.json"
STEP = "Define camera-area taxonomy"
AREA_FIELDS = (
	"name",
	"area_name",
	"parent_camera_area",
	"is_group",
	"description",
	"area_geometry",
	"siraj_boundary",
	"geo_boundary",
	"default_country",
	"default_governorate",
	"default_city",
	"default_camera_type",
	"default_view_range_m",
	"is_demo_record",
	"demo_scenario",
	"creation",
	"modified",
)
TARGET_FIELDS = (
	"name",
	"parent",
	"parenttype",
	"parentfield",
	"idx",
	"target_type",
	"description",
	"priority",
	"latitude",
	"longitude",
)


def _columns(doctype):
	if not frappe.db.table_exists(doctype, cached=False):
		return set()
	# The restored database can replace a freshly created site while Frappe's table/column caches
	# still describe the old site. DESCRIBE reads the physical table and works on both databases.
	return {row[0] for row in frappe.db.describe(doctype)}


def _rows(doctype, fields):
	columns = _columns(doctype)
	if not columns:
		return []
	table = frappe.qb.DocType(doctype)
	selected = [table[field] for field in fields if field in columns]
	if not selected:
		return []
	return frappe.qb.from_(table).select(*selected).orderby(table.name).run(as_dict=True)


def _city(name):
	if not name:
		return None
	if frappe.db.exists("CAM City", name):
		return name
	matches = frappe.get_all("CAM City", filters={"city_name": name}, pluck="name", limit=2)
	return matches[0] if len(matches) == 1 else None


def _location(city):
	if not city:
		return {}
	row = frappe.db.get_value("CAM City", city, ["governorate", "country"], as_dict=True)
	return {"city": city, "province": row.governorate, "country": row.country} if row else {}


def _add_missing(doctype, name, values):
	if not name:
		return
	columns = _columns(doctype)
	values = {key: value for key, value in values.items() if key in columns and value}
	if not values:
		return
	row = frappe.db.get_value(doctype, name, list(values), as_dict=True)
	if row:
		missing = {key: value for key, value in values.items() if not row.get(key)}
		if missing:
			frappe.db.set_value(doctype, name, missing, update_modified=False)


def _boundary(area):
	if area.get("siraj_boundary") and frappe.db.exists("Admin Boundary", area.siraj_boundary):
		return area.siraj_boundary
	if area.get("geo_boundary"):
		from camera_archive_management.utils.areas import _siraj_boundary_name

		return _siraj_boundary_name(area.geo_boundary)
	return None


def _target_key(row):
	return tuple(
		str(row.get(key) or "").strip().casefold()
		for key in ("target_type", "description", "latitude", "longitude")
	)


def _transfer_targets(targets, camera):
	if not camera or not targets:
		return
	current = frappe.get_all(
		"Camera Coverage Target",
		filters={"parent": camera, "parenttype": "Camera", "parentfield": "coverage_targets"},
		fields=list(TARGET_FIELDS),
		limit=0,
	)
	seen = {_target_key(row) for row in current}
	idx = max((int(row.idx or 0) for row in current), default=0)
	for row in targets:
		if _target_key(row) in seen:
			continue
		idx += 1
		frappe.get_doc(
			{
				"doctype": "Camera Coverage Target",
				"name": frappe.generate_hash(length=10),
				"parent": camera,
				"parenttype": "Camera",
				"parentfield": "coverage_targets",
				"idx": idx,
				**{
					key: row.get(key)
					for key in ("target_type", "description", "priority", "latitude", "longitude")
				},
			}
		).db_insert()
		seen.add(_target_key(row))


def _archive_file():
	filters = {
		"attached_to_doctype": "CAM Geo Settings",
		"attached_to_name": "CAM Geo Settings",
		"is_private": 1,
	}
	exact = frappe.db.get_value("File", {**filters, "file_name": ARCHIVE}, "name")
	return exact or frappe.db.get_value(
		"File", {**filters, "file_name": ["like", "camera-area-history%.json"]}, "name"
	)


def _archive(records, targets, permissions, mappings):
	if not (records or targets or permissions):
		return
	existing = _archive_file()
	if existing:
		file = frappe.get_doc("File", existing)
		content = file.get_content()
		if not content:
			frappe.throw(
				_("The Camera Area history file is empty; no data was removed."), frappe.ValidationError
			)
		try:
			payload = json.loads(content)
			archived = {row["name"] for row in payload["areas"]}
			valid = payload["format"] == "camera-area-history" and all(
				row.name in archived for row in records
			)
		except (KeyError, TypeError, ValueError):
			valid = False
		if not valid:
			frappe.throw(
				_("Camera Area history could not be saved; no data was removed."), frappe.ValidationError
			)
		if file.get("file_name") != ARCHIVE:
			frappe.db.set_value("File", file.name, "file_name", ARCHIVE, update_modified=False)
		return
	from frappe.utils.file_manager import save_file

	payload = {
		"format": "camera-area-history",
		"version": 1,
		"areas": records,
		"coverage_targets": targets,
		"user_permissions": permissions,
		"city_mappings": mappings,
	}
	file = save_file(
		ARCHIVE,
		json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
		"CAM Geo Settings",
		"CAM Geo Settings",
		is_private=1,
	)
	if not file or not file.get("file_url"):
		frappe.throw(
			_("Camera Area history could not be saved; no data was removed."), frappe.ValidationError
		)
	# Frappe may suffix the physical filename for a collision. Keep the logical attachment name
	# stable so repeat migrations and operators can find it without guessing the suffix.
	if file.get("file_name") != ARCHIVE:
		frappe.db.set_value("File", file.name, "file_name", ARCHIVE, update_modified=False)


def _assert_references():
	for doctype, owner in (("DocField", "parent"), ("Custom Field", "dt")):
		for field in frappe.get_all(
			doctype,
			filters={
				"options": OLD,
				"fieldtype": ["in", ["Link", "Table", "Table MultiSelect", "Dynamic Link"]],
			},
			fields=[owner, "fieldname"],
			limit=0,
		):
			if field.get(owner) != OLD:
				frappe.throw(
					_("Cannot retire Camera Area: {0}.{1} still links to it.").format(
						field.get(owner), field.fieldname
					),
					frappe.ValidationError,
				)
	for field in frappe.get_all("DocType Link", filters={"link_doctype": OLD}, fields=["parent"], limit=0):
		if field.parent != OLD:
			frappe.throw(
				_("Cannot retire Camera Area: {0} still links to it.").format(field.parent),
				frappe.ValidationError,
			)


def _permissions(permissions, records, descendants, cameras):
	by_name = {row.name: row for row in records}
	for permission in permissions:
		old = permission.for_value
		values = {
			key: permission.get(key)
			for key in ("user", "applicable_for", "apply_to_all_doctypes", "is_default", "hide_descendants")
			if permission.get(key) is not None
		}
		if not values.get("user"):
			frappe.throw(
				_("Camera Area {0} has a User Permission without a user; it was not removed.").format(old),
				frappe.ValidationError,
			)
		if values.get("applicable_for") == OLD:
			frappe.throw(
				_(
					"Camera Area {0} has a User Permission scoped to the retired DocType; resolve it before retiring the area."
				).format(old),
				frappe.ValidationError,
			)
		allowed = {old} if permission.get("hide_descendants") else descendants.get(old, {old})
		names = sorted({camera.name for camera in cameras if camera.get("area") in allowed})
		if names:
			for index, name in enumerate(names):
				camera_values = {**values, "hide_descendants": 0}
				if index:
					camera_values["is_default"] = 0
				_allow_permission("Camera", name, camera_values)
			continue
		city = _city(by_name.get(old, {}).get("default_city"))
		if city:
			_allow_permission("CAM City", city, {**values, "hide_descendants": 0})
			continue
		frappe.throw(
			_(
				"Camera Area {0} has a User Permission but no explicit City or linked Camera. Resolve this permission before retiring it."
			).format(old),
			frappe.ValidationError,
		)


def _allow_permission(doctype, name, values):
	filters = {"allow": doctype, "for_value": name, "user": values.get("user")}
	if values.get("applicable_for"):
		filters["applicable_for"] = values["applicable_for"]
	else:
		filters["apply_to_all_doctypes"] = 1
	if frappe.db.exists("User Permission", filters):
		return
	frappe.get_doc({"doctype": "User Permission", "allow": doctype, "for_value": name, **values}).insert(
		ignore_permissions=True
	)


def _descendants(records):
	children = {}
	for row in records:
		if row.get("parent_camera_area"):
			children.setdefault(row.parent_camera_area, []).append(row.name)
	result = {}
	for row in records:
		seen, pending = set(), [row.name]
		while pending:
			name = pending.pop()
			if name in seen:
				continue
			seen.add(name)
			pending.extend(children.get(name, []))
		result[row.name] = seen
	return result


def execute():
	if not frappe.db.table_exists("Camera"):
		return
	if frappe.db.exists("DocType", OLD):
		module = frappe.db.get_value("DocType", OLD, "module")
		if not module or frappe.db.get_value("Module Def", module, "app_name") != APP:
			frappe.throw(
				_("Camera Area is not owned by Camera Archive; refusing to remove it."),
				frappe.PermissionError,
			)
	_assert_references()
	records = _rows(OLD, AREA_FIELDS)
	if not records and frappe.db.table_exists(OLD, cached=False):
		table = frappe.qb.DocType(OLD)
		if frappe.qb.from_(table).select(table.name).limit(1).run():
			frappe.throw(
				_("Camera Area history could not be saved; no data was removed."), frappe.ValidationError
			)
	by_name = {row.name: row for row in records}
	targets = (
		frappe.get_all(
			"Camera Coverage Target", filters={"parenttype": OLD}, fields=list(TARGET_FIELDS), limit=0
		)
		if frappe.db.table_exists("Camera Coverage Target")
		else []
	)
	permissions = (
		frappe.get_all(
			"User Permission",
			filters={"allow": OLD},
			fields=[
				"name",
				"user",
				"allow",
				"for_value",
				"applicable_for",
				"apply_to_all_doctypes",
				"is_default",
				"hide_descendants",
			],
			limit=0,
		)
		if frappe.db.table_exists("User Permission")
		else []
	)
	cameras = _rows(
		"Camera", ("name", "area", "city", "province", "country", "siraj_boundary", "legacy_area_geometry")
	)
	mapping = {}
	for row in records:
		mapping[row.name] = _city(row.get("default_city")) or _city(row.get("area_name"))
	for camera in cameras:
		if camera.get("area") and camera.area not in mapping:
			mapping[camera.area] = _city(camera.area)
	_archive(records, targets, permissions, mapping)
	_permissions(permissions, records, _descendants(records), cameras)
	for camera in cameras:
		old = camera.get("area")
		area = by_name.get(old)
		city = camera.get("city") or mapping.get(old)
		if area:
			values = _location(city)
			if not city:
				values = {"country": area.get("default_country"), "province": area.get("default_governorate")}
			boundary = _boundary(area)
			if boundary:
				values["siraj_boundary"] = boundary
			if area.get("area_geometry"):
				values["legacy_area_geometry"] = area.area_geometry
			_add_missing("Camera", camera.name, values)
		elif city and not camera.get("city"):
			_add_missing("Camera", camera.name, _location(city))
	for row in records:
		linked = [camera for camera in cameras if camera.get("area") == row.name]
		if linked:
			_transfer_targets([target for target in targets if target.parent == row.name], linked[0].name)
	if frappe.db.table_exists("Camera Incident Case") and "city" in _columns("Camera Incident Case"):
		for case in _rows("Camera Incident Case", ("name", "area", "city")):
			if case.get("area") and not case.get("city"):
				city = mapping.get(case.area) or _city(case.area)
				if city:
					frappe.db.set_value(
						"Camera Incident Case", case.name, "city", city, update_modified=False
					)
	if frappe.db.table_exists("Motion Event") and "administrative_area_snapshot" in _columns("Motion Event"):
		for event in _rows("Motion Event", ("name", "camera_area_snapshot", "administrative_area_snapshot")):
			if event.get("camera_area_snapshot") and not event.get("administrative_area_snapshot"):
				city = mapping.get(event.camera_area_snapshot) or _city(event.camera_area_snapshot)
				if city:
					frappe.db.set_value(
						"Motion Event",
						event.name,
						"administrative_area_snapshot",
						city,
						update_modified=False,
					)
	if frappe.db.table_exists("Motion Event Nearby Camera") and "legacy_area" in _columns(
		"Motion Event Nearby Camera"
	):
		for row in _rows("Motion Event Nearby Camera", ("name", "area", "legacy_area")):
			if row.get("area") and not row.get("legacy_area"):
				city = mapping.get(row.area) or _city(row.area)
				frappe.db.set_value(
					"Motion Event Nearby Camera",
					row.name,
					{"legacy_area": row.area, "area": city},
					update_modified=False,
				)
	for doctype, filters in (
		("Workspace Link", {"link_to": OLD}),
		("Workspace Shortcut", {"link_to": OLD}),
		("Onboarding Step Map", {"step": STEP}),
	):
		if frappe.db.table_exists(doctype):
			frappe.db.delete(doctype, filters)
	if frappe.db.exists("Onboarding Step", STEP):
		frappe.delete_doc("Onboarding Step", STEP, force=True, ignore_permissions=True)
	if frappe.db.table_exists("User Permission"):
		frappe.db.delete("User Permission", {"allow": OLD})
	if frappe.db.table_exists("Camera Coverage Target"):
		frappe.db.delete("Camera Coverage Target", {"parenttype": OLD})
	if frappe.db.exists("DocType", OLD):
		frappe.delete_doc("DocType", OLD, force=True, ignore_permissions=True)
		frappe.clear_cache(doctype=OLD)
	if frappe.db.table_exists(OLD, cached=False):
		frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `tab{OLD}`")
	frappe.clear_cache(doctype="Camera")
	frappe.clear_cache(doctype="Camera Incident Case")
	frappe.clear_cache(doctype="Motion Event")
