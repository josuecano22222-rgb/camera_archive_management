"""Standalone contracts for the Camera-only read bridge to required Siraj geography."""

from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from camera_archive_management.geo import siraj


class PermissionErrorForTest(Exception):
	pass


def _throw(message, exception):
	raise exception(message)


class TestSirajBridge(unittest.TestCase):
	def setUp(self):
		self.session = SimpleNamespace(user="camera@example.test")
		self.local = SimpleNamespace(session=self.session, user_perms={"Camera": True})
		self.frappe = SimpleNamespace(
			session=self.session,
			local=self.local,
			_=lambda value: value,
			has_permission=Mock(return_value=False),
			throw=Mock(side_effect=_throw),
			PermissionError=PermissionErrorForTest,
		)
		self.frappe_patch = patch.dict(sys.modules, {"frappe": self.frappe})
		self.frappe_patch.start()
		self.addCleanup(self.frappe_patch.stop)

	def test_guest_never_reaches_siraj(self):
		self.session.user = "Guest"
		with patch.object(siraj, "module") as module:
			with self.assertRaises(PermissionErrorForTest):
				siraj.require_camera_reader()
		module.assert_not_called()
		self.frappe.has_permission.assert_not_called()

	def test_camera_read_is_the_only_authorization(self):
		with self.assertRaises(PermissionErrorForTest):
			siraj.require_camera_reader()
		self.frappe.has_permission.assert_called_once_with("Camera", "read")
		self.frappe.has_permission.reset_mock(return_value=True)
		siraj.require_camera_reader()
		self.frappe.has_permission.assert_called_once_with("Camera", "read")

	def test_only_allowlisted_operations_can_be_called(self):
		for operation in (("search", "delete"), ("tiles", "fetch"), ("unknown", "tile")):
			with self.subTest(operation=operation), patch.object(siraj, "module") as module:
				with self.assertRaisesRegex(ValueError, "not allowed"):
					siraj.read(*operation)
			module.assert_not_called()

	def test_geography_reader_restores_identity_and_cache_after_failure(self):
		original = self.local.user_perms

		def implementation(**kwargs):
			self.assertEqual(self.session.user, "Administrator")
			self.assertIsNone(self.local.user_perms)
			self.assertEqual(kwargs, {"query": "Dronten"})
			raise RuntimeError("provider failed")

		with patch.object(siraj, "module", return_value=SimpleNamespace(search=implementation)):
			with self.assertRaisesRegex(RuntimeError, "provider failed"):
				siraj.read("search", "search", query="Dronten")
		self.assertEqual(self.session.user, "camera@example.test")
		self.assertIs(self.local.user_perms, original)
		self.frappe.has_permission.assert_called_once_with("Place", "read")

	def test_geography_reader_preserves_administrator_and_existing_place_access(self):
		original = self.local.user_perms
		self.session.user = "Administrator"
		with siraj.geography_reader():
			self.assertEqual(self.session.user, "Administrator")
			self.assertIs(self.local.user_perms, original)
		self.frappe.has_permission.assert_not_called()
		self.session.user = "place@example.test"
		self.frappe.has_permission.return_value = True
		with siraj.geography_reader():
			self.assertEqual(self.session.user, "place@example.test")
			self.assertIs(self.local.user_perms, original)
		self.frappe.has_permission.assert_called_once_with("Place", "read")

	def test_missing_dependency_and_contract_are_explicit(self):
		with patch.object(siraj, "module", side_effect=siraj.SirajUnavailable("missing")):
			with self.assertRaisesRegex(siraj.SirajUnavailable, "missing"):
				siraj.read("tiles", "tile")
		with patch.object(siraj, "module", return_value=SimpleNamespace()):
			with self.assertRaisesRegex(siraj.SirajUnavailable, "does not provide"):
				siraj.read("tiles", "tile")

	def test_layer_names_are_copied_from_siraj_not_archive_data(self):
		siraj.layer_names.cache_clear()
		catalog = {"standard": {}, "hybrid": {}}
		with patch.object(siraj, "module", return_value=SimpleNamespace(LAYERS=catalog)):
			result = siraj.layer_names()
			self.assertEqual(result, catalog)
			self.assertIsNot(result, catalog)
		siraj.layer_names.cache_clear()


if __name__ == "__main__":
	unittest.main()
