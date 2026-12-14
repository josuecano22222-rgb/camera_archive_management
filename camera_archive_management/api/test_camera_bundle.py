from __future__ import annotations

import io
import json
import zipfile

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api.camera_bundle import (
	_read_bundle,
	build_camera_bundle,
	import_camera_bundle_content,
)


class TestCameraBundle(IntegrationTestCase):
	def _camera(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": f"Bundle test {frappe.generate_hash(length=8)}",
				"status": "Active",
				"latitude": "52.3",
				"longitude": "4.9",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
				"username": "BUNDLE_SECRET_USERNAME",
				"password": "BUNDLE_SECRET_PASSWORD",
				"secondary_secret": "BUNDLE_SECRET_SECONDARY",
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Camera", camera.name, force=True, ignore_permissions=True)
		return camera

	def test_bundle_export_omits_restricted_credentials_and_imports_private_files(self):
		frappe.set_user("Administrator")
		camera = self._camera()
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "bundle-test.txt",
				"content": b"camera attachment bytes",
				"is_private": 1,
				"attached_to_doctype": "Camera",
				"attached_to_name": camera.name,
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "File", file_doc.name, force=True, ignore_permissions=True)

		bundle = build_camera_bundle(camera.name)
		with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
			manifest = json.loads(archive.read("manifest.json"))
		self.assertNotIn("username", manifest["camera"])
		self.assertNotIn("password", manifest["camera"])
		self.assertNotIn("secondary_secret", manifest["camera"])

		# Even a hand-crafted bundle cannot import permission-level-1 values.
		manifest["camera"]["password"] = "INJECTED_BUNDLE_SECRET"
		manifest["camera"]["username"] = "INJECTED_BUNDLE_USERNAME"
		buffer = io.BytesIO()
		with zipfile.ZipFile(io.BytesIO(bundle)) as original, zipfile.ZipFile(
			buffer, "w", compression=zipfile.ZIP_DEFLATED
		) as rebuilt:
			rebuilt.writestr("manifest.json", json.dumps(manifest))
			for name in original.namelist():
				if name != "manifest.json":
					rebuilt.writestr(name, original.read(name))

		new_camera_name = import_camera_bundle_content(buffer.getvalue())
		self.addCleanup(
			frappe.delete_doc, "Camera", new_camera_name, force=True, ignore_permissions=True
		)
		self.assertFalse(frappe.db.get_value("Camera", new_camera_name, "password"))
		self.assertFalse(frappe.db.get_value("Camera", new_camera_name, "username"))

		new_files = frappe.get_all(
			"File",
			filters={"attached_to_doctype": "Camera", "attached_to_name": new_camera_name},
			fields=["name", "file_url", "is_private", "folder"],
			limit=0,
		)
		self.assertEqual(len(new_files), 1)
		self.assertTrue(new_files[0].is_private)
		self.assertTrue(new_files[0].folder)
		content = frappe.get_doc("File", new_files[0].name).get_content()
		if isinstance(content, str):
			content = content.encode("utf-8")
		self.assertEqual(content, b"camera attachment bytes")

	def test_bundle_parser_rejects_path_traversal(self):
		buffer = io.BytesIO()
		manifest = {
			"format": "camera-archive-bundle",
			"version": 1,
			"camera": {"doctype": "Camera"},
			"attachments": [],
		}
		with zipfile.ZipFile(buffer, "w") as archive:
			archive.writestr("manifest.json", json.dumps(manifest))
			archive.writestr("../outside.txt", "not allowed")
		with self.assertRaises(frappe.ValidationError):
			_read_bundle(buffer.getvalue())
