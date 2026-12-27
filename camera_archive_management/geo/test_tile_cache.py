"""The Camera tile facade delegates caching and provider access to Siraj."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from camera_archive_management.geo import tile_cache


class TestTileCache(unittest.TestCase):
	def setUp(self):
		self.catalog = SimpleNamespace(
			layers=Mock(return_value={"standard": {}, "hybrid": {"overlay_url": "configured"}})
		)
		patcher = patch.object(tile_cache.siraj, "module", return_value=self.catalog)
		self.module = patcher.start()
		self.addCleanup(patcher.stop)

	def test_xyz_bounds_accept_tiles_over_two_digits(self):
		for z, x, y in (
			("9", "305", "208"),
			("10", "607", "418"),
			("19", "524287", "524287"),
			("0", "0", "0"),
		):
			with self.subTest(z=z):
				self.assertEqual(tile_cache.parse_xyz(z, x, y), tuple(int(value) for value in (z, x, y)))

	def test_xyz_rejects_malformed_and_out_of_bounds(self):
		for values in (
			("23", "0", "0"),
			("5", "32", "0"),
			("5", "0", "-1"),
			("5", "1.0", "2"),
			(True, "0", "0"),
			("", 0, 0),
		):
			with self.subTest(values=values), self.assertRaises(tile_cache.InvalidTile):
				tile_cache.parse_xyz(*values)

	def test_layer_and_overlay_must_exist_in_siraj(self):
		self.assertEqual(tile_cache.validate_layer("standard"), ("standard", "base"))
		self.assertEqual(tile_cache.validate_layer("local"), ("local", "base"))
		self.assertEqual(tile_cache.validate_layer("hybrid", "overlay"), ("hybrid", "overlay"))
		for layer, variant in (
			("missing", "base"),
			("standard", "overlay"),
			("standard", "labels"),
			("local", "overlay"),
			(None, "base"),
		):
			with self.subTest(layer=layer, variant=variant), self.assertRaises(tile_cache.InvalidTile):
				tile_cache.validate_layer(layer, variant)

	def test_validation_keeps_camera_api_error_messages(self):
		for args, message in (
			((None, "base"), "Invalid map layer."),
			(("standard", None), "Invalid map layer."),
			(("standard", "labels"), "Invalid map layer variant."),
			(("missing", "base"), "Unknown map layer."),
			(("standard", "overlay"), "Unknown map layer."),
		):
			with self.subTest(args=args), self.assertRaisesRegex(tile_cache.InvalidTile, message):
				tile_cache.validate_layer(*args)
		with self.assertRaisesRegex(tile_cache.InvalidTile, "Invalid tile coordinates."):
			tile_cache.parse_xyz(23, 0, 0)

	def test_get_tile_delegates_once_without_archive_cache_or_provider(self):
		response = object()
		with patch.object(tile_cache.siraj, "read", return_value=response) as read:
			self.assertIs(tile_cache.get_tile("hybrid", "9", "305", "208", "overlay"), response)
		read.assert_called_once_with("tiles", "tile", layer="hybrid_labels", z=9, x=305, y=208)
		self.module.assert_called_once_with("tiles")

	def test_invalid_input_never_reaches_siraj(self):
		with patch.object(tile_cache.siraj, "read") as read:
			with self.assertRaises(tile_cache.InvalidTile):
				tile_cache.get_tile("standard", 5, 32, 0)
		read.assert_not_called()

	def test_dependency_failure_is_not_replaced_with_archive_cache(self):
		self.module.side_effect = tile_cache.siraj.SirajUnavailable("missing")
		with self.assertRaises(tile_cache.siraj.SirajUnavailable):
			tile_cache.get_tile("standard", 0, 0, 0)

	def test_siraj_response_errors_are_preserved(self):
		with patch.object(tile_cache.siraj, "read", Mock(side_effect=RuntimeError("provider"))):
			with self.assertRaisesRegex(RuntimeError, "provider"):
				tile_cache.get_tile("standard", 0, 0, 0)


if __name__ == "__main__":
	unittest.main()
