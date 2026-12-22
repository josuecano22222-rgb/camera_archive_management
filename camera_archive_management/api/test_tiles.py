from __future__ import annotations

import json
import tempfile
import time
from copy import deepcopy
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import set_request

from camera_archive_management.api import tiles
from camera_archive_management.geo import tile_cache
from camera_archive_management.tests.factory import make_user

_PNG = b"\x89PNG\r\n\x1a\n" + b"test-tile-payload"


class _SirajCatalog:
	_ENABLE_FLAG: ClassVar[dict[str, str]] = {
		"standard": "enable_standard",
		"aerial": "enable_aerial",
		"hybrid": "enable_hybrid",
	}
	LAYERS: ClassVar[dict[str, dict[str, object]]] = {
		"standard": {
			"label": "Standard test map",
			"attribution": "Test provider attribution",
			"url": "https://tiles.example.invalid/{z}/{x}/{y}.png",
			"content_type": "image/png",
			"user_agent": "Siraj-Test/1.0",
			"min_zoom": 0,
			"max_zoom": 18,
		}
	}

	@staticmethod
	def _settings():
		return SimpleNamespace(allow_fetch=True, enable_standard=True, cache_days=90)

	@staticmethod
	def _resolve_url(spec, settings, variant, z):
		return spec["url"]


class TestTileEndpoints(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.temp_dir = tempfile.TemporaryDirectory(prefix="cam-tile-api-test-")
		self.private_path = Path(self.temp_dir.name)
		self.addCleanup(self.temp_dir.cleanup)
		self.addCleanup(frappe.set_user, self.original_user)

	def _call_cache_only(self, z, x, y):
		with (
			patch.object(frappe, "get_site_path", return_value=str(self.private_path)),
			patch.object(tiles, "_siraj_module", return_value=None),
		):
			return tiles.tile("standard", "base", z, x, y)

	def test_valid_xyz_misses_are_clean_404s_not_417s(self):
		for z, x, y in (("9", "305", "208"), ("10", "607", "418")):
			with self.subTest(z=z, x=x, y=y):
				response = self._call_cache_only(z, x, y)
				self.assertEqual(response.status_code, 404)
				self.assertEqual(response.mimetype, "application/json")
				self.assertEqual(json.loads(response.get_data(as_text=True))["error"], "tile_missing")

	def test_canonical_cache_hit_needs_no_siraj_or_provider(self):
		tile_cache.write_cached_tile(self.private_path, "standard", "base", 9, 305, 208, "png", _PNG)
		response = self._call_cache_only("9", "305", "208")
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.headers["X-CAM-Tile-Cache"], "HIT")
		self.assertEqual(response.mimetype, "image/png")
		self.assertEqual(response.get_data(), _PNG)

	def test_out_of_range_coordinate_returns_400_json(self):
		response = self._call_cache_only("9", "512", "0")
		self.assertEqual(response.status_code, 400)
		self.assertEqual(response.mimetype, "application/json")
		self.assertEqual(json.loads(response.get_data(as_text=True))["error"], "invalid_tile")

	def test_permission_boundary_is_camera_read_not_place_read(self):
		frappe.set_user("tile-api-no-camera-access@example.invalid")
		with patch.object(frappe, "has_permission", return_value=False) as has_permission:
			with self.assertRaises(frappe.PermissionError):
				tiles.config()
		has_permission.assert_called_once_with("Camera", "read")

	def test_config_uses_enabled_siraj_catalog_and_attribution(self):
		cam_settings = SimpleNamespace(
			enable_online_tile_fetch=False,
			allow_tile_cache_write=False,
		)
		with (
			patch.object(tiles, "_siraj_module", return_value=_SirajCatalog),
			patch.object(tiles, "_siraj_settings", return_value=_SirajCatalog._settings()),
			patch.object(tiles, "_cam_settings", return_value=cam_settings),
		):
			result = tiles.config()
		self.assertEqual([layer["id"] for layer in result["layers"]], ["standard"])
		self.assertEqual(result["layers"][0]["attribution"], "Test provider attribution")
		self.assertEqual(result["layers"][0]["maxZoom"], 18)
		self.assertFalse(result["fetch_enabled"])
		self.assertFalse(result["browser_offline"])

	def test_failure_diagnostics_are_throttled(self):
		previous = dict(tiles._LAST_FAILURE_LOG)

		def restore_log_state():
			tiles._LAST_FAILURE_LOG.clear()
			tiles._LAST_FAILURE_LOG.update(previous)

		self.addCleanup(restore_log_state)
		tiles._LAST_FAILURE_LOG.clear()
		logger = Mock()
		with (
			patch.object(tiles.time, "monotonic", side_effect=(100.0, 101.0, 161.0)),
			patch.object(tiles.frappe, "logger", return_value=logger),
		):
			tiles._log_throttled("test-provider", 60, "warning", "simulated provider failure")
			tiles._log_throttled("test-provider", 60, "warning", "simulated provider failure")
			tiles._log_throttled("test-provider", 60, "warning", "simulated provider failure")
		self.assertEqual(logger.warning.call_count, 2)

	def test_first_failure_logs_even_right_after_boot(self):
		previous = dict(tiles._LAST_FAILURE_LOG)
		self.addCleanup(lambda: (tiles._LAST_FAILURE_LOG.clear(), tiles._LAST_FAILURE_LOG.update(previous)))
		tiles._LAST_FAILURE_LOG.clear()
		logger = Mock()
		# time.monotonic() counts from boot; 12 s of uptime is less than the 300 s interval.
		with (
			patch.object(tiles.time, "monotonic", return_value=12.0),
			patch.object(tiles.frappe, "logger", return_value=logger),
		):
			tiles._log_throttled("boot-test", 300, "error", "first failure")
		logger.error.assert_called_once_with("first failure")

	def test_upstream_failure_is_bounded_json_with_retry_after(self):
		cam_settings = SimpleNamespace(
			enable_online_tile_fetch=True,
			allow_tile_cache_write=True,
			tile_connect_timeout_seconds=1,
			tile_read_timeout_seconds=1,
		)
		with (
			patch.object(frappe, "get_site_path", return_value=str(self.private_path)),
			patch.object(tiles, "_siraj_module", return_value=_SirajCatalog),
			patch.object(tiles, "_siraj_settings", return_value=_SirajCatalog._settings()),
			patch.object(tiles, "_cam_settings", return_value=cam_settings),
			patch.object(tiles, "_breaker_open", return_value=False),
			patch.object(tiles, "_open_breaker"),
			patch.object(tiles, "_log_upstream_failure"),
			patch.object(
				tile_cache,
				"get_tile",
				side_effect=tile_cache.TileUpstreamUnavailable("simulated provider outage"),
			),
		):
			response = tiles.tile("standard", "base", "9", "305", "208")
		self.assertEqual(response.status_code, 503)
		self.assertEqual(response.headers["Retry-After"], str(tiles._BREAKER_SECONDS))
		self.assertEqual(response.mimetype, "application/json")
		self.assertEqual(json.loads(response.get_data(as_text=True))["error"], "tile_unavailable")


