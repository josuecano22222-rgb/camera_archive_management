from __future__ import annotations

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import map as map_api


class TestCameraCredentialAccess(IntegrationTestCase):
	"""Credential values are plain text at field level zero and follow Camera permissions."""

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
		self.addCleanup(frappe.delete_doc, "Camera", camera.name, force=True, ignore_permissions=True)
		return camera

	def test_camera_readers_can_read_plaintext_values_but_not_restricted_profile_metadata(self):
		original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, original_user)
		camera = self._camera_with_credentials()

		frappe.set_user("cam-viewer@example.invalid")
		with patch.object(frappe, "get_roles", return_value=["CAM Viewer"]):
			camera.apply_fieldlevel_read_permissions()
		self.assertEqual(camera.username, "CAMERA_TEST_USERNAME")
		self.assertEqual(camera.password, "CAMERA_TEST_PASSWORD")
		self.assertEqual(camera.secondary_secret, "CAMERA_TEST_SECONDARY")
		for fieldname in ("credential_label", "credentials_active", "last_rotated_at", "credential_notes"):
			self.assertFalse(
				hasattr(camera, fieldname), f"{fieldname} should remain restricted profile metadata"
			)

	def test_values_are_stored_directly_in_camera_columns(self):
		frappe.set_user("Administrator")
		camera = self._camera_with_credentials()
		stored = frappe.db.get_value(
			"Camera", camera.name, ["username", "password", "secondary_secret"], as_dict=True
		)
		self.assertEqual(stored.username, "CAMERA_TEST_USERNAME")
		self.assertEqual(stored.password, "CAMERA_TEST_PASSWORD")
		self.assertEqual(stored.secondary_secret, "CAMERA_TEST_SECONDARY")

	def test_camera_operator_can_update_values_but_profile_metadata_remains_restricted(self):
		original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, original_user)
		camera = self._camera_with_credentials()
		profile_fields = ["credential_label", "credentials_active", "last_rotated_at", "credential_notes"]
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

		values = frappe.db.get_value(
			"Camera", camera.name, ["username", "password", "secondary_secret"], as_dict=True
		)
		self.assertEqual(values.username, "UPDATED_CAMERA_USERNAME")
		self.assertEqual(values.password, "UPDATED_CAMERA_PASSWORD")
		self.assertEqual(values.secondary_secret, "UPDATED_CAMERA_SECONDARY")
		self.assertEqual(
			frappe.db.get_value("Camera", camera.name, profile_fields, as_dict=True), profile_before
		)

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
