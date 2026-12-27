"""Siraj-owned reverse resolution with Camera-compatible result aliases."""

from __future__ import annotations

import frappe
from frappe import _

from camera_archive_management.geo import siraj
from camera_archive_management.geo.coordinates import validate_pair

_LEVELS = ("country", "governorate", "district", "municipality", "village", "community")


def get_dataset(dataset=None):
	if dataset is not None and (not isinstance(dataset, str) or len(dataset) > 140):
		frappe.throw(_("Invalid geographic dataset name."), frappe.ValidationError)
	active = frappe.db.get_single_value("Geo Settings", "active_boundary_dataset")
	if dataset and dataset != active:
		# Siraj's public resolver is scoped to its active dataset; never silently
		# resolve against another dataset or mutate Siraj settings for one request.
		frappe.throw(
			_("Select this dataset as the active boundary dataset in Siraj Geo Settings."),
			frappe.ValidationError,
		)
	return active


def _name(entry):
	return entry.get("name_en") or entry.get("name_ar") or entry.get("label") or entry.get("name")


def _boundary(dataset, pcode):
	if not dataset or not pcode:
		return None
	return frappe.db.get_value("Admin Boundary", {"dataset": dataset, "pcode": pcode}, "name")


def _adapt(result, lat, lon, radius):
	result = dict(result)
	chain = result.get("admin_chain") or {}
	hierarchy = []
	for level, key in reversed(list(enumerate(_LEVELS))):
		entry = chain.get(key)
		if not isinstance(entry, dict) or not entry:
			continue
		hierarchy.append(
			{
				"name": entry.get("pcode"),
				"code": entry.get("pcode"),
				"label": _name(entry),
				"level": level,
				"source": entry.get("source"),
			}
		)
	primary = hierarchy[0] if hierarchy else None
	boundary = None
	if primary and primary.get("code"):
		dataset = result.get("fallback_dataset") or result.get("dataset")
		name = _boundary(dataset, primary["code"])
		if name:
			boundary = {
				"name": name,
				"code": primary["code"],
				"label": primary["label"],
				"level": primary["level"],
				"admin_area": None,
			}
	candidates = []
	for candidate in result.get("candidates") or []:
		if isinstance(candidate, dict):
			candidates.append(
				{
					**candidate,
					"name": candidate.get("name") or candidate.get("pcode"),
					"code": candidate.get("pcode"),
					"label": _name(candidate),
				}
			)
	place = result.get("nearest_place")
	if isinstance(place, dict):
		place = {**place, "place_name": _name(place), "place_code": place.get("pcode")}
		if radius is not None and place.get("distance_m") is not None and float(place["distance_m"]) > radius:
			place = None
	provenance = result.get("provenance") or []
	if not isinstance(provenance, list):
		provenance = [provenance]
	if "online_reverse_geocode" in provenance:
		legacy_provenance = "external_provider"
	elif boundary:
		legacy_provenance = "local_boundary"
	elif place:
		legacy_provenance = "local_gazetteer"
	else:
		legacy_provenance = "no_local_match"
	confidence = 0.6 if result.get("ambiguous") else (0.95 if boundary else (0.55 if place else 0.0))
	if "online_reverse_geocode" in provenance and not boundary:
		confidence = 0.5
	result.update(
		{
			"coordinates": {"latitude": str(lat), "longitude": str(lon)},
			"boundary": boundary,
			"hierarchy": hierarchy,
			"admin_hierarchy": hierarchy,
			"nearest_place": place,
			"candidates": candidates,
			"siraj_provenance": provenance,
			"provenance": legacy_provenance,
			"confidence": confidence,
		}
	)
	return result


def resolve_point(latitude, longitude, dataset=None, radius_m=None, allow_external=False, country_code=None):
	lat, lon = validate_pair(latitude, longitude)
	if lat is None or lon is None:
		frappe.throw(_("Latitude and longitude are required."), frappe.ValidationError)
	if radius_m not in (None, ""):
		if isinstance(radius_m, bool) or not str(radius_m).isdigit() or not 1 <= int(radius_m) <= 100000:
			frappe.throw(_("Lookup radius must be between 1 and 100000 meters."), frappe.ValidationError)
		radius_m = int(radius_m)
	get_dataset(dataset)
	filters = {}
	if country_code:
		if not isinstance(country_code, str) or len(country_code.strip()) > 140:
			frappe.throw(_("Invalid country code."), frappe.ValidationError)
		configured = siraj.module("country_config").configured_country_code(country_code.strip())
		if configured:
			filters["country_code"] = configured
	result = siraj.read(
		"resolve", "resolve_point", latitude=float(lat), longitude=float(lon), use_online=0, **filters
	)
	external = None
	if allow_external and siraj.read("online", "should_fallback", resolution=result):
		external = siraj.read("online", "lookup", lat=float(lat), lon=float(lon))
		if external.get("admin_chain") or external.get("nearest_place"):
			result = siraj.read("resolve", "_merge_online", local=result, online=external)
	adapted = _adapt(result, lat, lon, radius_m)
	if external and external.get("provider") and not external.get("skipped") and not external.get("error"):
		raw = external.get("raw") or {}
		address = raw.get("address") if isinstance(raw.get("address"), dict) else {}
		if isinstance(raw.get("features"), list) and raw["features"]:
			address = raw["features"][0].get("properties") or {}
		if not isinstance(address, dict):
			address = {}
		if raw.get("display_name"):
			address = {**address, "display_name": raw["display_name"]}
		if address or raw.get("formatted_address"):
			adapted["external_result"] = {
				"provider": external.get("provider"),
				"display_name": raw.get("display_name") or raw.get("formatted_address") or "",
				"address": address,
				"confidence": 0.5,
				"provenance": "external_provider",
				"ambiguous": not bool(address),
			}
	return adapted