class TestTileBreaker(IntegrationTestCase):
	"""After a provider failure the server stops asking for some seconds. Only failures may do that."""

	def setUp(self):
		super().setUp()
		original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, original_user)
		self.temp_dir = tempfile.TemporaryDirectory(prefix="cam-tile-breaker-test-")
		self.addCleanup(self.temp_dir.cleanup)
		self.private_path = Path(self.temp_dir.name)
		catalog = SimpleNamespace(
			LAYERS=deepcopy(_SirajCatalog.LAYERS),
			_resolve_url=lambda spec, settings, variant, z: spec["url"],
		)
		# A host of its own, so that no other test shares its breaker.
		self.host = f"{frappe.generate_hash(length=10)}.example.invalid"
		catalog.LAYERS["standard"]["url"] = f"https://{self.host}/{{z}}/{{x}}/{{y}}.png"
		siraj_settings = SimpleNamespace(allow_fetch=True, cache_days=90)
		cam_settings = SimpleNamespace(enable_online_tile_fetch=True, allow_tile_cache_write=True)
		self.provider = Mock(return_value=(_PNG, "image/png"))
		for target, name, value in (
			(frappe, "get_site_path", Mock(return_value=str(self.private_path))),
			(tiles, "_siraj_module", Mock(return_value=catalog)),
			(tiles, "_siraj_settings", Mock(return_value=siraj_settings)),
			(tiles, "_enabled_by_siraj", Mock(return_value=True)),
			(tiles, "_online_allowed", Mock(return_value=True)),
			(tiles, "_cam_settings", Mock(return_value=cam_settings)),
			(tiles, "_log_upstream_failure", Mock()),
			(tile_cache, "_fetch_image", self.provider),
		):
			patcher = patch.object(target, name, value)
			patcher.start()
			self.addCleanup(patcher.stop)
		self.addCleanup(frappe.cache.delete_value, tiles._breaker_key(self.host), shared=True)

	def status(self, x: int) -> int:
		frappe.local.cache = {}  # Each request starts with an empty one.
		return tiles.tile("standard", "base", "9", str(x), "208").status_code

	def breaker_is_open(self) -> bool:
		frappe.local.cache = {}
		return tiles._breaker_open(self.host)

	def test_tiles_come_back_while_people_keep_moving_the_map(self):
		self.provider.side_effect = [
			tile_cache.TileUpstreamUnavailable("provider down"),
			(_PNG, "image/png"),
		]
		with patch.object(tiles, "_BREAKER_SECONDS", 1):
			self.assertEqual(self.status(300), 503)
			started = time.monotonic()
			refused = 0
			while (status := self.status(301)) == 503 and time.monotonic() - started < 5:
				refused += 1
				time.sleep(0.05)
		self.assertEqual(status, 200)
		self.assertGreater(refused, 5)
		self.assertLess(time.monotonic() - started, 2)
		self.assertEqual(self.provider.call_count, 2)

	def test_a_failure_stops_further_requests_to_the_provider(self):
		for error in (
			tile_cache.TileUpstreamUnavailable("down"),
			tile_cache.InvalidUpstreamTile("not an image"),
		):
			with self.subTest(error=type(error).__name__):
				frappe.cache.delete_value(tiles._breaker_key(self.host), shared=True)
				self.provider.reset_mock()
				self.provider.side_effect = error
				self.assertEqual(self.status(310), error.status_code)
				self.assertTrue(self.breaker_is_open())
				self.assertEqual(self.status(311), 503)
				self.assertEqual(self.provider.call_count, 1)

	def test_a_tile_that_someone_else_is_fetching_does_not_stop_the_others(self):
		impatient_lock = partial(tile_cache.tile_lock, timeout=0.1)
		with (
			tile_cache.tile_lock(self.private_path, "standard", "base", 9, 320, 208),
			patch.object(tile_cache, "tile_lock", impatient_lock),
		):
			self.assertEqual(self.status(320), 503)
			tiles.refresh_stale_tile("standard", "base", 9, 320, 208)
		self.assertFalse(self.breaker_is_open())
		self.assertEqual(self.status(321), 200)

	def test_too_many_parallel_fetches_do_not_stop_the_others(self):
		with patch.object(tile_cache, "_UPSTREAM_SEMAPHORE", Mock(acquire=Mock(return_value=False))):
			self.assertEqual(self.status(330), 503)
		self.assertFalse(self.breaker_is_open())
		self.assertEqual(self.status(331), 200)


