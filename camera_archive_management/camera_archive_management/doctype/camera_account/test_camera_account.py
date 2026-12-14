from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api.accounts import get_account_cameras


class TestCameraAccount(IntegrationTestCase):
	def _delete_if_exists(self, doctype: str, name: str) -> None:
		if frappe.db.exists(doctype, name):
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)

	def test_one_account_has_independent_cameras_in_multiple_locations(self):
		suffix = frappe.generate_hash(length=10)
		category = frappe.get_doc({"doctype": "Camera Category", "category_name": f"Outdoor {suffix}"}).insert(
			ignore_permissions=True
		)
		self.addCleanup(self._delete_if_exists, "Camera Category", category.name)
		camera_type = frappe.get_doc({"doctype": "Camera Type", "type_name": f"IP Type {suffix}"}).insert(
			ignore_permissions=True
		)
		self.addCleanup(self._delete_if_exists, "Camera Type", camera_type.name)

		account = frappe.get_doc({"doctype": "Camera Account", "account_name": f"Multi-location {suffix}"}).insert(
			ignore_permissions=True
		)
		self.addCleanup(self._delete_if_exists, "Camera Account", account.name)

		locations = [
			("Netherlands", "Flevoland", "Dronten", "52.525", "5.718"),
			("Netherlands", "North Holland", "Amsterdam", "52.367", "4.904"),
			("Germany", "Bavaria", "Munich", "48.137", "11.576"),
			("France", "Île-de-France", "Paris", "48.857", "2.352"),
			("Belgium", "Antwerp", "Antwerp", "51.219", "4.402"),
		]
		cameras = []
		for index, (country, province, city, latitude, longitude) in enumerate(locations, start=1):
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
					"province": province,
					"city": city,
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
		self.assertEqual(len(get_account_cameras(account.name, type=camera_type.name)), 5)

		# Editing one record updates only its coordinates/address.
		first = frappe.get_doc("Camera", cameras[0].name)
		first.latitude, first.longitude, first.city = "52.600", "5.800", "Lelystad"
		first.location = None
		first.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Camera", cameras[0].name, "city"), "Lelystad")
		self.assertEqual(frappe.db.get_value("Camera", cameras[1].name, "city"), "Amsterdam")
		self.assertEqual(frappe.db.get_value("Camera", cameras[1].name, "latitude"), "52.367")

		# Deleting one device leaves its parent and every sibling camera intact.
		frappe.delete_doc("Camera", cameras[3].name, force=True, ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Camera Account", account.name))
		self.assertEqual(frappe.db.count("Camera", {"account": account.name}), 4)
