"""Camera Archive must not serve raster files independently of Siraj."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from camera_archive_management.geo import tile_cache


class TestLocalTiles(unittest.TestCase):
	def test_local_layer_is_always_delegated_without_archive_files(self):
		response = object()
		with (
			patch.object(tile_cache.siraj, "tile_catalog", return_value={}),
			patch.object(tile_cache.siraj, "read", return_value=response) as read,
		):
			self.assertIs(tile_cache.get_tile("local", 9, 305, 208), response)
		read.assert_called_once_with("tiles", "tile", layer="local", z=9, x=305, y=208)

	def test_local_overlay_is_not_supported(self):
		with (
			patch.object(tile_cache.siraj, "tile_catalog", return_value={}),
			patch.object(tile_cache.siraj, "read") as read,
		):
			with self.assertRaises(tile_cache.InvalidTile):
				tile_cache.get_tile("local", 0, 0, 0, "overlay")
		read.assert_not_called()


if __name__ == "__main__":
	unittest.main()
