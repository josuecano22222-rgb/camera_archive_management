from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api.accounts import get_account_cameras


class TestCameraAccount(IntegrationTestCase):
	def _delete_if_exists(self, doctype: str, name: str) -> None:
		if frappe.db.exists(doctype, name):
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)

	def _clear_camera_city(self, camera_name: str) -> None:
		if frappe.db.exists("Camera", camera_name):
			camera = frappe.get_doc("Camera", camera_name)
			camera.city = None
			camera.street = None
			camera.save(ignore_permissions=True)

	def _get_or_create_governorate(self, country: str, governorate_name: str) -> str:
		rows = frappe.get_all(
			"CAM Governorate",
			filters={"country": country, "governorate_name": governorate_name},
			pluck="name",
			limit=1,
		)
		if rows:
			return rows[0]
		doc = frappe.get_doc(
			{"doctype": "CAM Governorate", "country": country, "governorate_name": governorate_name}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "CAM Governorate", doc.name)
		return doc.name

	def _get_or_create_city(self, governorate: str, city_name: str) -> str:
		rows = frappe.get_all(
			"CAM City", filters={"governorate": governorate, "city_name": city_name}, pluck="name", limit=1
		)
		if rows:
			return rows[0]
		doc = frappe.get_doc(
			{"doctype": "CAM City", "governorate": governorate, "city_name": city_name}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "CAM City", doc.name)
		return doc.name

	def _get_or_create_street(self, city: str, street_name: str) -> str:
		rows = frappe.get_all(
			"CAM Street", filters={"city": city, "street_name": street_name}, pluck="name", limit=1
		)
		if rows:
			return rows[0]
		doc = frappe.get_doc({"doctype": "CAM Street", "city": city, "street_name": street_name}).insert(
			ignore_permissions=True
		)
		self.addCleanup(self._delete_if_exists, "CAM Street", doc.name)
		return doc.name

	def test_camera_selecting_a_street_fills_city_governorate_and_country(self):
		country = frappe.db.get_value("Country", "Netherlands", "name")
		self.assertTrue(country, "Expected standard Country records to be installed")
		suffix = frappe.generate_hash(length=10)
		governorate = frappe.get_doc(
			{
				"doctype": "CAM Governorate",
				"country": country,
				"governorate_name": f"Cascade Province {suffix}",
			}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "CAM Governorate", governorate.name)
		city = frappe.get_doc(
			{
				"doctype": "CAM City",
				"governorate": governorate.name,
				"city_name": f"Cascade City {suffix}",
			}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "CAM City", city.name)
		street = frappe.get_doc(
			{"doctype": "CAM Street", "city": city.name, "street_name": f"Cascade Street {suffix}"}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "CAM Street", street.name)
		self.assertEqual(city.country, country)
		self.assertEqual(street.country, country)
		self.assertEqual(street.governorate, governorate.name)
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": f"Cascade camera {suffix}",
				"status": "Active",
				"street": street.name,
				"latitude": "52.5",
				"longitude": "5.7",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "Camera", camera.name)
		stored = frappe.db.get_value(
			"Camera", camera.name, ["country", "province", "city", "street"], as_dict=True
		)
		self.assertEqual(stored.country, country)
		self.assertEqual(stored.province, governorate.name)
		self.assertEqual(stored.city, city.name)
		self.assertEqual(stored.street, street.name)

	def test_one_account_has_independent_cameras_in_multiple_locations(self):
		suffix = frappe.generate_hash(length=10)
		category = frappe.get_doc(
			{"doctype": "Camera Category", "category_name": f"Outdoor {suffix}"}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "Camera Category", category.name)
		camera_type = frappe.get_doc({"doctype": "Camera Type", "type_name": f"IP Type {suffix}"}).insert(
			ignore_permissions=True
		)
		self.addCleanup(self._delete_if_exists, "Camera Type", camera_type.name)

		account = frappe.get_doc(
			{"doctype": "Camera Account", "account_name": f"Multi-location {suffix}"}
		).insert(ignore_permissions=True)
		self.addCleanup(self._delete_if_exists, "Camera Account", account.name)

		locations = [
			("Netherlands", "Flevoland", "Dronten", "52.525", "5.718"),
			("Netherlands", "North Holland", "Amsterdam", "52.367", "4.904"),
			("Germany", "Bavaria", "Munich", "48.137", "11.576"),
			("France", "Île-de-France", "Paris", "48.857", "2.352"),
			("Belgium", "Antwerp", "Antwerp", "51.219", "4.402"),
		]
		cameras = []
		for index, (country, governorate_name, city_name, latitude, longitude) in enumerate(
			locations, start=1
		):
			country = frappe.db.get_value("Country", country, "name")
			self.assertTrue(country, f"Missing standard Country record for {locations[index - 1][0]}")
			governorate = self._get_or_create_governorate(country, governorate_name)
			city = self._get_or_create_city(governorate, city_name)
			street = self._get_or_create_street(city, "Main Street") if index == 1 else None
			camera = frappe.get_doc(
				{
					"doctype": "Camera",
					"naming_series": "CAM-.####",
					"camera_name": f"Camera {index:03} {suffix}",
					"account": account.name,
					"camera_category": category.name,
					"camera_type": camera_type.name,
					"configuration_type": ("Registration-based", "IP-based", "Email-based")[(index - 1) % 3],
					"status": "Active" if index != 2 else "Maintenance",
					"importance": "High" if index == 3 else "Medium",
					"country": country,
					"province": governorate,
					"city": city,
					"street": street,
					"address": f"{index} Main Street",
					"latitude": latitude,
					"longitude": longitude,
					"camera_photos_json": "[]",
					"nearby_cameras": [],
				}
			).insert(ignore_permissions=True)
			self.addCleanup(self._delete_if_exists, "Camera", camera.name)
			cameras.append(camera)

		self.assertEqual(frappe.db.count("Camera", {"account": account.name}), 5)
		self.assertEqual(
			{row.city for row in get_account_cameras(account.name)},
			{"Dronten", "Amsterdam", "Munich", "Paris", "Antwerp"},
		)
		self.assertEqual(len(get_account_cameras(account.name, country="Netherlands")), 2)
		self.assertEqual(len(get_account_cameras(account.name, category=category.name)), 5)
		self.assertEqual(len(get_account_cameras(account.name, status="Maintenance")), 1)
		self.assertEqual(len(get_account_cameras(account.name, city="Paris")), 1)
		self.assertEqual(len(get_account_cameras(account.name, priority="High")), 1)
		initial_account_cameras = get_account_cameras(account.name)
		self.assertEqual(
			next(row for row in initial_account_cameras if row.name == cameras[0].name).street, "Main Street"
		)
		self.assertEqual(len(get_account_cameras(account.name, type=camera_type.name)), 5)

		# Editing one record updates only its coordinates/address.
		first = frappe.get_doc("Camera", cameras[0].name)
		new_city = self._get_or_create_city(first.province, "Lelystad")
		first.latitude, first.longitude, first.city = "52.600", "5.800", new_city
		first.street = None
		first.location = None
		first.save(ignore_permissions=True)
		self.addCleanup(self._clear_camera_city, cameras[0].name)
		first_city_ref = frappe.db.get_value("Camera", cameras[0].name, "city")
		second_city_ref = frappe.db.get_value("Camera", cameras[1].name, "city")
		self.assertEqual(frappe.db.get_value("CAM City", first_city_ref, "city_name"), "Lelystad")
		self.assertEqual(frappe.db.get_value("CAM City", second_city_ref, "city_name"), "Amsterdam")
		self.assertEqual(frappe.db.get_value("Camera", cameras[1].name, "latitude"), "52.367")

		# Deleting one device leaves its parent and every sibling camera intact.
		frappe.delete_doc("Camera", cameras[3].name, force=True, ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Camera Account", account.name))
		self.assertEqual(frappe.db.count("Camera", {"account": account.name}), 4)
