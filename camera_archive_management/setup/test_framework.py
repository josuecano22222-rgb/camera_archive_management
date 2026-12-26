"""Standalone tests for the v15-to-v16 framework-only bootstrap."""

from __future__ import annotations

import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from camera_archive_management.setup import framework


class TestFrameworkBootstrap(unittest.TestCase):
	def setUp(self):
		self.frappe = ModuleType("frappe")
		self.frappe.__path__ = []
		self.frappe.flags = SimpleNamespace(in_migrate=False, in_patch=False)
		self.frappe.clear_cache = Mock()
		self.model = ModuleType("frappe.model")
		self.model.__path__ = []
		self.sync = ModuleType("frappe.model.sync")
		self.sync.sync_for = Mock()
		patcher = patch.dict(
			sys.modules,
			{"frappe": self.frappe, "frappe.model": self.model, "frappe.model.sync": self.sync},
		)
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_only_frappe_is_synced_in_migration_mode(self):
		def sync(app):
			self.assertEqual(app, "frappe")
			self.assertTrue(self.frappe.flags.in_migrate)
			self.assertTrue(self.frappe.flags.in_patch)
			self.frappe.clear_cache.assert_called_once_with()

		self.sync.sync_for.side_effect = sync
		framework.sync_frappe_core()
		self.assertFalse(self.frappe.flags.in_migrate)
		self.assertFalse(self.frappe.flags.in_patch)
		self.sync.sync_for.assert_called_once_with("frappe")

	def test_migration_mode_is_restored_after_failure(self):
		self.frappe.flags.in_migrate = True
		self.frappe.flags.in_patch = True
		self.sync.sync_for.side_effect = RuntimeError("schema")
		with self.assertRaisesRegex(RuntimeError, "schema"):
			framework.sync_frappe_core()
		self.assertTrue(self.frappe.flags.in_migrate)
		self.assertTrue(self.frappe.flags.in_patch)


if __name__ == "__main__":
	unittest.main()
