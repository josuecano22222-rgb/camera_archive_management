"""Camera Archive must not serve raster files independently of Siraj."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from camera_archive_management.geo import local_tiles


class TestLocalTiles(unittest.TestCase):
	def test_legacy_folder_name_and_zoom_are_preserved(self):
		self.assertEqual(local_tiles.FOLDER, "cam_tiles")
		self.assertEqual(local_tiles.MAX_ZOOM, 22)

	def test_archive_never_reads_a_local_tile_or_follows_a_symlink(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			(root / "tile.png").write_bytes(b"not a tile")
			(root / "link").symlink_to(root / "tile.png")
			for path in (root / "tile.png", root / "link", root / "missing.png"):
				with (
					self.subTest(path=path),
					self.assertRaisesRegex(local_tiles.LocalTileError, "Siraj Research"),
				):
					local_tiles.read_tile(path, "Tile folder", 3, 4, 2)


if __name__ == "__main__":
	unittest.main()
