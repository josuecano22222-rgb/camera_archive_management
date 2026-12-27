"""Compatibility facade; Siraj owns raster cache, network access and serving."""

from __future__ import annotations

import re

from camera_archive_management.geo import siraj

MAX_ZOOM = 22
_COORD = re.compile(r"^[0-9]{1,7}$")


class TileCacheError(Exception):
	pass


class InvalidTile(TileCacheError):
	pass


def parse_xyz(z, x, y):
	if not all(
		isinstance(value, (int, str)) and not isinstance(value, bool) and _COORD.fullmatch(str(value))
		for value in (z, x, y)
	):
		raise InvalidTile("Invalid tile coordinates.")
	z, x, y = int(z), int(x), int(y)
	if z > MAX_ZOOM or x >= 2**z or y >= 2**z:
		raise InvalidTile("Invalid tile coordinates.")
	return z, x, y


def validate_layer(layer, variant="base"):
	if not isinstance(layer, str) or not isinstance(variant, str):
		raise InvalidTile("Invalid map layer.")
	if variant not in ("base", "overlay"):
		raise InvalidTile("Invalid map layer variant.")
	catalog = siraj.tile_catalog()
	if layer not in catalog and layer != siraj.LOCAL_TILE_LAYER:
		raise InvalidTile("Unknown map layer.")
	if variant == "overlay" and "overlay_url" not in (catalog.get(layer) or {}):
		raise InvalidTile("Unknown map layer.")
	return layer, variant


def get_tile(layer, z, x, y, variant="base"):
	"""Read through Siraj only; no archive cache path or upstream is used."""
	layer, variant = validate_layer(layer, variant)
	z, x, y = parse_xyz(z, x, y)
	return siraj.read(
		"tiles", "tile", layer=layer + ("_labels" if variant == "overlay" else ""), z=z, x=x, y=y
	)
