from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase


class TestCAMGeoSettings(IntegrationTestCase):
	def test_tile_fetch_controls_are_historical_and_read_only(self):
		settings = frappe.new_doc("CAM Geo Settings")
		self.assertFalse(settings.enable_online_tile_fetch)
		self.assertFalse(settings.allow_tile_cache_write)
		for fieldname in (
			"enable_online_tile_fetch",
			"allow_tile_cache_write",
			"tile_connect_timeout_seconds",
			"tile_read_timeout_seconds",
			"local_tile_path",
		):
			with self.subTest(fieldname=fieldname):
				self.assertTrue(settings.meta.get_field(fieldname).read_only)

	def test_legacy_tile_values_are_preserved_without_camera_validation(self):
		settings = frappe.new_doc("CAM Geo Settings")
		settings.allow_tile_cache_write = 1
		settings.tile_connect_timeout_seconds = 0
		settings.tile_read_timeout_seconds = 6
		settings.local_tile_mode = "Tile folder"
		settings.local_tile_path = "my tiles"
		settings.validate()
		self.assertEqual(settings.local_tile_path, "my tiles")

	def test_motion_event_defaults_and_nearby_radius_bounds(self):
		settings = frappe.new_doc("CAM Geo Settings")
		self.assertEqual(settings.default_motion_importance, "Medium")
		self.assertTrue(settings.enable_nearby_camera_alerts)
		self.assertEqual(settings.nearby_camera_radius, 500)
		settings.nearby_camera_radius = 0
		settings.validate()
		settings.nearby_camera_radius = 100000
		settings.validate()
		for invalid_value in (-1, 100001):
			with self.subTest(value=invalid_value):
				settings.nearby_camera_radius = invalid_value
				with self.assertRaises(frappe.ValidationError):
					settings.validate()
