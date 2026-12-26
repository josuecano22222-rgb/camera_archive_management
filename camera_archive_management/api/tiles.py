"""Camera-authorized, read-only facade for Siraj Research's raster tile service.

Siraj alone selects providers, fetches tiles, handles caching and serves local packs.
Camera-only users are admitted to this narrow reference endpoint, not to Siraj administration.
"""

from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from werkzeug.wrappers import Response

from camera_archive_management.geo import siraj
from camera_archive_management.utils.limits import PER_USER

_COORD = re.compile(r"^[0-9]{1,7}$")


def _authorize() -> None:
	siraj.require_camera_reader()


def _layer(layer: str, variant: str = "base") -> str:
	if not isinstance(layer, str) or not isinstance(variant, str):
		frappe.throw(_("Invalid map layer."), frappe.ValidationError)
	if variant not in ("base", "overlay"):
		frappe.throw(_("Invalid map layer variant."), frappe.ValidationError)
	catalog = siraj.module("tiles").LAYERS
	if layer not in catalog or (variant == "overlay" and "overlay_url" not in catalog[layer]):
		frappe.throw(_("Unknown map layer."), frappe.ValidationError)
	return layer + "_labels" if variant == "overlay" else layer


def _coordinates(z, x, y):
	if not all(
		isinstance(value, (int, str)) and not isinstance(value, bool) and _COORD.fullmatch(str(value))
		for value in (z, x, y)
	):
		frappe.throw(_("Invalid tile coordinates."), frappe.ValidationError)
	z, x, y = int(z), int(x), int(y)
	if z > 22 or not (0 <= x < 2**z and 0 <= y < 2**z):
		frappe.throw(_("Invalid tile coordinates."), frappe.ValidationError)
	return z, x, y


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=1200, seconds=60, **PER_USER)
def tile(layer: str, z: int | str, x: int | str, y: int | str, variant: str = "base"):
	_authorize()
	layer = _layer(layer, variant)
	z, x, y = _coordinates(z, x, y)
	response = siraj.read("tiles", "tile", layer=layer, z=z, x=x, y=y)
	if isinstance(response, Response):
		response.headers["Cache-Control"] = "private, max-age=3600"
	return response


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60, **PER_USER)
def config() -> dict:
	_authorize()
	active = siraj.read("tiles", "active_layer")
	catalog = siraj.module("tiles").LAYERS
	caps = active.get("caps") or {}
	layers = []
	for entry in active.get("layers") or []:
		key = entry.get("key")
		spec = catalog.get(key)
		if not spec:
			continue
		cap = caps.get(key) or {}
		layers.append(
			{
				"id": key,
				"label": entry.get("label") or spec.get("label") or key,
				"attribution": spec.get("attribution", ""),
				"minZoom": spec.get("min_zoom", 0),
				"maxZoom": cap.get("maxZoom", spec.get("max_zoom", 19)),
				"maxNativeZoom": cap.get("maxNativeZoom", spec.get("max_zoom", 19)),
				"overlay": bool(spec.get("overlay_url")),
				"overlayMaxNativeZoom": cap.get("overlayMaxNativeZoom"),
			}
		)
	return {
		"layers": layers,
		"default_layer": active.get("layer"),
		"fetch_enabled": not bool(active.get("offline", not bool(active.get("layer")))),
		"server_cache": True,
		"browser_offline": False,
		"local": None,
	}


def companion_status() -> dict:
	"""Server diagnostic for the required Siraj integration; not a web endpoint."""
	status = {
		"installed": "siraj_research" in frappe.get_installed_apps(),
		"importable": False,
		"missing": [],
		"contract_ok": False,
		"settings_ok": False,
		"layers": [],
	}
	try:
		module = siraj.module("tiles")
	except siraj.SirajUnavailable as exc:
		status["import_error"] = type(exc).__name__
		return status
	status["importable"] = True
	status["missing"] = [name for name in ("LAYERS", "active_layer", "tile") if not hasattr(module, name)]
	status["contract_ok"] = not status["missing"]
	if status["contract_ok"]:
		status["layers"] = sorted(key for key in module.LAYERS if not key.endswith("_labels"))
		try:
			status["settings_ok"] = bool(module.active_layer())
		except Exception:
			status["settings_ok"] = False
	return status
