"""Records for integration tests. Every test class runs in a transaction that is rolled back."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from unittest.mock import patch

import frappe

_counter = 0


@contextmanager
def site_timezone(zone: str):
	"""Run with another time zone in System Settings, which a fresh test site cannot save as a form."""
	previous = frappe.db.get_single_value("System Settings", "time_zone")
	_set_site_timezone(zone)
	try:
		yield
	finally:
		_set_site_timezone(previous)


def _set_site_timezone(zone: str | None) -> None:
	frappe.db.set_single_value("System Settings", "time_zone", zone)
	# Each process keeps its own copy, which the shared cache only invalidates a moment later.
	frappe.client_cache.delete_value(frappe.get_document_cache_key("System Settings", "System Settings"))
	frappe.local.system_settings = None


def count_queries(action: Callable) -> int:
	"""Run ``action`` and return how many statements it sent to the database."""
	statements = []
	original = frappe.db.sql

	def counting(query, *args, **kwargs):
		statements.append(str(query))
		return original(query, *args, **kwargs)

	with patch.object(frappe.db, "sql", counting):
		action()
	return len(statements)


def load_meta(*doctypes: str) -> None:
	"""Load the metadata first, because a test that replaces ``frappe.get_list`` would count its queries."""
	for doctype in doctypes:
		frappe.get_meta(doctype)


def unique(prefix: str) -> str:
	"""Return a name that no earlier call in this process returned."""
	global _counter
	_counter += 1
	return f"{prefix} {frappe.generate_hash(length=6)}-{_counter}"


def make_user(*roles: str) -> str:
	email = f"{frappe.generate_hash(length=10)}@example.com"
	user = frappe.get_doc(
		{"doctype": "User", "email": email, "first_name": "CAM test", "send_welcome_email": 0}
	)
	user.flags.no_welcome_mail = True
	user.insert(ignore_permissions=True)
	user.add_roles(*roles)
	return email


def allow_only(user: str, doctype: str, name: str) -> None:
	"""Give the user a User Permission, so other records of the DocType are out of reach."""
	frappe.get_doc(
		{
			"doctype": "User Permission",
			"user": user,
			"allow": doctype,
			"for_value": name,
			"apply_to_all_doctypes": 1,
		}
	).insert(ignore_permissions=True)


def make_area(parent: str | None = None, is_group: int = 0, name: str | None = None) -> str:
	"""Compatibility name for tests: an operational area is now a CAM City."""
	country = frappe.db.exists("Country", "Netherlands") or frappe.db.get_value(
		"Country", {"code": ["in", ["NL", "nl"]]}, "name"
	)
	if not country:
		country = (
			frappe.get_doc({"doctype": "Country", "country_name": "Netherlands", "code": "nl"})
			.insert(ignore_permissions=True)
			.name
		)
	governorate = (
		parent
		if parent and frappe.db.exists("CAM Governorate", parent)
		else frappe.get_doc(
			{
				"doctype": "CAM Governorate",
				"governorate_name": unique("Test governorate"),
				"country": country,
				"is_active": 1,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	return (
		frappe.get_doc(
			{
				"doctype": "CAM City",
				"city_name": name or unique("Test city"),
				"governorate": governorate,
				"is_active": 1,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def make_dataset(**values):
	return frappe.get_doc(
		{
			"doctype": "Geo Dataset",
			"dataset_id": f"test-{frappe.generate_hash(length=10)}",
			"label": unique("Test dataset"),
			"version": "1",
			"source": "https://example.com/dataset",
			"license_id": "Test",
			"attribution": "Test data",
			**values,
		}
	).insert(ignore_permissions=True)


def make_camera(**values):
	if "area" in values:
		values["city"] = values.pop("area")
	return frappe.get_doc(
		{
			"doctype": "Camera",
			"naming_series": "CAM-.####",
			"camera_name": unique("Test camera"),
			"status": "Active",
			"latitude": "52.3",
			"longitude": "4.9",
			"camera_photos_json": "[]",
			**values,
		}
	).insert(ignore_permissions=True)


def make_vehicle(**values):
	return frappe.get_doc(
		{
			"doctype": "CAM Vehicle",
			"naming_series": "CAM-VEH-.####",
			"vehicle_name": unique("Test vehicle"),
			"status": "Active",
			**values,
		}
	).insert(ignore_permissions=True)


def make_event(camera: str, detected_at: str, submit: bool = True, **values):
	event = frappe.get_doc(
		{
			"doctype": "Motion Event",
			"naming_series": "MOT-.#####",
			"camera": camera,
			"motion_type": "Entry",
			"detected_at": detected_at,
			**values,
		}
	).insert(ignore_permissions=True)
	if submit:
		event.submit()
	return event


def amend_event(event, **changes):
	"""Cancel and correct a submitted event the way the form does it."""
	event.reload()
	event.cancel()
	amended = frappe.copy_doc(event, ignore_no_copy=True)
	amended.amended_from = event.name
	amended.docstatus = 0
	amended.update(changes)
	amended.insert(ignore_permissions=True)
	amended.submit()
	return amended


def square(west: float, south: float, size: float = 1.0) -> list:
	"""Return a closed ring in GeoJSON order, longitude first."""
	east, north = west + size, south + size
	return [[west, south], [east, south], [east, north], [west, north], [west, south]]


def make_boundary(dataset: str, code: str, *rings: list, level: int = 1, **values):
	"""Make a Geo Boundary from an outer ring and any holes."""
	geojson = frappe.as_json({"type": "Polygon", "coordinates": list(rings)}, indent=None)
	return frappe.get_doc(
		{
			"doctype": "Geo Boundary",
			"dataset": dataset,
			"boundary_code": code,
			"label": code,
			"level": level,
			"geometries": [{"geometry_role": "Resolution", "geojson": geojson, "srid": 4326}],
			**values,
		}
	).insert(ignore_permissions=True)


def make_siraj_boundary(*rings: list, label: str | None = None, country: str | None = None):
	"""Make an independent Siraj boundary; Camera links to it but never owns it."""
	code = f"cam-test-{frappe.generate_hash(length=10)}"
	dataset = frappe.get_doc(
		{
			"doctype": "Boundary Dataset",
			"code": code,
			"label_en": label or code,
			"source": "Camera Archive test",
			"license_id": "Public Domain",
			"level": 1,
		}
	).insert(ignore_permissions=True)
	geometry = {"type": "Polygon", "coordinates": list(rings)}
	return frappe.get_doc(
		{
			"doctype": "Admin Boundary",
			"dataset": dataset.name,
			"pcode": code,
			"name_en": label or code,
			"level": 1,
			"country": country,
			"geometries": [
				{"precision": "full", "srid": 4326, "geom_geojson": frappe.as_json(geometry, indent=None)}
			],
		}
	).insert(ignore_permissions=True)
