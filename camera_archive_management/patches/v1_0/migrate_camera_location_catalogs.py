"""Normalize legacy Camera location strings into the linked CAM place catalog."""

from __future__ import annotations

import frappe
from frappe import _

from camera_archive_management.utils.database import fold


def _key(value: str | None) -> str:
	"""Compare names as the catalog does, which has no second record for "Zurich" beside "Zürich"."""
	return fold(" ".join((value or "").split()))


def _location_doc(doctype: str, **values):
	return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)


def execute() -> None:
	if not frappe.db.table_exists("Camera"):
		return
	if not all(frappe.db.has_column("Camera", field) for field in ("country", "province", "city", "street")):
		frappe.throw(
			_("Camera location reference fields are missing after model sync; no locations were migrated."),
			frappe.ValidationError,
		)

	countries = frappe.get_all("Country", fields=["name"], limit=0)
	country_by_key = {_key(row.name): row.name for row in countries if row.name}
	cameras = frappe.get_all(
		"Camera", fields=["name", "country", "province", "city"], order_by="name asc", limit=0
	)

	unmatched_countries = sorted(
		{row.country.strip() for row in cameras if row.country and _key(row.country) not in country_by_key}
	)
	missing_country_for_child = sorted(
		row.name for row in cameras if (row.province or row.city) and not row.country
	)
	if unmatched_countries or missing_country_for_child:
		details = []
		if unmatched_countries:
			details.append(
				_("country values not found in the standard Country list: {0}").format(
					", ".join(unmatched_countries)
				)
			)
		if missing_country_for_child:
			details.append(
				_("Camera records with Governorate/City but no Country: {0}").format(
					", ".join(missing_country_for_child[:20])
				)
			)
		frappe.throw(
			_(
				"Resolve legacy Camera locations before migration ({0}). Existing values were retained."
			).format("; ".join(details)),
			frappe.ValidationError,
		)

	governorates = frappe.get_all("CAM Governorate", fields=["name", "country", "governorate_name"], limit=0)
	governorate_by_name = {row.name: row for row in governorates}
	governorate_by_location = {(_key(row.country), _key(row.governorate_name)): row for row in governorates}
	cities = frappe.get_all("CAM City", fields=["name", "country", "governorate", "city_name"], limit=0)
	city_by_name = {row.name: row for row in cities}
	city_by_location = {(row.governorate, _key(row.city_name)): row for row in cities}

	created_governorates = 0
	created_cities = 0
	updated_cameras = 0
	for camera in cameras:
		country_name = country_by_key.get(_key(camera.country)) if camera.country else None
		province_value = (camera.province or "").strip()
		city_value = (camera.city or "").strip()
		governorate = governorate_by_name.get(province_value)
		city = city_by_name.get(city_value)

		if city:
			if governorate and governorate.name != city.governorate:
				frappe.throw(
					_(
						"Camera {0} has a City and Governorate that do not match; its old values were retained."
					).format(camera.name),
					frappe.ValidationError,
				)
			governorate = governorate_by_name.get(city.governorate)
			country_name = city.country
		elif province_value:
			if governorate:
				if country_name and governorate.country != country_name:
					frappe.throw(
						_("Camera {0} has a Governorate linked to a different Country.").format(camera.name),
						frappe.ValidationError,
					)
				country_name = governorate.country
			else:
				location_key = (_key(country_name), _key(province_value))
				governorate = governorate_by_location.get(location_key)
				if not governorate:
					governorate = _location_doc(
						"CAM Governorate",
						governorate_name=province_value,
						country=country_name,
					)
				governorate_by_name[governorate.name] = governorate
				governorate_by_location[location_key] = governorate
				created_governorates += 1

		if city_value and not city:
			if not governorate:
				frappe.throw(
					_(
						"Camera {0} has a City without a valid Governorate; its old values were retained."
					).format(camera.name),
					frappe.ValidationError,
				)
			city_key = (governorate.name, _key(city_value))
			city = city_by_location.get(city_key)
			if not city:
				city = _location_doc(
					"CAM City",
					city_name=city_value,
					governorate=governorate.name,
					country=governorate.country,
				)
				city_by_name[city.name] = city
				city_by_location[city_key] = city
				created_cities += 1

		province_name = city.governorate if city else governorate.name if governorate else None
		if city:
			country_name = city.country
		updates = {
			"country": country_name,
			"province": province_name,
			"city": city.name if city else None,
		}
		if any((camera.get(field) or None) != value for field, value in updates.items()):
			frappe.db.set_value("Camera", camera.name, updates, update_modified=False)
			updated_cameras += 1

	frappe.clear_cache(doctype="Camera")
	frappe.logger("camera_archive_management.location_catalogs").info(
		"Migrated Camera location references: %s Governorates created, %s Cities created, %s Cameras normalized.",
		created_governorates,
		created_cities,
		updated_cameras,
	)
