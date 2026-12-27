"""Camera-authorized geographic search and resolution, owned by Siraj Research."""

from __future__ import annotations

import hashlib
import json

import frappe
from frappe import _

from camera_archive_management.geo import natural_earth, siraj
from camera_archive_management.geo.resolver import get_dataset, resolve_point
from camera_archive_management.utils.database import stored_name


def _strict_flag(value, name):
	if value in (True, 1, "1"):
		return True
	if value in (False, 0, "0", None, ""):
		return False
	frappe.throw(_("{0} must be 0 or 1.").format(name), frappe.ValidationError)


def _require_read_access(dataset=None):
	siraj.require_camera_reader()
	get_dataset(dataset)


def _search_result(row, kind):
	point = row.get("point") or row.get("centroid") or []
	if len(point) < 2 or point[0] in (None, "") or point[1] in (None, ""):
		return None
	name = row.get("name_en") or row.get("name_ar") or row.get("label")
	if not name:
		return None
	return {
		"label": name,
		"latitude": point[0],
		"longitude": point[1],
		"address": {},
		"provider": "Siraj Gazetteer" if kind == "places" else "Siraj Administrative Area",
	}


@frappe.whitelist(methods=["POST"])
def search_locations(query: str) -> list[dict]:
	"""Search only Siraj geographic reference data, never Siraj research records."""
	siraj.require_camera_reader()
	if not isinstance(query, str) or not 2 <= len(query.strip()) <= 180:
		frappe.throw(_("Enter a location search of 2 to 180 characters."), frappe.ValidationError)
	query = query.strip()
	parsed = siraj.module("search_utils").parse_coordinate_query(query)
	if parsed is not None:
		if parsed.get("error"):
			return []
		result = resolve_point(parsed["lat"], parsed["lon"])
		chain = result.get("admin_chain") or {}
		label = next(
			(
				entry.get("name_en") or entry.get("name_ar")
				for entry in reversed(list(chain.values()))
				if isinstance(entry, dict) and (entry.get("name_en") or entry.get("name_ar"))
			),
			"",
		)
		return [
			{
				"label": label or f"{parsed['lat']}, {parsed['lon']}",
				"latitude": parsed["lat"],
				"longitude": parsed["lon"],
				"address": {},
				"provider": "Siraj Coordinate",
			}
		]
	out = []
	for scope in ("places", "regions"):
		result = siraj.read("search", "search", query=query, scope=scope, limit=8)
		for row in result.get(scope) or []:
			item = _search_result(row, scope)
			if item and item not in out:
				out.append(item)
		if len(out) >= 8:
			break
	for item in natural_earth.search_countries(query):
		if item not in out:
			out.append(item)
	return out[:8]


@frappe.whitelist(methods=["GET", "POST"])
def resolve_coordinates(
	latitude: str | int | float | None = None,
	longitude: str | int | float | None = None,
	dataset: str | None = None,
	radius_m: str | int | None = None,
	allow_external: int | str = 0,
	country_code: str | None = None,
):
	"""Resolve using Siraj's active dataset; external reverse lookup is explicit POST only."""
	siraj.require_camera_reader()
	allow_external = _strict_flag(allow_external, "allow_external")
	if allow_external and getattr(frappe.request, "method", "POST") != "POST":
		frappe.throw(_("External geocoding requires a POST request."), frappe.PermissionError)
	options = {"dataset": dataset, "radius_m": radius_m, "allow_external": allow_external}
	if country_code:
		options["country_code"] = country_code
	return resolve_point(latitude, longitude, **options)


@frappe.whitelist(methods=["POST"])
def queue_camera_resolution(
	camera_names: str | list[str], dataset: str | None = None, overwrite: int | str = 0
):
	"""Queue camera-specific writes; Siraj owns the geographic lookup itself."""
	overwrite = _strict_flag(overwrite, "overwrite")
	if not frappe.has_permission("CAM Geo Settings", "write"):
		frappe.throw(_("Only Geo Administrators may queue bulk location updates."), frappe.PermissionError)
	if isinstance(camera_names, str):
		try:
			camera_names = json.loads(camera_names)
		except json.JSONDecodeError:
			frappe.throw(_("camera_names must be a JSON array."), frappe.ValidationError)
	if not isinstance(camera_names, list) or not 1 <= len(camera_names) <= 250:
		frappe.throw(_("Provide between 1 and 250 camera names."), frappe.ValidationError)
	if any(not isinstance(name, str) or not name or len(name) > 140 for name in camera_names):
		frappe.throw(
			_("Every camera name must be a non-empty string of at most 140 characters."),
			frappe.ValidationError,
		)
	camera_names = [stored_name("Camera", name) for name in camera_names]
	if len(set(camera_names)) != len(camera_names):
		frappe.throw(_("Duplicate camera names are not allowed."), frappe.ValidationError)
	for name in camera_names:
		if not frappe.has_permission("Camera", "read", name):
			frappe.throw(_("No read permission for Camera {0}.").format(name), frappe.PermissionError)
	get_dataset(dataset)
	job_material = json.dumps([sorted(camera_names), dataset or "", overwrite], separators=(",", ":"))
	job_key = hashlib.sha256(job_material.encode()).hexdigest()[:20]
	frappe.enqueue(
		"camera_archive_management.jobs.geo.resolve_camera_batch",
		queue="long",
		camera_names=camera_names,
		dataset=dataset,
		overwrite=overwrite,
		requested_by=frappe.session.user,
		job_id=f"cam-camera-resolve-{job_key}",
		deduplicate=True,
		enqueue_after_commit=True,
	)
	return {"queued": True, "count": len(camera_names), "job_id": f"cam-camera-resolve-{job_key}"}


@frappe.whitelist(methods=["POST"])
def queue_geo_dataset_import(dataset_name: str):
	"""Legacy endpoint: new geographic imports must use Siraj's Boundary Dataset UI."""
	if not frappe.has_permission("Boundary Dataset", "write"):
		frappe.throw(_("Only Siraj geographic administrators may import datasets."), frappe.PermissionError)
	frappe.throw(
		_(
			"Import geographic data from Siraj Research > Boundary Dataset. Camera Archive keeps legacy records read-only."
		),
		frappe.ValidationError,
	)
