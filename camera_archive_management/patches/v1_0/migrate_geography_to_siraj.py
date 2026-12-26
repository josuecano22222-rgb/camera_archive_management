"""Copy legacy Camera geography to Siraj without deleting or overwriting archive data."""

from __future__ import annotations

import hashlib
import json
import struct

import frappe

from camera_archive_management.geo.geometry import dumps_geojson, load_geometry

MARKER = "Camera Archive legacy geography migration v1"
LICENSES = {"CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-NC-SA-4.0", "ODbL-1.0", "Public Domain", "Other (see notes)"}


def _code(value):
	value = str(value or "")
	if len(value) <= 64:
		return value
	return f"{value[:48]}-{hashlib.sha256(value.encode()).hexdigest()[:12]}"


def _dataset_code(dataset):
	if dataset.get("siraj_dataset") and frappe.db.exists("Boundary Dataset", dataset.siraj_dataset):
		return dataset.siraj_dataset
	name = dataset.dataset_id
	if not frappe.db.exists("Boundary Dataset", name):
		return name
	row = frappe.db.get_value("Boundary Dataset", name, "import_log") or ""
	if MARKER in row and dataset.name in row:
		return name
	digest = hashlib.sha256(dataset.name.encode()).hexdigest()[:12]
	return f"cam-{dataset.dataset_id[:45]}-{digest}"[:64]


def _wkb(geometry):
	"""WKB 2D Polygon/MultiPolygon, so migration needs no optional geometry library."""

	def polygon(rings):
		data = struct.pack("<BI", 1, 3) + struct.pack("<I", len(rings))
		for ring in rings:
			data += struct.pack("<I", len(ring))
			for point in ring:
				data += struct.pack("<dd", float(point[0]), float(point[1]))
		return data

	geometry = load_geometry(geometry)
	if geometry["type"] == "Polygon":
		return polygon(geometry["coordinates"]).hex()
	polygons = geometry["coordinates"]
	return (struct.pack("<BII", 1, 6, len(polygons)) + b"".join(polygon(rings) for rings in polygons)).hex()


def _float(value):
	try:
		return float(value) if value not in (None, "") else None
	except (TypeError, ValueError):
		return None


def _notes(dataset):
	return "\n".join(
		(
			MARKER,
			f"Archive Geo Dataset: {dataset.name}",
			f"Source: {dataset.source or ''}",
			f"License: {dataset.license_id or ''}",
			f"Attribution: {dataset.attribution or ''}",
			f"Version: {dataset.version or ''}",
			f"Country tags: {dataset.country_tags or ''}",
		)
	)


def _target(dataset):
	code = _dataset_code(dataset)
	if frappe.db.exists("Boundary Dataset", code):
		return frappe.get_doc("Boundary Dataset", code)
	levels = frappe.get_all("Geo Boundary", filters={"dataset": dataset.name}, pluck="level", limit=0)
	level = min((int(value) for value in levels if value not in (None, "")), default=0)
	license_id = dataset.license_id if dataset.license_id in LICENSES else "Other (see notes)"
	url = dataset.source if str(dataset.source or "").startswith(("https://", "http://")) else None
	return frappe.get_doc(
		{
			"doctype": "Boundary Dataset",
			"code": code,
			"label_en": (dataset.label or dataset.name)[:200],
			"source": "Camera Archive legacy" if url else (dataset.source or "Camera Archive legacy")[:120],
			"license_id": license_id,
			"url": (url or "")[:500],
			"version_tag": (dataset.version or "")[:64],
			"level": level,
			"import_status": "Pending",
			"store_geojson": 1,
			"import_log": _notes(dataset),
		}
	).insert(ignore_permissions=True)


