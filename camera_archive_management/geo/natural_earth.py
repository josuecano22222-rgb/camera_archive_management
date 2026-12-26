"""Camera presentation for Natural Earth data supplied exclusively by Siraj.

The layer names, availability and geometry come from Siraj. These small aliases
and styles only keep the Camera map's existing controls and appearance stable.
"""

from __future__ import annotations

import json

from camera_archive_management.geo import siraj

COUNTRY_LAYER = "countries_110m"
COUNTRY_DETAIL_LAYER = "countries_50m"
PLACES_LAYER = "populated_places_110m"
CHOROPLETH_METRICS = ("cameras", "movements")
CLASSIFICATION_METHODS = ("quantile", "equal_interval")
ATTRIBUTION = "Natural Earth vector data; public domain. Generalized cartographic data — not legal, cadastral, or authoritative sovereignty boundaries."

# id: (Siraj filename stem, label, theme, geometry, property, presentation style)
_PRESENTATION = {
	"countries_110m": (
		"110m_admin_0_countries",
		"Countries (1:110m)",
		"countries",
		"polygon",
		"NAME",
		{"color": "#0f766e", "weight": 1.2, "opacity": 0.8, "fillColor": "#14b8a6", "fillOpacity": 0.04},
	),
	"countries_50m": (
		"50m_admin_0_countries",
		"Countries (1:50m detail)",
		"countries",
		"polygon",
		"NAME",
		{"color": "#0f766e", "weight": 1.1, "opacity": 0.8, "fillColor": "#14b8a6", "fillOpacity": 0.04},
	),
	"admin1_110m": (
		"110m_admin_1_states_provinces",
		"States / provinces (1:110m)",
		"administrative",
		"polygon",
		"name",
		{
			"color": "#64748b",
			"weight": 0.7,
			"opacity": 0.7,
			"fillColor": "#94a3b8",
			"fillOpacity": 0.02,
			"dashArray": "2 3",
		},
	),
	"boundary_lines_110m": (
		"110m_admin_0_boundary_lines_land",
		"Country boundary lines (1:110m)",
		"boundaries",
		"line",
		"name",
		{"color": "#475569", "weight": 1.1, "opacity": 0.8, "dashArray": "4 3"},
	),
	"disputed_boundaries_50m": (
		"50m_admin_0_boundary_lines_disputed_areas",
		"Disputed boundary lines (1:50m)",
		"boundaries",
		"line",
		"name",
		{"color": "#dc2626", "weight": 1.2, "opacity": 0.85, "dashArray": "2 3"},
	),
	"disputed_areas_50m": (
		"50m_admin_0_breakaway_disputed_areas",
		"Disputed areas (1:50m)",
		"boundaries",
		"polygon",
		"name",
		{"color": "#dc2626", "weight": 1, "opacity": 0.8, "fillColor": "#fca5a5", "fillOpacity": 0.12},
	),
	"populated_places_110m": (
		"110m_populated_places",
		"Populated places (1:110m)",
		"places",
		"point",
		"NAME",
		{"radius": 3.5, "color": "#1d4ed8", "weight": 1, "fillColor": "#3b82f6", "fillOpacity": 0.85},
	),
	"airports_10m": (
		"10m_airports",
		"Airports (1:10m)",
		"transport",
		"point",
		"name",
		{"radius": 3.5, "color": "#7c3aed", "weight": 1, "fillColor": "#a78bfa", "fillOpacity": 0.9},
	),
	"ports_10m": (
		"10m_ports",
		"Ports (1:10m)",
		"transport",
		"point",
		"name",
		{"radius": 3.5, "color": "#0891b2", "weight": 1, "fillColor": "#22d3ee", "fillOpacity": 0.9},
	),
	"land_110m": (
		"110m_land",
		"Land (1:110m)",
		"land",
		"polygon",
		"featurecla",
		{"color": "#d6d3d1", "weight": 0.5, "opacity": 0.6, "fillColor": "#f5f5f4", "fillOpacity": 0.5},
	),
	"ocean_110m": (
		"110m_ocean",
		"Ocean (1:110m)",
		"water",
		"polygon",
		"featurecla",
		{"color": "#bfdbfe", "weight": 0.5, "opacity": 0.6, "fillColor": "#dbeafe", "fillOpacity": 0.5},
	),
	"coastline_110m": (
		"110m_coastline",
		"Coastline (1:110m)",
		"water",
		"line",
		"featurecla",
		{"color": "#0ea5e9", "weight": 1.2, "opacity": 0.85},
	),
	"rivers_110m": (
		"110m_rivers_lake_centerlines",
		"Rivers (1:110m)",
		"water",
		"line",
		"name",
		{"color": "#38bdf8", "weight": 1.3, "opacity": 0.85},
	),
	"lakes_110m": (
		"110m_lakes",
		"Lakes (1:110m)",
		"water",
		"polygon",
		"name",
		{"color": "#7dd3fc", "weight": 0.8, "opacity": 0.8, "fillColor": "#bae6fd", "fillOpacity": 0.6},
	),
	"glaciated_110m": (
		"110m_glaciated_areas",
		"Glaciated areas (1:110m)",
		"land",
		"polygon",
		"featurecla",
		{"color": "#e0f2fe", "weight": 0.6, "opacity": 0.7, "fillColor": "#f0f9ff", "fillOpacity": 0.7},
	),
	"physical_points_110m": (
		"110m_geography_regions_points",
		"Geographic points (1:110m)",
		"land",
		"point",
		"name",
		{"radius": 3.5, "color": "#92400e", "weight": 1, "fillColor": "#d97706", "fillOpacity": 0.9},
	),
	"marine_polys_110m": (
		"110m_geography_marine_polys",
		"Marine regions (1:110m)",
		"water",
		"polygon",
		"name",
		{"color": "#93c5fd", "weight": 0.5, "opacity": 0.5, "fillColor": "#eff6ff", "fillOpacity": 0.25},
	),
	"graticules_20": (
		"110m_graticules_20",
		"Graticules (20 degrees)",
		"grid",
		"line",
		"degrees",
		{"color": "#94a3b8", "weight": 0.5, "opacity": 0.5, "dashArray": "1 4"},
	),
}


