"""Background workers for GeoJSON import and camera-coordinate resolution."""

from __future__ import annotations

import json
from decimal import Decimal

import frappe
from frappe import _

from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.geo.files import resolve_private_source_file
from camera_archive_management.geo.geometry import dumps_geojson, geometry_bounds, load_geometry
from camera_archive_management.geo.resolver import get_dataset, resolve_point
from camera_archive_management.utils.database import (
	fold,
	repeat_after_conflict,
	transaction_was_undone,
)

MAX_GEOJSON_BYTES = 25 * 1024 * 1024
MAX_FEATURES = 5000


def _private_file_content(file_url: str, dataset_name: str | None = None) -> bytes:
	file_name = resolve_private_source_file(file_url, dataset_name)
	if not file_name:
		if frappe.db.exists("File", {"file_url": file_url}):
			frappe.throw(_("GeoJSON source must be a private Frappe File."), frappe.ValidationError)
		frappe.throw(_("GeoJSON source is not registered as a Frappe File."), frappe.ValidationError)
	file_doc = frappe.get_doc("File", file_name)
	if int(file_doc.file_size or 0) > MAX_GEOJSON_BYTES:
		frappe.throw(_("GeoJSON file exceeds the 25 MiB import limit."), frappe.ValidationError)
	content = file_doc.get_content()
	return content.encode("utf-8") if isinstance(content, str) else content


def _update_boundary(name: str, values: dict, geojson: str) -> bool:
	"""Bring an imported boundary up to date. Return whether anything was different."""
	boundary = frappe.get_doc("Geo Boundary", name)
	shapes = [row.geojson for row in boundary.geometries if row.geometry_role == "Resolution"]
	new_shape = shapes != [geojson]
	if not new_shape and all(boundary.get(field) == value for field, value in values.items()):
		return False
	boundary.update(values)
	if new_shape:
		boundary.set("geometries", [{"geometry_role": "Resolution", "geojson": geojson, "srid": 4326}])
		# Empty, so that validation finds the label point of the new shape.
		boundary.update({"centroid_lat": None, "centroid_lon": None})
	boundary.flags.prevalidated_dataset_links = True
	boundary.flags.prevalidated_boundary_code = True
	boundary.save(ignore_permissions=True)
	return True


def _some(codes: list[str]) -> str:
	return ", ".join(codes[:20]) + (" …" if len(codes) > 20 else "")


