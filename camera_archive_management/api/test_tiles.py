"""Camera tile facade: authorization, validation and Siraj-owned responses."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import set_request
from werkzeug.wrappers import Response

from camera_archive_management.api import tiles
from camera_archive_management.geo import siraj
from camera_archive_management.tests.factory import make_user

PNG = b"\x89PNG\r\n\x1a\n" + b"tile"


class TestTileEndpoints(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, self.original_user)
		self.catalog = SimpleNamespace(
			__version__="2.14.0",
			layers=Mock(
				return_value={
					"standard": {
						"label": "Standard",
						"attribution": "Attribution",
						"min_zoom": 0,
						"max_zoom": 19,
					},
					"hybrid": {
						"label": "Hybrid",
						"attribution": "Attribution",
						"min_zoom": 0,
						"max_zoom": 19,
						"overlay_url": "configured",
					},
				}
			),
			active_layer=Mock(return_value={"layers": [{"key": "standard", "label": "Standard"}]}),
			provider=Mock(return_value={"state": "ready"}),
			tile=Mock(return_value=Response(PNG, content_type="image/png")),
		)
		patcher = patch.object(tiles.siraj, "module", return_value=self.catalog)
		self.module = patcher.start()
		self.addCleanup(patcher.stop)

	def test_permission_boundary_is_camera_read_not_place_read(self):
		frappe.set_user("tile-api-no-camera-access@example.invalid")
		with patch.object(frappe, "has_permission", return_value=False) as has_permission:
			with self.assertRaises(frappe.PermissionError):
				tiles.config()
		has_permission.assert_called_once_with("Camera", "read")

	def test_guest_cannot_use_the_facade(self):
		frappe.set_user("Guest")
		with patch.object(tiles.siraj, "read") as read:
			with self.assertRaises(frappe.PermissionError):
				tiles.tile("standard", 9, 305, 208)
		read.assert_not_called()

	def test_valid_coordinates_and_overlay_are_delegated_to_siraj(self):
		for variant, target in (("base", "hybrid"), ("overlay", "hybrid_labels")):
			with (
				self.subTest(variant=variant),
				patch.object(
					tiles.siraj, "read", return_value=Response(PNG, content_type="image/png")
				) as read,
			):
				response = tiles.tile("hybrid", "9", "305", "208", variant)
				self.assertEqual(response.status_code, 200)
				self.assertEqual(response.get_data(), PNG)
				self.assertEqual(response.headers["Cache-Control"], "private, max-age=3600")
				read.assert_called_once_with("tiles", "tile", layer=target, z=9, x=305, y=208)

	def test_siraj_response_status_headers_and_errors_are_not_replaced(self):
		with patch.object(
			tiles.siraj, "read", return_value=Response(b"missing", status=404, headers={"X-Siraj": "test"})
		):
			response = tiles.tile("standard", 9, 305, 208)
			self.assertEqual(response.status_code, 404)
			self.assertEqual(response.headers["X-Siraj"], "test")
			self.assertEqual(response.headers["Cache-Control"], "private, max-age=3600")
		with patch.object(tiles.siraj, "read", side_effect=RuntimeError("provider")):
			with self.assertRaisesRegex(RuntimeError, "provider"):
				tiles.tile("standard", 9, 305, 208)

	def test_invalid_coordinates_and_layers_never_reach_siraj(self):
		with patch.object(tiles.siraj, "read") as read:
			for values in (
				("standard", "9", "512", "0"),
				("standard", 23, 0, 0),
				("standard", 2, -1, 0),
				("unknown", 2, 1, 1),
				("standard", 2, 1, 1, "overlay"),
				("hybrid", 2, 1, 1, "invalid"),
			):
				with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
					tiles.tile(*values)
		read.assert_not_called()

	def test_config_exposes_only_siraj_enabled_layers_and_capabilities(self):
		active = {
			"layers": [
				{
					"key": "hybrid",
					"label": "Hybrid",
					"attribution": "Siraj pack",
					"minZoom": 0,
					"maxZoom": 19,
					"overlay": True,
				},
				{
					"key": "standard",
					"label": "Standard",
					"attribution": "Siraj standard",
					"minZoom": 0,
					"maxZoom": 19,
					"overlay": False,
				},
				{
					"key": "local",
					"label": "Local map",
					"attribution": "Natural Earth",
					"minZoom": 0,
					"maxZoom": 19,
					"overlay": False,
				},
				{"key": "missing"},
			],
		}
		with patch.object(
			tiles.siraj, "read", side_effect=[active, {"state": "disabled", "text": "Fetching disabled"}]
		) as read:
			result = tiles.config()
		self.assertEqual(
			[call.args for call in read.call_args_list], [("tiles", "active_layer"), ("tiles", "provider")]
		)
		self.assertEqual(read.call_args.kwargs, {"layer": "hybrid"})
		self.assertEqual([row["id"] for row in result["layers"]], ["hybrid", "standard", "local"])
		self.assertEqual(result["default_layer"], "hybrid")
		self.assertFalse(result["fetch_enabled"])
		self.assertEqual(result["provider"], {"state": "disabled", "text": "Fetching disabled"})
		self.assertTrue(result["server_cache"])
		self.assertFalse(result["browser_offline"])
		self.assertEqual(result["local"]["id"], "local")
		self.assertEqual(result["local"]["attribution"], "Natural Earth")
		self.assertTrue(result["layers"][0]["overlay"])
		self.assertEqual(result["layers"][0]["attribution"], "Siraj pack")
		self.assertEqual(result["layers"][0]["maxNativeZoom"], 19)

	def test_config_can_read_a_selected_provider_without_changing_the_default(self):
		active = {"layer": "standard", "layers": [{"key": "standard"}, {"key": "hybrid"}]}
		state = {"state": "paused", "retry_in": 25}
		with patch.object(tiles.siraj, "read", side_effect=[active, state]) as read:
			result = tiles.config("hybrid")
		self.assertEqual(result["default_layer"], "standard")
		self.assertEqual(result["provider"], state)
		self.assertTrue(result["fetch_enabled"])
		self.assertEqual(read.call_args_list[1].kwargs, {"layer": "hybrid"})
		with patch.object(tiles.siraj, "read") as read:
			with self.assertRaises(frappe.ValidationError):
				tiles.config("missing")
		read.assert_not_called()

	def test_no_enabled_layer_does_not_claim_provider_fetching(self):
		with patch.object(tiles.siraj, "read", return_value={"layers": []}) as read:
			result = tiles.config()
		read.assert_called_once_with("tiles", "active_layer")
		self.assertEqual(result["layers"], [])
		self.assertFalse(result["fetch_enabled"])

	def test_explicit_local_layer_never_queries_an_external_provider(self):
		active = {
			"layers": [
				{
					"key": "local",
					"label": "Local map",
					"attribution": "Natural Earth",
					"minZoom": 0,
					"maxZoom": 19,
					"overlay": False,
				}
			]
		}
		with patch.object(tiles.siraj, "read", return_value=active) as read:
			result = tiles.config()
		read.assert_called_once_with("tiles", "active_layer")
		self.assertEqual(result["default_layer"], "local")
		self.assertFalse(result["fetch_enabled"])
		self.assertEqual(result["local"]["id"], "local")
		with patch.object(tiles.siraj, "read", return_value=Response(PNG)) as tile_read:
			self.assertEqual(tiles.tile("local", 0, 0, 0).get_data(), PNG)
			tile_read.assert_called_once_with("tiles", "tile", layer="local", z=0, x=0, y=0)
		with patch.object(tiles.siraj, "read") as read:
			self.assertEqual(tiles.provider("local"), {"state": "disabled"})
		read.assert_not_called()

	def test_provider_endpoint_preserves_siraj_state_without_exposing_settings(self):
		state = {"state": "paused", "text": "Provider unavailable", "retry_in": 25}
		with patch.object(tiles.siraj, "read", return_value=state) as read:
			self.assertEqual(tiles.provider("hybrid"), state)
		read.assert_called_once_with("tiles", "provider", layer="hybrid")
		with patch.object(tiles.siraj, "read") as read:
			with self.assertRaises(frappe.ValidationError):
				tiles.provider("missing")
		read.assert_not_called()

	def test_dynamic_site_catalog_and_attribution_are_not_replaced(self):
		self.catalog.layers.return_value["standard"]["label"] = "Site standard"
		self.catalog.layers.return_value["standard"]["attribution"] = "Catalog fallback"
		active = {
			"layers": [
				{
					"key": "standard",
					"label": "Siraj selected",
					"attribution": "Siraj pack",
					"minZoom": 1,
					"maxZoom": 17,
					"overlay": False,
				}
			]
		}
		with patch.object(tiles.siraj, "read", side_effect=[active, {"state": "ready"}]):
			result = tiles.config()
		self.assertEqual(result["layers"][0]["label"], "Siraj selected")
		self.assertEqual(result["layers"][0]["attribution"], "Siraj pack")
		self.assertEqual(result["layers"][0]["minZoom"], 1)
		self.assertEqual(result["layers"][0]["maxNativeZoom"], 17)
		self.assertTrue(result["fetch_enabled"])

	def test_missing_required_siraj_is_an_explicit_dependency_failure(self):
		self.module.side_effect = siraj.SirajUnavailable("missing")
		with self.assertRaises(siraj.SirajUnavailable):
			tiles.config()

	def test_companion_status_reports_names_only(self):
		with patch.object(tiles.frappe, "get_installed_apps", return_value=["frappe", "siraj_research"]):
			status = tiles.companion_status()
		self.assertTrue(status["installed"])
		self.assertTrue(status["importable"])
		self.assertTrue(status["contract_ok"])
		self.assertTrue(status["settings_ok"])
		self.assertTrue(status["version_ok"])
		self.assertEqual(status["version"], "2.14.0")
		self.assertEqual(status["layers"], ["hybrid", "local", "standard"])
		self.assertNotIn("configured", json.dumps(status))
		self.catalog.active_layer.side_effect = RuntimeError("settings")
		self.assertFalse(tiles.companion_status()["settings_ok"])

	def test_outdated_siraj_is_reported_even_when_contract_attributes_exist(self):
		self.catalog.__version__ = "2.9.6"
		with patch.object(tiles.frappe, "get_installed_apps", return_value=["siraj_research"]):
			status = tiles.companion_status()
		self.assertFalse(status["version_ok"])
		self.assertFalse(status["contract_ok"])
		self.assertEqual(status["minimum_version"], "2.14.0")

	def test_missing_contract_attribute_is_reported(self):
		del self.catalog.tile
		with patch.object(tiles.frappe, "get_installed_apps", return_value=["siraj_research"]):
			status = tiles.companion_status()
		self.assertEqual(status["missing"], ["tile"])
		self.assertFalse(status["contract_ok"])


class TestTileRateLimit(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(frappe.set_user, frappe.session.user)
		frappe.set_user("Administrator")
		self.addCleanup(setattr, frappe.local, "request_ip", getattr(frappe.local, "request_ip", None))
		self.addCleanup(setattr, frappe.local, "request", getattr(frappe.local, "request", None))
		set_request(method="GET", path="/")

	def test_colleagues_behind_one_address_do_not_share_the_limit(self):
		catalog = SimpleNamespace(layers=lambda: {"standard": {"label": "Standard"}})
		active = {"layers": [{"key": "standard"}]}
		with (
			patch.object(tiles.siraj, "module", return_value=catalog),
			patch.object(
				tiles.siraj,
				"read",
				side_effect=lambda _module, function, **_kwargs: active
				if function == "active_layer"
				else {"state": "disabled"},
			),
		):
			frappe.local.request_ip = "192.0.2.44"
			first, second = make_user("CAM Viewer"), make_user("CAM Viewer")
			frappe.set_user(first)
			for _request in range(60):
				tiles.config()
			with self.assertRaises(frappe.RateLimitExceededError):
				tiles.config()
			frappe.set_user(second)
			tiles.config()


if __name__ == "__main__":
	import unittest

	unittest.main()