def _admin_boundary(dataset, row):
	pcode = _code(row.boundary_code)
	if not pcode:
		return None
	name = frappe.db.get_value("Admin Boundary", {"dataset": dataset, "pcode": pcode}, "name")
	if name:
		return name
	parent = (
		frappe.db.get_value("Geo Boundary", row.parent_boundary, "boundary_code")
		if row.parent_boundary
		else None
	)
	geometries = frappe.get_all(
		"Geo Boundary Geometry",
		filters={"parent": row.name, "parenttype": "Geo Boundary"},
		fields=["geometry_role", "geojson", "vertex_count"],
		order_by="idx asc",
		limit=0,
	)
	children = []
	for geometry in geometries:
		if geometry.geometry_role not in ("Resolution", "Display"):
			continue
		precision = "full" if geometry.geometry_role == "Resolution" else "simplified"
		if any(child["precision"] == precision for child in children):
			continue
		try:
			shape = load_geometry(geometry.geojson)
			children.append(
				{
					"precision": precision,
					"srid": 4326,
					"point_count": geometry.vertex_count,
					"geom_wkb_hex": _wkb(shape),
					"geom_geojson": dumps_geojson(shape),
				}
			)
		except (ValueError, TypeError, struct.error):
			frappe.logger("camera_archive_management.geo").warning(
				"Legacy boundary %s has invalid %s geometry; original retained", row.name, precision
			)
	values = {
		"doctype": "Admin Boundary",
		"dataset": dataset,
		"pcode": pcode,
		"name_en": (row.label or pcode)[:200],
		"level": int(row.level or 0),
		"parent_pcode": _code(parent),
		"source_id": (row.source_id or row.name)[:120],
		"centroid_lat": _float(row.centroid_lat),
		"centroid_lon": _float(row.centroid_lon),
		"bbox_min_lon": _float(row.west),
		"bbox_min_lat": _float(row.south),
		"bbox_max_lon": _float(row.east),
		"bbox_max_lat": _float(row.north),
		"geometries": children,
		"validity_notes": f"Camera Archive boundary code: {row.boundary_code}"
		if len(str(row.boundary_code or "")) > 64
		else None,
	}
	if row.area_m2 not in (None, ""):
		values["area_m2"] = round(float(row.area_m2))
	if all(
		values.get(field) is not None
		for field in ("bbox_min_lon", "bbox_min_lat", "bbox_max_lon", "bbox_max_lat")
	):
		values["bbox"] = ",".join(
			str(values[field]) for field in ("bbox_min_lon", "bbox_min_lat", "bbox_max_lon", "bbox_max_lat")
		)
	return frappe.get_doc(values).insert(ignore_permissions=True).name


def _gazetteer(dataset, row):
	pcode = _code(row.place_code)
	name = (
		frappe.db.get_value("Gazetteer Place", {"dataset": dataset, "pcode": pcode}, "name")
		if pcode
		else None
	)
	if name:
		return name
	feature = (row.feature_type or "PPL")[:16]
	admin = (
		frappe.db.get_value("Geo Admin Area", row.admin_area, ["code", "level"], as_dict=True)
		if row.admin_area
		else None
	)
	values = {
		"doctype": "Gazetteer Place",
		"dataset": dataset,
		"pcode": pcode,
		"name_en": (row.place_name or pcode)[:200],
		"feature_code": feature,
		"latitude": _float(row.latitude),
		"longitude": _float(row.longitude),
		"source_id": (row.source_id or row.name)[:80],
		"asciiname": (row.alternate_names or "")[:200],
	}
	if admin and admin.code:
		if int(admin.level or 0) == 1:
			values["admin1_pcode"] = _code(admin.code)
		elif int(admin.level or 0) == 2:
			values["admin2_pcode"] = _code(admin.code)
	return frappe.get_doc(values).insert(ignore_permissions=True).name