@repeat_after_conflict
def import_geo_dataset(dataset_name: str) -> None:
	"""Create or update the boundaries of a dataset from its GeoJSON file, all of them or none."""
	if not isinstance(dataset_name, str) or len(dataset_name) > 140:
		frappe.throw(_("Invalid dataset name."), frappe.ValidationError)
	dataset = frappe.get_doc("Geo Dataset", dataset_name)
	if dataset.import_status == "Complete":
		return
	if dataset.import_status not in {"Queued", "Running"}:
		return
	dataset.import_status = "Running"
	dataset.import_error = None
	dataset.flags.job_update = True
	dataset.save(ignore_permissions=True)
	savepoint = "cam_geo_import"
	frappe.db.savepoint(savepoint)
	try:
		raw = _private_file_content(dataset.source_file, dataset.name)
		if len(raw) > MAX_GEOJSON_BYTES:
			frappe.throw(_("GeoJSON file exceeds the 25 MiB import limit."), frappe.ValidationError)
		try:
			payload = json.loads(raw.decode("utf-8"), parse_float=Decimal)
		except (UnicodeDecodeError, json.JSONDecodeError) as exc:
			frappe.throw(_("GeoJSON must be valid UTF-8 JSON: {0}").format(str(exc)), frappe.ValidationError)
		if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
			frappe.throw(_("Only GeoJSON FeatureCollection inputs are supported."), frappe.ValidationError)
		features = payload.get("features")
		if not isinstance(features, list) or len(features) > MAX_FEATURES:
			frappe.throw(
				_("GeoJSON must contain at most {0} features.").format(MAX_FEATURES), frappe.ValidationError
			)

		existing_rows = frappe.get_all(
			"Geo Boundary",
			filters={"dataset": dataset.name},
			fields=["name", "boundary_code", "source_kind"],
			order_by="boundary_code asc",
			limit=0,
		)
		# The database takes "nl" and "NL" for the same code.
		boundary_names = {fold(row.boundary_code): row.name for row in existing_rows}
		# A person has taken responsibility for these, so a file does not overwrite them.
		curated = {
			fold(row.boundary_code) for row in existing_rows if row.source_kind not in ("Imported", "", None)
		}
		admin_area_rows = frappe.get_all(
			"Geo Admin Area",
			filters={"dataset": dataset.name},
			fields=["name", "code"],
			order_by="code asc",
			limit=0,
		)
		admin_area_names = {fold(row.code): row.name for row in admin_area_rows}
		parsed_features = []
		seen_codes = set()
		for index, feature in enumerate(features):
			if not isinstance(feature, dict) or feature.get("type") != "Feature":
				frappe.throw(_("Feature {0} is not a GeoJSON Feature.").format(index), frappe.ValidationError)
			properties = feature.get("properties") or {}
			if not isinstance(properties, dict):
				frappe.throw(
					_("Feature {0} properties must be an object.").format(index), frappe.ValidationError
				)
			code = str(
				properties.get("boundary_code") or properties.get("code") or feature.get("id") or ""
			).strip()
			label = str(properties.get("label") or properties.get("name") or code).strip()
			try:
				level = int(properties.get("level"))
			except (TypeError, ValueError):
				frappe.throw(
					_("Feature {0} requires an integer level property.").format(index), frappe.ValidationError
				)
			if not code or len(code) > 140 or not label or len(label) > 140 or level < 0:
				frappe.throw(
					_("Feature {0} has invalid code, label, or level.").format(index), frappe.ValidationError
				)
			if fold(code) in seen_codes:
				frappe.throw(
					_("Duplicate boundary code {0!r} in GeoJSON.").format(code), frappe.ValidationError
				)
			seen_codes.add(fold(code))
			try:
				geometry = load_geometry(feature.get("geometry"))
				west, south, east, north = geometry_bounds(geometry)
			except ValueError as exc:
				frappe.throw(
					_("Feature {0} has an invalid geometry: {1}").format(index, str(exc)),
					frappe.ValidationError,
				)
			parent_code = properties.get("parent_code")
			admin_area_code = properties.get("admin_area_code")
			if admin_area_code and fold(str(admin_area_code).strip()) not in admin_area_names:
				frappe.throw(
					_("Unknown admin_area_code {0!r} for boundary {1!r}.").format(admin_area_code, code),
					frappe.ValidationError,
				)
			parsed_features.append(
				{
					"code": code,
					"label": label,
					"level": level,
					"parent_code": str(parent_code).strip() if parent_code else None,
					"admin_area_code": str(admin_area_code).strip() if admin_area_code else None,
					"source_id": str(feature.get("id") or "")[:140],
					"geometry": geometry,
					"bounds": (west, south, east, north),
				}
			)

		feature_by_code = {fold(feature["code"]): feature for feature in parsed_features}
		for feature in parsed_features:
			parent_code = feature["parent_code"]
			if parent_code:
				parent_feature = feature_by_code.get(fold(parent_code))
				if fold(parent_code) not in boundary_names and not parent_feature:
					frappe.throw(
						_("Unknown parent_code {0!r} for boundary {1!r}.").format(
							parent_code, feature["code"]
						),
						frappe.ValidationError,
					)
				if parent_feature and parent_feature["level"] >= feature["level"]:
					frappe.throw(
						_("Parent boundary level must be lower than its child level."), frappe.ValidationError
					)

		parsed_features.sort(key=lambda item: (item["level"], item["code"]))
		added = changed = 0
		for feature in parsed_features:
			code, key = feature["code"], fold(feature["code"])
			if key in curated:
				continue
			west, south, east, north = feature["bounds"]
			values = {
				"label": feature["label"],
				"level": feature["level"],
				"source_id": feature["source_id"],
				"west": str(west),
				"south": str(south),
				"east": str(east),
				"north": str(north),
			}
			# These are optional. A file without them keeps the links that somebody has set.
			if feature["parent_code"]:
				values["parent_boundary"] = boundary_names[fold(feature["parent_code"])]
			if feature["admin_area_code"]:
				values["admin_area"] = admin_area_names[fold(feature["admin_area_code"])]
			geojson = dumps_geojson(feature["geometry"])
			if key in boundary_names:
				changed += _update_boundary(boundary_names[key], values, geojson)
				continue
			doc = frappe.get_doc(
				{
					"doctype": "Geo Boundary",
					"dataset": dataset.name,
					"boundary_code": code,
					"source_kind": "Imported",
					"geometries": [{"geometry_role": "Resolution", "geojson": geojson, "srid": 4326}],
					**values,
				}
			)
			doc.flags.prevalidated_dataset_links = True
			doc.flags.prevalidated_boundary_code = True
			doc.insert(ignore_permissions=True)
			boundary_names[key] = doc.name
			added += 1

		dataset = frappe.get_doc("Geo Dataset", dataset_name)
		dataset.import_status = "Complete"
		dataset.import_progress = 100
		dataset.feature_count = len(parsed_features)
		dataset.index_version = int(dataset.index_version or 0) + 1
		dataset.last_imported_at = frappe.utils.now_datetime()
		dataset.import_error = None
		dataset.flags.job_update = True
		dataset.save(ignore_permissions=True)
		_report_import(dataset, added, changed, curated & seen_codes, existing_rows, seen_codes)
	except Exception as exc:
		if transaction_was_undone(exc):
			raise
		frappe.db.rollback(save_point=savepoint)
		failed = frappe.get_doc("Geo Dataset", dataset_name)
		failed.import_status = "Failed"
		if isinstance(exc, frappe.ValidationError):
			failed.import_error = frappe.utils.strip_html(str(exc))
		else:
			failed.import_error = "Dataset import failed unexpectedly; see the Error Log."
			# Without a message Frappe would add the variables, and with them the source data.
			frappe.log_error(title="Geo Dataset import failed", message=frappe.get_traceback())
		failed.flags.job_update = True
		failed.save(ignore_permissions=True)
		frappe.logger("camera_archive_management.geo").error(
			"Dataset import failed for %s (%s)", dataset_name, type(exc).__name__
		)