class NaturalEarthError(ValueError):
	pass


def _filename(layer_id):
	if layer_id in _PRESENTATION:
		return f"ne_{_PRESENTATION[layer_id][0]}.geojson"
	if isinstance(layer_id, str) and layer_id.startswith("ne_") and layer_id.endswith(".geojson"):
		return layer_id
	return None


def _spec(layer_id, entry):
	filename = entry["name"]
	presentation = _PRESENTATION.get(layer_id)
	if presentation:
		_, label, theme, geometry, name_field, style = presentation
	else:
		label = (entry.get("description") or filename).replace("_", " ")
		theme = entry.get("kind") or "other"
		geometry = (
			"point"
			if theme in ("points", "places", "transport")
			else ("line" if theme in ("lines", "rivers", "coastline") else "polygon")
		)
		name_field = "name"
		style = {"color": "#64748b", "weight": 1, "opacity": 0.8, "fillColor": "#94a3b8", "fillOpacity": 0.1}
	return {
		"id": layer_id,
		"label": label,
		"category": entry.get("category", "physical"),
		"theme": theme,
		"geometry": geometry,
		"scale": entry.get("scale"),
		"name_field": name_field,
		"description": entry.get("description") or "",
		"style": style,
		"feature_count": None,
		"bounds": None,
		"source": f"https://github.com/{siraj.module('catalog').SOURCE_REPO}",
		"sha256": entry.get("sha256"),
		"file": filename,
		"available": True,
	}


