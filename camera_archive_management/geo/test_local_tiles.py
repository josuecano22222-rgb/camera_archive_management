from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from camera_archive_management.geo import local_tiles

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class TestLocalTiles(unittest.TestCase):
	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.private = Path(folder.name)
		self.root = self.private / local_tiles.FOLDER
		self.root.mkdir()

	def test_a_folder(self):
		tile = self.root / "town" / "3" / "4" / "2.png"
		tile.parent.mkdir(parents=True)
		tile.write_bytes(PNG)
		(tile.parent / "3.png").write_bytes(b"<script>")
		(tile.parent / "5.png").symlink_to("/etc/hostname")
		path = local_tiles.source_path(self.private, "Tile folder", "town")
		self.assertEqual(local_tiles.read_tile(path, "Tile folder", 3, 4, 2), (PNG, "image/png"))
		for y in (3, 4, 5):
			self.assertIsNone(local_tiles.read_tile(path, "Tile folder", 3, 4, y))

	def test_an_mbtiles_file_counts_rows_from_the_south(self):
		file = self.root / "my town%20#1.mbtiles"
		database = sqlite3.connect(file)
		database.execute("create table tiles (zoom_level int, tile_column int, tile_row int, tile_data blob)")
		database.execute("insert into tiles values (3, 4, 5, ?)", (PNG,))
		database.commit()
		database.close()
		(self.root / "town.mbtiles").write_bytes(file.read_bytes())
		path = local_tiles.source_path(self.private, "MBTiles file", "town.mbtiles")
		self.assertEqual(local_tiles.read_tile(path, "MBTiles file", 3, 4, 2)[0], PNG)
		self.assertIsNone(local_tiles.read_tile(path, "MBTiles file", 3, 4, 5))
		self.assertEqual(local_tiles.read_tile(file, "MBTiles file", 3, 4, 2)[0], PNG)

	def test_a_damaged_file_and_a_path_outside_the_folder(self):
		(self.root / "bad.mbtiles").write_bytes(b"no database")
		path = local_tiles.source_path(self.private, "MBTiles file", "bad.mbtiles")
		with self.assertRaises(local_tiles.LocalTileError):
			local_tiles.read_tile(path, "MBTiles file", 0, 0, 0)
		(self.root / "link").symlink_to("/etc")
		for name in ("../secret", "/etc", "", ".", "..", "a/b", "link", "missing"):
			with self.subTest(name), self.assertRaises(local_tiles.LocalTileError):
				local_tiles.source_path(self.private, "Tile folder", name)
