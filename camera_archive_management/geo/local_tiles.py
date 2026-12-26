"""Legacy local-tile metadata only. Siraj exclusively serves and caches raster data."""

FOLDER = "cam_tiles"
MAX_ZOOM = 22


class LocalTileError(ValueError):
	pass


def read_tile(*args, **kwargs):
	raise LocalTileError(
		"Camera Archive no longer serves local tiles. Provision and serve them through Siraj Research."
	)
