from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase

APP = "camera_archive_management"


class TestAppDock(IntegrationTestCase):
	"""The shipped dock file must be imported by install/migrate and resolve to a reachable rail entry."""

	def test_dock_record_is_synced_from_the_app(self):
		self.assertTrue(frappe.db.exists("Dock", {"name": APP, "app": APP, "standard": 1}))

	def test_dock_entry_resolves_for_a_system_manager(self):
		from frappe.desk.doctype.dock.dock import drop_dock_caches, get_app_entry_set

		original_user = frappe.session.user
		self.addCleanup(frappe.set_user, original_user)
		frappe.set_user("Administrator")
		drop_dock_caches(None)
		entries = get_app_entry_set(APP)
		self.assertEqual(
			[(e["link_type"], e["link_to"], e["icon"]) for e in entries],
			[
				("Sidebar", "Camera Archive Management", "system-monitor-soft"),
				("Sidebar", "Camera Archive Map", "map"),
				("Sidebar", "Geographic Camera Management", "geo-pin-soft"),
				("Sidebar", "Camera Archive Reports", "chart"),
				("Sidebar", "Camera Archive Settings", "settings"),
				("Sidebar", "Camera Reference Catalogs", "database"),
			],
		)
