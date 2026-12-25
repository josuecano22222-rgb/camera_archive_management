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


def name_of(entry: str | None) -> str:
	"""The name inside ``cam_tiles`` of what an administrator typed, which is often a path.

	The field asks for a name, and people paste what they see: ``private/cam_tiles/osm``, a path
	from their shell, or the same folder with a trailing slash. All of it names the same entry, so
	the part up to ``cam_tiles/`` is dropped before the name is judged on its own.
	"""
	text = (entry or "").strip().replace("\\", "/")
	while text.endswith("/"):
		text = text[:-1]
	marker = f"/{FOLDER}/"
	if marker in text:
		return text.split(marker, 1)[1]
	for prefix in (f"{FOLDER}/", f"private/{FOLDER}/", "./"):
		if text.startswith(prefix):
			return text[len(prefix) :]
	return text


def _available(root: Path, want: str) -> str:
	"""What the administrator can actually choose, so a missing name is not a guessing game."""
	try:
		entries = sorted(root.iterdir(), key=lambda entry: entry.name)
	except OSError:
		entries = []
	matching = [
		entry.name
		for entry in entries
		if (entry.is_dir() if want == "dir" else entry.name.lower().endswith(want))
	]
	if matching:
		shown = ", ".join(matching[:8])
		more = f" and {len(matching) - 8} more" if len(matching) > 8 else ""
		return f"private/{FOLDER} holds {shown}{more}"
	if not entries:
		return f"private/{FOLDER} is empty"
	kind = "folder" if want == "dir" else f"{want} file"
	shown = ", ".join(entry.name for entry in entries[:8])
	more = " and more" if len(entries) > 8 else ""
	return f"private/{FOLDER} holds no {kind}; it holds {shown}{more}"


def source_path(private_path: str | Path, mode: str, name: str) -> Path:
	"""Return the configured folder or file. It must lie directly in ``private/cam_tiles``."""
	entry = name_of(name)
	if not entry:
		raise LocalTileError(f"Give the name of a folder or file in private/{FOLDER}: the field is empty")
	if "/" in entry or ".." in entry:
		tail = entry.rsplit("/", 1)[-1]
		advice = f", so write {tail!r} rather than {name.strip()!r}" if _NAME.fullmatch(tail) else ""
		raise LocalTileError(
			f"Give a name only, without a path: the folder or file sits directly in private/{FOLDER}{advice}"
		)
	if not _NAME.fullmatch(entry):
		raise LocalTileError(
			f"A name in private/{FOLDER} may use letters, digits, dots, dashes and underscores only, "
			f"so {entry!r} cannot be used. Rename it in private/{FOLDER}, for example my_tiles, "
			f"or world.mbtiles."
		)
	root = Path(private_path).resolve() / FOLDER
	path = (root / entry).resolve()
	if path.parent != root.resolve():
		raise LocalTileError(f"The map tiles must be inside private/{FOLDER}")
	if mode == "MBTiles file":
		if path.suffix.lower() != ".mbtiles" or not path.is_file():
			raise LocalTileError(f"The MBTiles file {entry!r} was not found: {_available(root, '.mbtiles')}")
	elif mode == "Tile folder":
		if not path.is_dir():
			raise LocalTileError(f"The tile folder {entry!r} was not found: {_available(root, 'dir')}")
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
