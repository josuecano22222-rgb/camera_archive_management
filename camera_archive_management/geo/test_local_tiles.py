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

	def test_a_pasted_path_is_read_as_the_name_it_points_at(self):
		"""The field asks for a name; people paste the path the name lives in."""
		folder = self.root / "town"
		folder.mkdir()
		for name in (
			"town",
			"private/cam_tiles/town",
			"cam_tiles/town",
			"./town",
			"town/",
			"  private/cam_tiles/town/  ",
			str(self.private / "cam_tiles" / "town"),
		):
			with self.subTest(name=name):
				self.assertEqual(local_tiles.source_path(self.private, "Tile folder", name), folder.resolve())
		self.assertEqual(local_tiles.name_of(None), "")

	def test_each_refusal_names_the_actual_problem(self):
		"""One message for six problems is why an administrator cannot tell what to change."""
		(self.root / "town").mkdir()
		for name, expected in (
			("", "the field is empty"),
			("   ", "the field is empty"),
			("my tiles", "letters, digits, dots, dashes and underscores"),
			("privé", "letters, digits, dots, dashes and underscores"),
			("/etc", "without a path"),
			("a/b", "without a path"),
			("../secret", "without a path"),
		):
			with self.subTest(name=name), self.assertRaises(local_tiles.LocalTileError) as caught:
				local_tiles.source_path(self.private, "Tile folder", name)
			self.assertIn(expected, str(caught.exception))
		with self.assertRaises(local_tiles.LocalTileError) as caught:
			local_tiles.source_path(self.private, "Tile folder", "a/b")
		self.assertIn("without a path", str(caught.exception))
		self.assertIn("'b'", str(caught.exception))

	def test_a_missing_name_says_what_is_there(self):
		(self.root / "town").mkdir()
		(self.root / "world.mbtiles").write_bytes(b"x")
		with self.assertRaises(local_tiles.LocalTileError) as caught:
			local_tiles.source_path(self.private, "Tile folder", "missing")
		self.assertIn("'missing'", str(caught.exception))
		self.assertIn("town", str(caught.exception))
		self.assertNotIn("world.mbtiles", str(caught.exception))
		with self.assertRaises(local_tiles.LocalTileError) as caught:
			local_tiles.source_path(self.private, "MBTiles file", "town")
		self.assertIn("world.mbtiles", str(caught.exception))
		self.assertNotIn("holds town", str(caught.exception))

	def test_a_damaged_file_and_a_path_outside_the_folder(self):
		(self.root / "bad.mbtiles").write_bytes(b"no database")
		path = local_tiles.source_path(self.private, "MBTiles file", "bad.mbtiles")
		with self.assertRaises(local_tiles.LocalTileError):
			local_tiles.read_tile(path, "MBTiles file", 0, 0, 0)
		(self.root / "link").symlink_to("/etc")
		for name in ("../secret", "/etc", "", ".", "..", "a/b", "link", "missing"):
			with self.subTest(name), self.assertRaises(local_tiles.LocalTileError):
				local_tiles.source_path(self.private, "Tile folder", name)
