"""Standalone contracts for the Camera-only read bridge to required Siraj geography."""

from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from camera_archive_management.geo import siraj


class PermissionErrorForTest(Exception):
	pass


def _throw(message, exception=ValueError):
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
			get_installed_apps=Mock(return_value=["siraj_research"]),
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

	def test_minimum_release_is_enforced_but_newer_versions_are_accepted(self):
		for value in (None, "", "2.9.6", "2.13.9", "2.14.0-rc1", "2.15.0-rc1", "invalid"):
			with self.subTest(value=value):
				self.assertFalse(siraj.version_supported(value))
		for value in ("2.14.0", "v2.14.0", "2.14.0+build.1", "2.14.1", "2.15.0", "3.0.0"):
			with self.subTest(value=value):
				self.assertTrue(siraj.version_supported(value))

	def test_migration_fails_before_patches_for_missing_or_old_siraj(self):
		self.frappe.get_installed_apps.return_value = []
		with self.assertRaisesRegex(ValueError, "Install Siraj Research"):
			siraj.ensure_minimum_version()
		self.frappe.get_installed_apps.return_value = ["siraj_research"]
		with patch.object(siraj, "module", return_value=SimpleNamespace(__version__="2.9.6")):
			with self.assertRaisesRegex(ValueError, "found 2.9.6"):
				siraj.ensure_minimum_version()
		with patch.object(siraj, "module", return_value=SimpleNamespace(__version__="2.14.0")):
			siraj.ensure_minimum_version()

	def test_layer_names_are_copied_from_siraj_not_archive_data(self):
		catalog = {"standard": {"label": "Standard"}, "hybrid": {"label": "Hybrid"}}
		with patch.object(siraj, "module", return_value=SimpleNamespace(layers=lambda: catalog)):
			result = siraj.layer_names()
			self.assertEqual(result, {"standard": "Standard", "hybrid": "Hybrid", "local": "Local map"})
			self.assertIsNot(result, catalog)
			catalog.clear()
			self.assertEqual(siraj.layer_names(), {"local": "Local map"})


if __name__ == "__main__":
	unittest.main()
