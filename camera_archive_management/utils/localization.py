"""Display translations for fixed Camera values, never arbitrary record names or evidence."""

from __future__ import annotations

import csv
import json
from functools import lru_cache
from pathlib import Path

CAMERA_TYPES = frozenset({"Fixed", "PTZ", "Dome", "Bullet", "Thermal", "ANPR", "Multi-sensor"})
VEHICLE_TYPES = frozenset(
	{"Passenger car", "Van", "Truck", "Bus", "Motorcycle", "Bicycle", "Emergency vehicle", "Other / unknown"}
)
PROVENANCE = frozenset(
	{
		"Manual",
		"manual",
		"GPS",
		"Address Lookup",
		"Imported",
		"Siraj",
		"Natural Earth",
		"Geocoder",
		"Unknown",
		"local_boundary",
		"local_gazetteer",
		"no_local_match",
		"external_provider",
	}
)
LOCATION_SOURCE = PROVENANCE | {"Manual map", "GPS entry", "Address lookup"}
STATUS = frozenset({"Active", "Inactive", "Maintenance"})
ACTIVE_STATUS = frozenset({"Active", "Inactive"})
LEVEL = frozenset({"Low", "Medium", "High"})
CONFIDENCE = LEVEL | {"Certain", "Probable", "Uncertain"}
VALUES = {
	"status": STATUS,
	"camera_status": STATUS,
	"vehicle_status": ACTIVE_STATUS,
	"account_status": ACTIVE_STATUS,
	"importance": frozenset({"Low", "Medium", "High", "Critical"}),
	"priority": frozenset({"Low", "Medium", "High", "Critical"}),
	"severity": frozenset({"Low", "Medium", "High", "Critical"}),
	"case_status": frozenset({"Open", "In Review", "Closed"}),
	"target_type": frozenset({"Gate", "Road", "Entrance", "Yard", "Other"}),
	"event_source": frozenset({"Manual log", "Imported"}),
	"compass": frozenset(
		{"N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"}
	),
	"tile_label": frozenset(
		{
			"Local map",
			"Natural Earth Vector — Siraj Research",
			"Standard (OpenStreetMap)",
			"Aerial — Esri World Imagery",
			"Hybrid — Esri Imagery + Labels",
			"Stamen Toner (high-contrast B&W)",
			"Stamen Terrain (hillshade)",
			"Stamen Watercolor (artistic)",
			"USGS Topographic (North America)",
			"NASA MODIS True-Color (satellite, daily)",
		}
	),
	"configuration_type": frozenset({"Registration-based", "IP-based", "Email-based"}),
	"sensor_size": frozenset(
		{
			'1/4"',
			'1/3.2"',
			'1/3"',
			'1/2.9"',
			'1/2.8"',
			'1/2.7"',
			'1/2.5"',
			'1/2"',
			'1/1.8"',
			'1/1.2"',
			'2/3"',
			'1"',
		}
	),
	"motion_type": frozenset({"Entry", "Exit"}),
	"confidence": frozenset({"Certain", "Probable", "Uncertain"}),
	"lookup_source": PROVENANCE,
	"location_source": LOCATION_SOURCE,
	"lookup_confidence": CONFIDENCE,
	"location_confidence": CONFIDENCE,
	"fov_shape": frozenset({"Wedge", "360", "Polygon"}),
	"fov_source": frozenset({"Manual", "Estimated", "Surveyed", "Imported"}),
	"fov_confidence": LEVEL,
	"mount_type": frozenset({"Wall", "Pole", "Ceiling"}),
	"indoor_outdoor": frozenset({"Indoor", "Outdoor"}),
	"chart_name": frozenset(
		{
			"Camera Archive - Camera Status",
			"Camera Archive - Daily Movements",
			"Camera Archive - Movement Direction",
			"Camera Archive - Vehicles by Type",
			"Camera Archive - Cameras by Area",
		}
	),
	"camera_type": CAMERA_TYPES,
	"vehicle_type": VEHICLE_TYPES,
}


