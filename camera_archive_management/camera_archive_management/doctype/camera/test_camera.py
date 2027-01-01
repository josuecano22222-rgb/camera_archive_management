from __future__ import annotations

from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from PIL import Image

from camera_archive_management.camera_archive_management.doctype.camera.camera import _gallery_items
from camera_archive_management.utils.ports import normalize_ports, parse_ports


def _test_png() -> bytes:
	"""Use valid image bytes so sites with JPEG EXIF stripping don't reject fixture uploads."""
	buffer = BytesIO()
	Image.new("RGB", (2, 2), color=(12, 34, 56)).save(buffer, format="PNG")
	return buffer.getvalue()


class TestCamera(IntegrationTestCase):
	def test_gallery_requires_one_main_image_and_contiguous_order(self):
		valid = [
			{
				"url": "/private/files/one.jpg",
				"caption": "One",
				"description": "",
				"is_primary": True,
				"sort_order": 0,
			}
		]
		self.assertEqual(_gallery_items(valid)[0]["is_primary"], True)
		with self.assertRaises(frappe.ValidationError):
			_gallery_items([*valid, {**valid[0], "url": "/private/files/two.jpg", "sort_order": 1}])
		with self.assertRaises(frappe.ValidationError):
			_gallery_items([{**valid[0], "sort_order": 2}])

	def test_gallery_has_no_artificial_image_count_cap(self):
		photos = [
			{
				"url": f"/private/files/camera-{index}.jpg",
				"caption": "",
				"description": "",
				"is_primary": index == 0,
				"sort_order": index,
			}
			for index in range(51)
		]
		self.assertEqual(len(_gallery_items(photos)), 51)

	def test_gallery_syncs_primary_image_from_json(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Gallery main image test",
				"status": "Active",
				"camera_photos_json": '[{"url":"/private/files/main.webp","caption":"Main","description":"","is_primary":true,"sort_order":0}]',
			}
		)
		camera.name = "CAM-GALLERY-TEST"
		file_doc = frappe._dict(file_url="/private/files/main.webp", file_name="main.webp")
		with patch.object(frappe, "get_all", return_value=[file_doc]):
			camera._validate_image_gallery()
		self.assertEqual(camera.primary_image, "/private/files/main.webp")

	def test_credential_profile_requires_at_least_one_credential_value(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Credential profile validation test",
				"status": "Active",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
				"credential_label": "Main account",
			}
		)
		with self.assertRaises(frappe.ValidationError):
			camera.validate()
		camera.username = "operator"
		camera.validate()

	def test_camera_files_are_private_and_retained_on_gallery_removal(self):
		frappe.set_user("Administrator")
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": f"Attachment lifecycle {frappe.generate_hash(length=8)}",
				"status": "Active",
				"ip_address": "192.0.2.10",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Camera", camera.name, force=True, ignore_permissions=True)

		image_bytes = _test_png()
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "camera-lifecycle.png",
				"content": image_bytes,
				"is_private": 1,
				"attached_to_doctype": "Camera",
				"attached_to_name": camera.name,
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "File", file_doc.name, force=True, ignore_permissions=True)
		self.assertTrue(file_doc.is_private)
		first_folder = file_doc.folder

		camera.camera_photos_json = frappe.as_json(
			[
				{
					"url": file_doc.file_url,
					"caption": "Lifecycle",
					"description": "",
					"is_primary": True,
					"sort_order": 0,
				}
			]
		)
		camera.save(ignore_permissions=True)
		camera.ip_address = "192.0.2.11"
		camera.save(ignore_permissions=True)
		updated_file = frappe.get_doc("File", file_doc.name)
		self.assertEqual(updated_file.folder, first_folder, "The address must not decide the folder name")
		self.assertTrue(updated_file.is_private)
		self.assertEqual(updated_file.get_content(), image_bytes)

		camera.camera_photos_json = "[]"
		camera.save(ignore_permissions=True)
		self.assertTrue(
			frappe.db.exists("File", file_doc.name), "Gallery removal must not delete the native File"
		)

		camera.camera_photos_json = frappe.as_json(
			[
				{
					"url": file_doc.file_url,
					"caption": "Lifecycle",
					"description": "",
					"is_primary": True,
					"sort_order": 0,
				}
			]
		)
		camera.save(ignore_permissions=True)
		frappe.delete_doc("File", file_doc.name, force=True, ignore_permissions=True)
		reloaded = frappe.get_doc("Camera", camera.name)
		self.assertEqual(reloaded.camera_photos_json, "[]")
		self.assertFalse(reloaded.primary_image)

	def test_camera_duplicate_copies_gallery_file_to_new_camera_relationship(self):
		frappe.set_user("Administrator")
		source = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": f"Attachment source {frappe.generate_hash(length=8)}",
				"status": "Active",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Camera", source.name, force=True, ignore_permissions=True)
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "camera-duplicate.png",
				"content": _test_png(),
				"is_private": 1,
				"attached_to_doctype": "Camera",
				"attached_to_name": source.name,
			}
		).insert(ignore_permissions=True)

		photo = {
			"url": file_doc.file_url,
			"caption": "Source",
			"description": "",
			"is_primary": True,
			"sort_order": 0,
		}
		source.camera_photos_json = frappe.as_json([photo])
		source.save(ignore_permissions=True)
		duplicate = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": f"Duplicate {frappe.generate_hash(length=8)}",
				"status": "Active",
				"camera_photos_json": frappe.as_json([photo]),
				"nearby_cameras": [],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Camera", duplicate.name, force=True, ignore_permissions=True)

		photos = frappe.parse_json(duplicate.camera_photos_json)
		self.assertEqual(len(photos), 1)
		new_files = frappe.get_all(
			"File",
			filters={"attached_to_doctype": "Camera", "attached_to_name": duplicate.name},
			fields=["name", "file_url", "is_private"],
			limit=0,
		)
		self.assertEqual(len(new_files), 1)
		self.assertTrue(new_files[0].is_private)
		self.assertEqual(photos[0]["url"], new_files[0].file_url)

	def test_camera_without_credentials_stays_valid(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "No credentials validation test",
				"status": "Active",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		)
		camera.validate()
		self.assertFalse(camera.username)
		self.assertFalse(camera.password)

	def test_rejects_out_of_range_wgs84_coordinates(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Coordinate validation test",
				"status": "Active",
				"latitude": "91",
				"longitude": "4.9",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			camera.validate()

	def test_coordinate_data_fields_preserve_long_decimal_strings(self):
		latitude = "52.123456789012345678901234567890"
		longitude = "4.987654321098765432109876543210"
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Exact coordinate precision test",
				"status": "Active",
				"latitude": latitude,
				"longitude": longitude,
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		).insert(ignore_permissions=True)
		reloaded = frappe.get_doc("Camera", camera.name)
		self.assertEqual(reloaded.latitude, latitude)
		self.assertEqual(reloaded.longitude, longitude)
		location = frappe.parse_json(reloaded.location)
		self.assertEqual(location["type"], "FeatureCollection")
		self.assertIn(f"[{longitude},{latitude}]", reloaded.location)
		self.assertEqual(location["features"][0]["properties"]["point_type"], "marker")

	def test_camera_point_is_normalized_for_frappe_geolocation_without_touching_address(self):
		address = "User-entered address"
		location = '{"type":"Point","coordinates":[4.9,52.3]}'
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Manual location test",
				"status": "Active",
				"address": address,
				"location": location,
				"latitude": "52.3",
				"longitude": "4.9",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		)
		camera.validate()
		camera.before_save()
		self.assertEqual(camera.address, address)
		parsed = frappe.parse_json(camera.location)
		self.assertEqual(parsed["type"], "FeatureCollection")
		self.assertEqual(parsed["features"][0]["properties"]["point_type"], "marker")
		self.assertEqual(camera.location.count("FeatureCollection"), 1)

	def _port_test_camera(self, **values):
		values.update(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Port field test",
				"status": "Active",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		)
		return frappe.get_doc(values)

	def test_port_accepts_multiple_ports_and_stores_them_in_ascending_order(self):
		camera = self._port_test_camera(port="8080, 80\n443")
		camera.validate()
		self.assertEqual(camera.port, "80, 443, 8080")

	def test_port_accepts_a_single_port_in_any_form(self):
		for value in (554, "554", " 554 "):
			with self.subTest(port=value):
				camera = self._port_test_camera(port=value)
				camera.validate()
				self.assertEqual(camera.port, "554")

	def test_port_rejects_invalid_entries(self):
		for value in ("0", "65536", "abc", "80, 80", "80;80", "-80", "80.5"):
			with self.subTest(port=value):
				camera = self._port_test_camera(port=value)
				with self.assertRaises(frappe.ValidationError):
					camera.validate()

	def test_port_rejects_more_ports_than_the_field_allows(self):
		ports = ", ".join(str(port) for port in range(1, 34))
		camera = self._port_test_camera(port=ports)
		with self.assertRaises(frappe.ValidationError):
			camera.validate()

	def test_port_helpers_parse_and_normalize(self):
		self.assertEqual(parse_ports("80 443\n8080,443"), [80, 443, 8080])
		self.assertEqual(normalize_ports("8080,80"), "80, 8080")
		self.assertEqual(normalize_ports(None), "")
		self.assertEqual(parse_ports(None), [])
