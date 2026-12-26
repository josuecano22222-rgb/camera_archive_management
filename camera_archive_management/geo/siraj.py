"""The Camera Archive's narrow, read-only bridge to required Siraj geography.

Camera-only users need the geographic reference data, not access to Siraj research
records or administration. Siraj's read APIs use Place permission as their gate.
We authorize Camera read first, then temporarily use Administrator only for the
explicitly allowlisted Siraj calls below. The original request identity, session,
form and permission caches are restored even when a call fails.
"""

from __future__ import annotations

import importlib
from contextlib import contextmanager
from functools import lru_cache

_MODULES = {
	"tiles": "siraj_research.tile_cache",
	"search": "siraj_research.api.map_search",
	"resolve": "siraj_research.api.geo_resolve",
	"vector": "siraj_research.natural_earth_vector",
	"catalog": "siraj_research.natural_earth_catalog",
	"geography": "siraj_research.natural_earth_geography",
	"online": "siraj_research.geo_online",
	"search_utils": "siraj_research.utils.map_search",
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
		"tiles": {"active_layer", "tile"},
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


@lru_cache(maxsize=1)
def layer_names() -> dict[str, str]:
	"""Public Siraj layer catalog, not archive provider data."""
	return dict(getattr(module("tiles"), "LAYERS", {}))
