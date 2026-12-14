from __future__ import annotations

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import map as map_api


class TestCameraCredentialAccess(IntegrationTestCase):
	"""Credential values are plain-text Data fields, restricted to System Managers."""

	def _camera_with_credentials(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": f"Credential access {frappe.generate_hash(length=10)}",
				"status": "Active",
				"latitude": "52.3",
				"longitude": "4.9",
				"camera_photos_json": "[]",
				"nearby_cameras": [],
				"credential_label": "Main account",
				"username": "CAMERA_TEST_USERNAME",
				"password": "CAMERA_TEST_PASSWORD",
				"secondary_secret": "CAMERA_TEST_SECONDARY",
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.db.delete, "__Auth", {"doctype": "Camera", "name": camera.name})
		self.addCleanup(frappe.delete_doc, "Camera", camera.name, force=True, ignore_permissions=True)
		return camera

	def test_camera_readers_cannot_read_credentials_or_profile_metadata(self):
		original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, original_user)
		camera = self._camera_with_credentials()

		frappe.set_user("cam-viewer@example.invalid")
		with patch.object(frappe, "get_roles", return_value=["CAM Viewer"]):
			camera.apply_fieldlevel_read_permissions()
		for fieldname in (
			"username",
			"password",
			"secondary_secret",
			"credential_label",
			"credentials_active",
			"last_rotated_at",
			"credential_notes",
		):
			self.assertFalse(hasattr(camera, fieldname), f"{fieldname} must be restricted to System Managers")

	def test_plain_text_credentials_are_stored_in_camera_columns(self):
		frappe.set_user("Administrator")
		camera = self._camera_with_credentials()
		stored = frappe.db.get_value(
			"Camera", camera.name, ["username", "password", "secondary_secret"], as_dict=True
		)
		self.assertEqual(stored.username, "CAMERA_TEST_USERNAME")
		self.assertEqual(stored.password, "CAMERA_TEST_PASSWORD")
		self.assertEqual(stored.secondary_secret, "CAMERA_TEST_SECONDARY")

	def test_camera_reader_list_and_export_omit_restricted_credential_fields(self):
		frappe.set_user("Administrator")
		camera = self._camera_with_credentials()
		email = f"cam-credential-viewer-{frappe.generate_hash(length=8)}@example.invalid"
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Credential Viewer",
				"send_welcome_email": 0,
				"user_type": "System User",
				"roles": [{"role": "CAM Viewer"}],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", user.name, force=True, ignore_permissions=True)
		original_user = frappe.session.user
		frappe.set_user(email)
		self.addCleanup(frappe.set_user, original_user)

		rows = frappe.get_list("Camera", filters={"name": camera.name}, fields=["*"])
		self.assertEqual(len(rows), 1)
		for fieldname in (
			"username",
			"password",
			"secondary_secret",
			"credential_label",
			"credentials_active",
			"last_rotated_at",
			"credential_notes",
		):
			self.assertNotIn(fieldname, rows[0])

		from frappe.core.doctype.data_export.exporter import DataExporter

		exporter = DataExporter(doctype="Camera", all_doctypes=0, with_data=1)
		exporter.build_response()
		export = frappe.response["result"]
		for secret in ("CAMERA_TEST_USERNAME", "CAMERA_TEST_PASSWORD", "CAMERA_TEST_SECONDARY"):
			self.assertNotIn(secret, export)

	def test_camera_operator_cannot_change_restricted_credentials_or_profile(self):
		original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, original_user)
		camera = self._camera_with_credentials()
		profile_fields = [
			"username",
			"credential_label",
			"credentials_active",
			"last_rotated_at",
			"credential_notes",
		]
		profile_before = frappe.db.get_value("Camera", camera.name, profile_fields, as_dict=True)
		camera = frappe.get_doc("Camera", camera.name)

		frappe.set_user("cam-operator@example.invalid")
		with patch.object(frappe, "get_roles", return_value=["CAM Operator"]):
			camera.username = "UPDATED_CAMERA_USERNAME"
			camera.password = "UPDATED_CAMERA_PASSWORD"
			camera.secondary_secret = "UPDATED_CAMERA_SECONDARY"
			camera.credential_label = "UNAUTHORIZED_LABEL_CHANGE"
			camera.credentials_active = 0
			camera.last_rotated_at = "2030-01-01 00:00:00"
			camera.credential_notes = "UNAUTHORIZED_NOTES_CHANGE"
			camera.save(ignore_permissions=False)

		self.assertEqual(
			frappe.db.get_value("Camera", camera.name, profile_fields, as_dict=True), profile_before
		)
		self.assertEqual(frappe.db.get_value("Camera", camera.name, "password"), "CAMERA_TEST_PASSWORD")
		self.assertEqual(
			frappe.db.get_value("Camera", camera.name, "secondary_secret"), "CAMERA_TEST_SECONDARY"
		)

	def test_credential_updates_are_not_written_to_version_history(self):
		frappe.set_user("Administrator")
		camera = self._camera_with_credentials()
		camera.password = "VERSION_HISTORY_SECRET"
		camera.secondary_secret = "VERSION_HISTORY_SECONDARY"
		camera.save(ignore_permissions=True)

		versions = frappe.get_all(
			"Version",
			filters={"ref_doctype": "Camera", "docname": camera.name},
			fields=["data"],
			limit=0,
		)
		serialized = json.dumps([frappe.parse_json(row.data) for row in versions], sort_keys=True)
		self.assertNotIn("VERSION_HISTORY_SECRET", serialized)
		self.assertNotIn("VERSION_HISTORY_SECONDARY", serialized)
		self.assertNotIn('"password"', serialized)
		self.assertNotIn('"secondary_secret"', serialized)
		self.assertEqual(frappe.db.get_value("Camera", camera.name, "password"), "VERSION_HISTORY_SECRET")

	def test_map_payload_still_omits_credential_values(self):
		original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, original_user)
		camera = self._camera_with_credentials()
		payload = map_api.map_payload(camera=camera.name)
		serialized = json.dumps(payload, sort_keys=True)
		for secret in ("CAMERA_TEST_USERNAME", "CAMERA_TEST_PASSWORD", "CAMERA_TEST_SECONDARY"):
			self.assertNotIn(secret, serialized)
		for fieldname in ("username", "password", "secondary_secret", "credential_label"):
			self.assertNotIn(fieldname, serialized)