def execute():
	if not frappe.db.table_exists("Geo Dataset") or not frappe.db.table_exists("Boundary Dataset"):
		return
	datasets = frappe.get_all(
		"Geo Dataset",
		fields=[
			"name",
			"dataset_id",
			"label",
			"source",
			"license_id",
			"attribution",
			"version",
			"country_tags",
			"import_status",
			"feature_count",
			"siraj_dataset",
		],
		order_by="name asc",
		limit=0,
	)
	mapping = {}
	for dataset in datasets:
		target = _target(dataset)
		mapping[dataset.name] = target.name
		frappe.db.set_value("Geo Dataset", dataset.name, "siraj_dataset", target.name, update_modified=False)
		boundaries = frappe.get_all(
			"Geo Boundary",
			filters={"dataset": dataset.name},
			fields=[
				"name",
				"boundary_code",
				"label",
				"level",
				"parent_boundary",
				"source_id",
				"centroid_lat",
				"centroid_lon",
				"west",
				"south",
				"east",
				"north",
				"area_m2",
			],
			order_by="level asc, name asc",
			limit=0,
		)
		by_old = {}
		for row in boundaries:
			by_old[row.name] = _admin_boundary(target.name, row)
			if by_old[row.name]:
				frappe.db.set_value(
					"Geo Boundary", row.name, "siraj_boundary", by_old[row.name], update_modified=False
				)
		for row in boundaries:
			if row.parent_boundary and by_old.get(row.name) and by_old.get(row.parent_boundary):
				frappe.db.set_value(
					"Admin Boundary",
					by_old[row.name],
					"parent_admin_boundary",
					by_old[row.parent_boundary],
					update_modified=False,
				)
		areas = frappe.get_all(
			"Geo Admin Area",
			filters={"dataset": dataset.name},
			fields=["name", "code", "label", "level", "latitude", "longitude", "parent_area"],
			order_by="level asc, name asc",
			limit=0,
		)
		area_mapping = {}
		for area in areas:
			if not area.code:
				continue
			name = frappe.db.get_value(
				"Admin Boundary", {"dataset": target.name, "pcode": _code(area.code)}, "name"
			)
			if not name:
				parent = (
					frappe.db.get_value("Geo Admin Area", area.parent_area, "code")
					if area.parent_area
					else None
				)
				name = (
					frappe.get_doc(
						{
							"doctype": "Admin Boundary",
							"dataset": target.name,
							"pcode": _code(area.code),
							"name_en": (area.label or area.code)[:200],
							"level": int(area.level or 0),
							"parent_pcode": _code(parent),
							"centroid_lat": _float(area.latitude),
							"centroid_lon": _float(area.longitude),
							"source_id": area.name[:120],
						}
					)
					.insert(ignore_permissions=True)
					.name
				)
			area_mapping[area.name] = name
			frappe.db.set_value("Geo Admin Area", area.name, "siraj_boundary", name, update_modified=False)
		for area in areas:
			if area.parent_area and area_mapping.get(area.name) and area_mapping.get(area.parent_area):
				frappe.db.set_value(
					"Admin Boundary",
					area_mapping[area.name],
					"parent_admin_boundary",
					area_mapping[area.parent_area],
					update_modified=False,
				)
		places = frappe.get_all(
			"Geo Gazetteer Place",
			filters={"dataset": dataset.name},
			fields=[
				"name",
				"place_code",
				"place_name",
				"alternate_names",
				"feature_type",
				"admin_area",
				"source_id",
				"latitude",
				"longitude",
			],
			limit=0,
		)
		for place in places:
			name = _gazetteer(target.name, place)
			if name:
				frappe.db.set_value(
					"Geo Gazetteer Place", place.name, "siraj_place", name, update_modified=False
				)
		if dataset.import_status == "Complete" and target.import_status != "Complete":
			frappe.db.set_value(
				"Boundary Dataset",
				target.name,
				{
					"import_status": "Complete",
					"import_progress": 100,
					"feature_count": len(boundaries),
					"index_version": 1,
				},
				update_modified=False,
			)
		if target.import_log and MARKER in target.import_log and dataset.import_status == "Complete":
			frappe.db.set_value(
				"Boundary Dataset", target.name, "feature_count", len(boundaries), update_modified=False
			)
		for doctype in ("Camera",):
			for old, new in by_old.items():
				if new:
					frappe.db.set_value(
						doctype,
						{"geo_boundary": old, "siraj_boundary": ["is", "not set"]},
						"siraj_boundary",
						new,
						update_modified=False,
					)
		for old, new in area_mapping.items():
			frappe.db.set_value(
				"Camera",
				{"geo_admin_area": old, "siraj_boundary": ["is", "not set"]},
				"siraj_boundary",
				new,
				update_modified=False,
			)
	settings = frappe.get_single("Geo Settings")
	old_active = frappe.db.get_single_value("CAM Geo Settings", "active_dataset")
	if old_active and mapping.get(old_active):
		if not settings.active_boundary_dataset:
			frappe.db.set_single_value(
				"Geo Settings", "active_boundary_dataset", mapping[old_active], update_modified=False
			)
		if not settings.active_gazetteer_dataset and frappe.db.exists(
			"Gazetteer Place", {"dataset": mapping[old_active]}
		):
			frappe.db.set_single_value(
				"Geo Settings", "active_gazetteer_dataset", mapping[old_active], update_modified=False
			)
	_copy_settings()
	frappe.logger("camera_archive_management.geo").info(
		"Siraj legacy geography migration: %s datasets preserved", len(datasets)
	)


def _copy_settings():
	"""Copy explicit legacy tuning only where Siraj has no stored configuration."""
	legacy = frappe.db.get_singles_dict("CAM Geo Settings")
	siraj = frappe.db.get_singles_dict("Geo Settings")
	for old, new in (
		("default_search_radius_m", "reverse_max_distance_m"),
		("ambiguity_threshold_m", "reverse_ambiguity_threshold_m"),
		("online_user_agent", "online_user_agent"),
		("online_rate_limit_per_min", "online_rate_limit_per_min"),
		("online_cache_days", "online_cache_days"),
		("allow_online_setup", "online_setup_enabled"),
	):
		if legacy.get(old) not in (None, "") and siraj.get(new) in (None, ""):
			frappe.db.set_single_value("Geo Settings", new, legacy[old], update_modified=False)
	if legacy.get("enable_online_geocoder") not in (None, "") and siraj.get("online_geocoder_enabled") in (
		None,
		"",
	):
		frappe.db.set_single_value(
			"Geo Settings",
			"online_geocoder_enabled",
			int(legacy["enable_online_geocoder"]),
			update_modified=False,
		)
	if legacy.get("online_provider") == "Nominatim (OpenStreetMap)" and siraj.get("online_provider") in (
		None,
		"",
	):
		frappe.db.set_single_value(
			"Geo Settings", "online_provider", legacy["online_provider"], update_modified=False
		)
	if legacy.get("enable_online_tile_fetch") not in (None, "") and siraj.get("allow_tile_fetch") in (
		None,
		"",
	):
		frappe.db.set_single_value(
			"Geo Settings", "allow_tile_fetch", int(legacy["enable_online_tile_fetch"]), update_modified=False
		)
