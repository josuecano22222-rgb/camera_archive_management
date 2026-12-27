"""Camera-authorized, read-only facade for Siraj Research's raster tile service.

Siraj alone selects providers, fetches tiles, handles caching and serves local packs.
Camera-only users are admitted to this narrow reference endpoint, not to Siraj administration.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from werkzeug.wrappers import Response

from camera_archive_management.geo import siraj, tile_cache
from camera_archive_management.utils.limits import PER_USER


def _authorize() -> None:
	siraj.require_camera_reader()


def _layer(layer: str, variant: str = "base") -> str:
	try:
		key, variant = tile_cache.validate_layer(layer, variant)
	except tile_cache.InvalidTile as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)
	return key + "_labels" if variant == "overlay" else key


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=1200, seconds=60, **PER_USER)
def tile(layer: str, z: int | str, x: int | str, y: int | str, variant: str = "base"):
	_authorize()
	try:
		response = tile_cache.get_tile(layer, z, x, y, variant)
	except tile_cache.InvalidTile as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)
	if isinstance(response, Response):
		response.headers["Cache-Control"] = "private, max-age=3600"
	return response


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60, **PER_USER)
def config(layer: str | None = None) -> dict:
	_authorize()
	if layer is not None:
		_layer(layer)
	active = siraj.read("tiles", "active_layer")
	catalog = siraj.tile_catalog()
	layers = []
	for entry in active.get("layers") or []:
		key = entry.get("key")
		if not isinstance(key, str):
			continue
		spec = siraj.tile_layer(key, catalog)
		if spec is None:
			continue
		cap = (active.get("caps") or {}).get(key) or {}
		layers.append(
			{
				"id": key,
				"label": entry.get("label") or spec.get("label") or key,
				"attribution": entry.get("attribution", spec.get("attribution", "")),
				"minZoom": entry.get("minZoom", spec.get("min_zoom", 0)),
				"maxZoom": entry.get("maxZoom", cap.get("maxZoom", spec.get("max_zoom", 19))),
				"maxNativeZoom": cap.get("maxNativeZoom", entry.get("maxZoom", spec.get("max_zoom", 19))),
				"overlay": bool(entry.get("overlay", spec.get("overlay_url"))),
				"overlayMaxNativeZoom": cap.get("overlayMaxNativeZoom"),
				"local": key == siraj.LOCAL_TILE_LAYER,
			}
		)
	default = active.get("layer") or (layers[0]["id"] if layers else None)
	selected = layer or default
	provider = None
	if selected and selected != siraj.LOCAL_TILE_LAYER:
		provider = siraj.read("tiles", "provider", layer=selected)
	return {
		"layers": layers,
		"default_layer": default,
		"fetch_enabled": bool(provider and provider.get("state") in ("ready", "unknown", "trying", "paused")),
		"provider": provider,
		"server_cache": True,
		"browser_offline": False,
		"local": next((layer for layer in layers if layer["local"]), None),
	}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60, **PER_USER)
def provider(layer: str) -> dict:
	"""Read the selected Siraj provider's state without exposing its settings."""
	_authorize()
	_layer(layer)
	if layer == siraj.LOCAL_TILE_LAYER:
		return {"state": "disabled"}
	return siraj.read("tiles", "provider", layer=layer)


def companion_status() -> dict:
	"""Server diagnostic for the required Siraj integration; not a web endpoint."""
	status = {
		"installed": "siraj_research" in frappe.get_installed_apps(),
		"importable": False,
		"missing": [],
		"contract_ok": False,
		"settings_ok": False,
		"layers": [],
		"minimum_version": siraj.MIN_SIRAJ_VERSION,
		"version": None,
		"version_ok": False,
	}
	try:
		module = siraj.module("tiles")
	except siraj.SirajUnavailable as exc:
		status["import_error"] = type(exc).__name__
		return status
	status["importable"] = True
	try:
		status["version"] = getattr(siraj.module("package"), "__version__", None)
	except siraj.SirajUnavailable:
		status["version"] = None
	status["version_ok"] = siraj.version_supported(status["version"])
	status["missing"] = [
		name
		for name in ("layers", "active_layer", "provider", "tile")
		if not callable(getattr(module, name, None))
	]
	status["contract_ok"] = not status["missing"] and status["version_ok"]
	if status["contract_ok"]:
		status["layers"] = sorted({*module.layers(), siraj.LOCAL_TILE_LAYER})
		try:
			status["settings_ok"] = bool(module.active_layer())
		except Exception:
			status["settings_ok"] = False
	return status
