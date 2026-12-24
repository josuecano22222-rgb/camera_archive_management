"""Read map images from this server: a folder of tiles, or one MBTiles file. Never uses a network."""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

FOLDER = "cam_tiles"
MAX_ZOOM = 22
MAX_TILE_BYTES = 5 * 1024 * 1024
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
_SIGNATURES = (
	(b"\x89PNG\r\n\x1a\n", "image/png"),
	(b"\xff\xd8\xff", "image/jpeg"),
	(b"RIFF", "image/webp"),
)


class LocalTileError(ValueError):
	pass


def source_path(private_path: str | Path, mode: str, name: str) -> Path:
	"""Return the configured folder or file. It must lie directly in ``private/cam_tiles``."""
	name = name.strip()
	if not _NAME.fullmatch(name) or ".." in name:
		raise LocalTileError("Give the name of a folder or file in private/cam_tiles, without a path")
	root = Path(private_path).resolve() / FOLDER
	path = (root / name).resolve()
	if path.parent != root.resolve():
		raise LocalTileError("The map tiles must be inside private/cam_tiles")
	if mode == "MBTiles file":
		if path.suffix.lower() != ".mbtiles" or not path.is_file():
			raise LocalTileError("The MBTiles file was not found in private/cam_tiles")
	elif mode == "Tile folder":
		if not path.is_dir():
			raise LocalTileError("The tile folder was not found in private/cam_tiles")
	else:
		raise LocalTileError("Unknown local tile source")
	return path


def read_tile(path: Path, mode: str, z: int, x: int, y: int) -> tuple[bytes, str] | None:
	"""Return the image and its type, or None when the source has no such tile."""
	data = _from_mbtiles(path, z, x, y) if mode == "MBTiles file" else _from_folder(path, z, x, y)
	if not data or len(data) > MAX_TILE_BYTES:
		return None
	for signature, content_type in _SIGNATURES:
		if data.startswith(signature):
			return data, content_type
	return None


def _from_folder(path: Path, z: int, x: int, y: int) -> bytes | None:
	for suffix in (".png", ".jpg", ".jpeg", ".webp"):
		tile = path / str(z) / str(x) / f"{y}{suffix}"
		if tile.is_file() and tile.resolve().is_relative_to(path):
			return tile.read_bytes() if tile.stat().st_size <= MAX_TILE_BYTES else None
	return None


def _from_mbtiles(path: Path, z: int, x: int, y: int) -> bytes | None:
	# MBTiles counts rows from the south, a web map from the north.
	row = (1 << z) - 1 - y
	try:
		with closing(
			sqlite3.connect(f"file:{quote(str(path))}?mode=ro&immutable=1", uri=True, timeout=2)
		) as database:
			found = database.execute(
				"select tile_data from tiles where zoom_level=? and tile_column=? and tile_row=?", (z, x, row)
			).fetchone()
	except sqlite3.Error as exc:
		raise LocalTileError("The MBTiles file could not be read") from exc
	return bytes(found[0]) if found and found[0] else None