def _report_import(dataset, added: int, changed: int, kept: set, existing_rows: list, imported: set) -> None:
	"""Say in the timeline of the dataset what the import did, and what it left alone."""
	lines = [
		_("Import finished: {0} boundaries added, {1} changed, {2} unchanged.").format(
			added, changed, len(imported) - added - changed
		)
	]
	if kept:
		codes = [row.boundary_code for row in existing_rows if fold(row.boundary_code) in kept]
		lines.append(
			_("Not changed, because they are marked as Manual, Verified or Disputed: {0}").format(
				_some(codes)
			)
		)
	missing = [row.boundary_code for row in existing_rows if fold(row.boundary_code) not in imported]
	if missing:
		lines.append(_("Not in the file, and kept: {0}").format(_some(missing)))
	dataset.add_comment("Info", "<br>".join(frappe.utils.escape_html(line) for line in lines))


def _store_lookup(camera, result: dict) -> None:
	"""Put the result of a lookup into the location fields of a Camera."""
	boundary = result["boundary"] if not result["ambiguous"] else None
	possible = {row["name"] for row in (*result["candidates"], *result["hierarchy"])}
	if boundary:
		found, admin_area = boundary["name"], boundary["admin_area"]
	elif result["ambiguous"] and camera.geo_boundary in possible:
		# Several boundaries fit, and this is one of them. A person may have chosen it for that reason.
		found, admin_area = camera.geo_boundary, None
	else:
		found = admin_area = None
	if admin_area or found != camera.geo_boundary:
		camera.geo_admin_area = admin_area
	camera.geo_boundary = found
	camera.lookup_source = result["provenance"]
	camera.lookup_confidence = result["confidence"]
	camera.lookup_ambiguous = int(result["ambiguous"])
	camera.lookup_resolved_at = frappe.utils.now_datetime()


@repeat_after_conflict
def resolve_camera_batch(
	camera_names: list[str], dataset: str | None, overwrite: bool, requested_by: str
) -> dict[str, int]:
	"""Look up where up to 250 cameras are. Cameras with a boundary or area need ``overwrite``."""
	if not isinstance(camera_names, list) or len(camera_names) > 250:
		frappe.throw(_("Invalid camera batch size."), frappe.ValidationError)
	if not isinstance(requested_by, str) or not requested_by:
		frappe.throw(_("Missing requesting user."), frappe.ValidationError)
	dataset = get_dataset(dataset)
	updated, skipped, failed = 0, 0, []
	for name in camera_names:
		camera = frappe.get_doc("Camera", name) if frappe.db.exists("Camera", name) else None
		if not camera or (not overwrite and (camera.geo_admin_area or camera.geo_boundary)):
			skipped += 1
			continue
		try:
			lat, lon = validate_pair(camera.latitude, camera.longitude)
		except ValueError:
			lat = lon = None
		if lat is None or lon is None:
			skipped += 1
			continue
		frappe.db.savepoint("cam_lookup")
		try:
			_store_lookup(camera, resolve_point(lat, lon, dataset=dataset))
			camera.save(ignore_permissions=True)
			updated += 1
		except Exception as exc:
			if transaction_was_undone(exc):
				raise
			# One camera that cannot be saved, e.g. because of an old value, must not undo the others.
			frappe.db.rollback(save_point="cam_lookup")
			failed.append(f"{name}: {frappe.utils.strip_html(str(exc)) or type(exc).__name__}")
	if failed:
		frappe.log_error(
			title=f"Location lookup failed for {len(failed)} of {len(camera_names)} cameras",
			message="\n".join(failed),
		)
	counts = {"updated": updated, "skipped": skipped, "failed": len(failed)}
	frappe.logger("camera_archive_management.geo").info("Location lookup for %s: %s", requested_by, counts)
	return counts