def layer_spec(layer_id, entries=None):
	filename = _filename(layer_id)
	if not filename:
		return None
	catalog = siraj.module("catalog")
	if not catalog.get_layer(filename):
		return None
	if entries is None:
		entries = {entry["name"]: entry for entry in siraj.module("vector").available_layers()}
	entry = entries.get(filename)
	if not entry:
		return None
	return _spec(layer_id, entry)


def layer_ids():
	entries = {entry["name"]: entry for entry in siraj.module("vector").available_layers()}
	return [key for key in _PRESENTATION if layer_spec(key, entries)]


def catalog():
	module = siraj.module("catalog")
	vector = siraj.module("vector")
	entries = {entry["name"]: entry for entry in vector.available_layers()}
	layers = []
	for key in _PRESENTATION:
		entry = entries.get(_filename(key))
		if entry:
			layers.append(_spec(key, entry))
	for filename, entry in entries.items():
		if filename not in {_filename(key) for key in _PRESENTATION}:
			layers.append(_spec(filename, entry))
	return {
		"catalog_version": 1,
		"dataset_id": "siraj-natural-earth",
		"label": "Natural Earth Vector — Siraj Research",
		"revision": module.DATA_VERSION,
		"source_repo": f"https://github.com/{module.SOURCE_REPO}",
		"license": "Public Domain",
		"attribution": ATTRIBUTION,
		"limitations": "Siraj Research supplies this data. Higher-detail layers are available when provisioned in Siraj; population and GDP are estimates, not live statistics.",
		"layers": layers,
		"available_scales": vector.available_scales(),
	}


def summary(layers=None):
	if layers is None:
		layers = catalog()["layers"]
	return {
		"layers": len(layers),
		"cultural": sum(layer["category"] == "cultural" for layer in layers),
		"physical": sum(layer["category"] == "physical" for layer in layers),
		"point": sum(layer["geometry"] == "point" for layer in layers),
		"line": sum(layer["geometry"] == "line" for layer in layers),
		"polygon": sum(layer["geometry"] == "polygon" for layer in layers),
		"scales": sorted({layer["scale"] for layer in layers}),
		"features": None,
	}


def load_layer(layer_id, spec=None):
	if spec is None:
		spec = layer_spec(layer_id)
	if not spec:
		raise NaturalEarthError(
			"This layer is unavailable in Siraj Research; provision it in Siraj Geo Settings."
		)
	try:
		payload = json.loads(siraj.module("vector").read_layer(spec["file"]))
	except (TypeError, ValueError) as exc:
		raise NaturalEarthError("Siraj returned an invalid Natural Earth layer.") from exc
	if payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
		raise NaturalEarthError("Siraj returned an invalid Natural Earth layer.")
	return payload


def iso_code(properties):
	return siraj.module("geography").iso_code(properties)


def find_country(longitude, latitude):
	return siraj.module("geography").find_country(longitude, latitude)


def country_profile(code=None, longitude=None, latitude=None):
	return siraj.module("geography").country_profile(code=code, longitude=longitude, latitude=latitude)


def classify(values, method="quantile", classes=5):
	return siraj.module("geography").classify(values, method=method, classes=classes)


def search_countries(query, limit=8):
	"""Search Siraj's bundled country names/codes without an external geocoder."""
	features = load_layer(COUNTRY_LAYER)["features"]
	rows = [feature.get("properties") or {} for feature in features]
	ranked = siraj.module("search_utils").rank_candidates(
		query,
		rows,
		label_keys=("NAME", "NAME_LONG", "ADMIN", "NAME_AR"),
		pcode_keys=("ISO_A2", "ISO_A3", "ADM0_A3"),
	)
	out = []
	for row in ranked[:limit]:
		lat, lon = row.get("LABEL_Y"), row.get("LABEL_X")
		if lat is None or lon is None:
			continue
		out.append(
			{
				"label": row.get("NAME") or row.get("ADMIN"),
				"latitude": str(lat),
				"longitude": str(lon),
				"address": {"country": row.get("NAME") or row.get("ADMIN")},
				"provider": "Siraj Natural Earth",
			}
		)
	return out
