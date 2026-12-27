"""The Camera Archive's narrow, read-only bridge to required Siraj geography.

Camera-only users need the geographic reference data, not access to Siraj research
records or administration. Siraj's read APIs use Place permission as their gate.
We authorize Camera read first, then temporarily use Administrator only for the
explicitly allowlisted Siraj calls below. The original request identity, session,
form and permission caches are restored even when a call fails.
"""

from __future__ import annotations

import importlib
import re
from contextlib import contextmanager

MIN_SIRAJ_VERSION = "2.14.0"
LOCAL_TILE_LAYER = "local"

_MODULES = {
	"package": "siraj_research",
	"tiles": "siraj_research.tile_cache",
	"search": "siraj_research.api.map_search",
	"resolve": "siraj_research.api.geo_resolve",
	"vector": "siraj_research.natural_earth_vector",
	"catalog": "siraj_research.natural_earth_catalog",
	"geography": "siraj_research.natural_earth_geography",
	"online": "siraj_research.geo_online",
	"search_utils": "siraj_research.utils.map_search",
	"country_config": "siraj_research.country_admin_config",
}


# A failed import is a dependency failure, never a reason to use archive geography.
class SirajUnavailable(RuntimeError):
	pass


def module(name: str):
	if name not in _MODULES:
		raise ValueError("Unknown Siraj integration")
	try:
		return importlib.import_module(_MODULES[name])
	except (ImportError, AttributeError) as exc:
		raise SirajUnavailable(f"Siraj Research is required ({_MODULES[name]}): {exc}") from exc


def require_camera_reader() -> None:
	import frappe
	from frappe import _

	if frappe.session.user == "Guest" or not frappe.has_permission("Camera", "read"):
		frappe.throw(_("Sign in with Camera read permission to use the map."), frappe.PermissionError)


@contextmanager
def geography_reader():
	"""Allow only public/reference geography after Camera authorization, never Siraj records."""
	import frappe

	user = frappe.session.user
	if user == "Guest" or user == "Administrator" or frappe.has_permission("Place", "read"):
		yield
		return
	# Do not use set_user(): it clears form_dict, session data and caches. These
	# two request-local values are the only ones needed for Siraj's read checks.
	previous_permissions = getattr(frappe.local, "user_perms", None)
	frappe.local.session.user = "Administrator"
	frappe.local.user_perms = None
	try:
		yield
	finally:
		frappe.local.session.user = user
		frappe.local.user_perms = previous_permissions


def read(module_name: str, function: str, **kwargs):
	"""Call an explicitly allowlisted Siraj read operation, never an arbitrary method."""
	allowed = {
		"tiles": {"active_layer", "tile", "provider", "layers"},
		"search": {"search"},
		"resolve": {"resolve_point", "resolve_area", "_merge_online"},
		"geography": {"country_profile", "find_country", "choropleth_from_values"},
		"online": {"lookup", "should_fallback"},
	}
	if function not in allowed.get(module_name, ()):
		raise ValueError("Siraj operation is not allowed")
	implementation = getattr(module(module_name), function, None)
	if not callable(implementation):
		raise SirajUnavailable(f"Siraj Research does not provide {module_name}.{function}")
	with geography_reader():
		return implementation(**kwargs)


def layer_names() -> dict[str, str]:
	"""Public Siraj layer catalog, not archive provider data."""
	return {
		**{name: spec.get("label", name) for name, spec in tile_catalog().items()},
		LOCAL_TILE_LAYER: "Local map",
	}


def tile_catalog():
	"""Siraj's enabled settings may differ from its catalog; local is always offered."""
	return module("tiles").layers()


def tile_layer(layer, catalog=None):
	if layer == LOCAL_TILE_LAYER:
		return {"label": "Local map", "min_zoom": 0, "max_zoom": 19}
	return (tile_catalog() if catalog is None else catalog).get(layer)


def _release_parts(value):
	match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:[.-]([^+]+))?(?:\+[0-9A-Za-z.-]+)?$", str(value or ""))
	if not match:
		return None
	major, minor, patch, suffix = match.groups()
	return (int(major), int(minor), int(patch)), suffix


def version_supported(value):
	"""The minimum is the tested tile/search/resolver contract, not a dependency downgrade."""
	actual, required = _release_parts(value), _release_parts(MIN_SIRAJ_VERSION)
	if not actual or not required:
		return False
	return not actual[1] and actual[0] >= required[0]


def ensure_minimum_version():
	"""Fail before Camera patches when the required Siraj site or release is outdated."""
	import frappe
	from frappe import _

	if "siraj_research" not in frappe.get_installed_apps():
		frappe.throw(
			_(
				"Install Siraj Research v{0} on this site before installing or migrating Camera Archive."
			).format(MIN_SIRAJ_VERSION)
		)
	try:
		version = getattr(module("package"), "__version__", None)
	except SirajUnavailable:
		version = None
	if not version_supported(version):
		frappe.throw(
			_("Camera Archive requires Siraj Research v{0} or newer; found {1}.").format(
				MIN_SIRAJ_VERSION, version or _("an unknown version")
			)
		)