@lru_cache(maxsize=8)
def camera_catalog(language: str) -> dict[str, str]:
	if (
		not isinstance(language, str)
		or not language
		or not language.replace("-", "").replace("_", "").isalnum()
	):
		return {}
	path = Path(__file__).resolve().parents[1] / "translations" / f"{language}.csv"
	if not path.is_file():
		return {}
	with path.open(encoding="utf-8", newline="") as file:
		return {row[0]: row[1] for row in csv.reader(file) if len(row) == 2 and row[0]}


@lru_cache(maxsize=1)
def camera_contexts() -> dict[str, frozenset[str]]:
	"""Fixed field labels, descriptions and Select choices belonging to Camera DocTypes."""
	root = Path(__file__).resolve().parents[1] / "camera_archive_management" / "doctype"
	contexts = {}
	for path in root.glob("*/*.json"):
		with path.open(encoding="utf-8") as file:
			doctype = json.load(file)
		if doctype.get("doctype") != "DocType" or not doctype.get("name"):
			continue
		values = set()
		for field in doctype.get("fields", []):
			for key in ("label", "description"):
				if isinstance(field.get(key), str):
					values.add(field[key])
			if field.get("fieldtype") == "Select" and isinstance(field.get("options"), str):
				values.update(option for option in field["options"].split("\n") if option)
		contexts[doctype["name"]] = frozenset(values)
	return contexts


def camera_translation(value, lang=None, context=None):
	"""Prefer Camera's wording without replacing site Translation overrides or other apps' UI."""
	if not isinstance(value, str) or not value:
		return value
	import frappe

	language = lang or getattr(getattr(frappe, "local", None), "lang", None)
	if language:
		own = camera_catalog(str(language))
		if value in own and (not context or value in camera_contexts().get(context, ())):
			try:
				from frappe.translate import get_user_translations

				user = get_user_translations(language) or {}
			except (AttributeError, ImportError, RuntimeError):
				user = {}
			if context and f"{value}:{context}" in user:
				return user[f"{value}:{context}"]
			if value in user:
				return user[value]
			return own[value]
	if lang is not None or context is not None:
		return frappe._(value, lang=lang, context=context)
	return frappe._(value)


def boot_translations(bootinfo):
	"""Send only Camera wording that another installed app would otherwise override."""
	import frappe
	from frappe.translate import get_translations_from_apps, get_user_translations

	language = bootinfo.get("lang") or getattr(getattr(frappe, "local", None), "lang", None)
	own = camera_catalog(str(language)) if language else {}
	if not own or language == "en":
		# English is the source language. Frappe already supplies site overrides; do not
		# load the app catalogs again just to add thousands of identity entries to boot.
		bootinfo["camera_archive_translations"] = {}
		return
	apps = get_translations_from_apps(language) or {}
	try:
		user = get_user_translations(language) or {}
	except (AttributeError, RuntimeError):
		user = {}
	bootinfo["camera_archive_translations"] = {
		key: value for key, value in own.items() if (apps.get(key) or key) != value and key not in user
	}
	# Native controls translate labels/options with the DocType as context. Add only Camera's
	# shipped fields to those contexts; leave generic keys and other apps' UI untouched.
	messages = bootinfo.get("__messages") or {}
	bootinfo["__messages"] = messages
	for context, values in camera_contexts().items():
		for key in values:
			if key not in own or key in user:
				continue
			context_key = f"{key}:{context}"
			if context_key not in user and (
				(apps.get(key) or key) != own[key] or apps.get(context_key) not in (None, "", own[key])
			):
				messages[context_key] = own[key]


def display_value(field: str, value):
	if not isinstance(value, str) or value not in VALUES.get(field, ()):
		return value
	return camera_translation(value)


def reference_type(doctype: str, value):
	field = {"Camera Type": "camera_type", "Vehicle Type": "vehicle_type"}.get(doctype, "")
	return display_value(field, value)


def reference_name(doctype: str, value):
	"""Resolve an exact translated seeded name to its canonical identifier, not arbitrary names."""
	field = {"Camera Type": "camera_type", "Vehicle Type": "vehicle_type"}.get(doctype)
	if not field or not isinstance(value, str):
		return value
	if value in VALUES[field]:
		return value
	folded = value.casefold()
	return next(
		(name for name in sorted(VALUES[field]) if reference_type(doctype, name).casefold() == folded), value
	)


def provenance(value):
	return display_value("lookup_source", value)


def group_value(field: str, value):
	return display_value(field, value)