class TestTileRateLimit(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		original_user, original_ip = frappe.session.user, getattr(frappe.local, "request_ip", None)
		self.addCleanup(frappe.set_user, original_user)
		self.addCleanup(setattr, frappe.local, "request_ip", original_ip)
		self.addCleanup(setattr, frappe.local, "request", getattr(frappe.local, "request", None))
		set_request(method="GET", path="/")

	def test_colleagues_behind_one_address_do_not_share_the_limit(self):
		def tile():
			return tiles.tile("standard", "base", "9", "512", "0")

		for number, (endpoint, limit) in enumerate(((tiles.config, 60), (tile, 1200)), start=1):
			with self.subTest(limit=limit):
				frappe.local.request_ip = f"192.0.2.{number}"
				first, second = make_user("CAM Viewer"), make_user("CAM Viewer")
				frappe.set_user(first)
				for _request in range(limit):
					endpoint()
				with self.assertRaises(frappe.RateLimitExceededError):
					endpoint()
				frappe.set_user(second)
				endpoint()


class TestSirajCompanionFallback(IntegrationTestCase):
	"""The map must keep working when Siraj-Research is absent, broken, or changes its private API."""

	def setUp(self):
		super().setUp()
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, self.original_user)
		self.temp_dir = tempfile.TemporaryDirectory(prefix="cam-tile-fallback-test-")
		self.addCleanup(self.temp_dir.cleanup)
		previous = dict(tiles._LAST_FAILURE_LOG)
		self.addCleanup(lambda: (tiles._LAST_FAILURE_LOG.clear(), tiles._LAST_FAILURE_LOG.update(previous)))
		tiles._LAST_FAILURE_LOG.clear()
		self.logger = Mock()
		logger_patch = patch.object(tiles.frappe, "logger", return_value=self.logger)
		logger_patch.start()
		self.addCleanup(logger_patch.stop)

	def _resolve(self, *, raises=None, returns=None):
		"""Run only the real _siraj_module() against a fake import, so Frappe's own imports are untouched."""
		with patch.object(tiles.importlib, "import_module", side_effect=raises, return_value=returns):
			return tiles._siraj_module()

	def test_absent_companion_is_silent_and_disables_remote_layers(self):
		module = self._resolve(
			raises=ModuleNotFoundError("No module named 'siraj_research'", name="siraj_research")
		)
		self.assertIsNone(module)
		with (
			patch.object(tiles, "_siraj_module", return_value=module),
			patch.object(tiles, "_cam_settings", return_value=None),
		):
			result = tiles.config()
		self.assertEqual(result["layers"], [])
		self.assertFalse(result["fetch_enabled"])
		self.logger.error.assert_not_called()

	def test_incompatible_companion_import_degrades_and_is_logged(self):
		for exc in (
			ImportError("cannot import name 'removed_api' from 'frappe.utils'"),
			ModuleNotFoundError("No module named 'some_dependency'", name="some_dependency"),
		):
			with self.subTest(exc=type(exc).__name__):
				tiles._LAST_FAILURE_LOG.clear()
				self.assertIsNone(self._resolve(raises=exc))
		self.assertEqual(self.logger.error.call_count, 2)

	def test_missing_private_contract_attribute_is_treated_as_absent(self):
		for missing in tiles._SIRAJ_CONTRACT:
			module = SimpleNamespace(
				**{name: getattr(_SirajCatalog, name) for name in tiles._SIRAJ_CONTRACT if name != missing}
			)
			with self.subTest(missing=missing):
				tiles._LAST_FAILURE_LOG.clear()
				self.assertIsNone(self._resolve(returns=module))
				self.assertIn(missing, self.logger.error.call_args.args[-1])
		self.assertIs(self._resolve(returns=_SirajCatalog), _SirajCatalog)

	def test_settings_failure_serves_cache_only(self):
		class BrokenSettings(_SirajCatalog):
			@staticmethod
			def _settings():
				raise frappe.DoesNotExistError("Geo Settings")

		self.assertIs(self._resolve(returns=BrokenSettings), BrokenSettings)
		with (
			patch.object(frappe, "get_site_path", return_value=self.temp_dir.name),
			patch.object(tiles, "_siraj_module", return_value=BrokenSettings),
		):
			self.assertIsNone(tiles._siraj_settings(BrokenSettings))
			response = tiles.tile("standard", "base", "9", "305", "208")
		self.assertEqual(response.status_code, 404)
		self.assertEqual(json.loads(response.get_data(as_text=True))["error"], "tile_missing")

	def test_layer_missing_from_catalog_is_skipped_not_a_server_error(self):
		settings = SimpleNamespace(allow_fetch=True, enable_standard=True, enable_hybrid=True, cache_days=90)
		with (
			patch.object(frappe, "get_site_path", return_value=self.temp_dir.name),
			patch.object(tiles, "_siraj_module", return_value=_SirajCatalog),
			patch.object(tiles, "_siraj_settings", return_value=settings),
			patch.object(tiles, "_cam_settings", return_value=None),
		):
			result = tiles.config()
			response = tiles.tile("hybrid", "overlay", "9", "305", "208")
			tiles.refresh_stale_tile("hybrid", "overlay", 9, 305, 208)
		self.assertEqual([layer["id"] for layer in result["layers"]], ["standard"])
		self.assertEqual(response.status_code, 404)

	def test_companion_status_reports_names_only(self):
		with (
			patch.object(
				tiles.frappe, "get_installed_apps", return_value=["frappe", "camera_archive_management"]
			),
			patch.object(
				tiles.importlib,
				"import_module",
				side_effect=ModuleNotFoundError("No module named 'siraj_research'", name="siraj_research"),
			),
		):
			absent = tiles.companion_status()
		self.assertEqual(
			(absent["installed"], absent["importable"], absent["contract_ok"]), (False, False, False)
		)
		with (
			patch.object(tiles.frappe, "get_installed_apps", return_value=["frappe", "siraj_research"]),
			patch.object(tiles.importlib, "import_module", return_value=_SirajCatalog),
		):
			present = tiles.companion_status()
		self.assertTrue(present["contract_ok"])
		self.assertTrue(present["settings_ok"])
		self.assertEqual(present["layers"], ["standard"])
		self.assertNotIn("allow_fetch", json.dumps(present))
