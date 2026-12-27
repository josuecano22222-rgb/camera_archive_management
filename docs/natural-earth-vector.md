# Natural Earth Vector — Siraj geography integration

Camera Archive's map uses [Natural Earth Vector](https://github.com/nvkelso/natural-earth-vector) through the required **Siraj Research `v2.14.0`** integration. Siraj owns the runtime catalog, data packs, geometry, integrity checks and source revision. Camera keeps the existing map controls and presentation while authorizing reference reads through Camera permissions. The browser calls only the Bench; no external map or statistics endpoint is contacted by Camera's browser code.

## 1. What is available

The available layers are dynamic: they come from Siraj's installed catalog. Camera preserves familiar aliases such as `countries_110m`, `countries_50m`, `populated_places_110m`, `airports_10m`, `ports_10m`, `land_110m`, and `rivers_110m` when those files are available. Other Siraj layer filenames are exposed as their own IDs. A layer that is not installed is unavailable; provision it in Siraj, not in Camera. The catalog includes the source, provenance, geometry family, scale and any Siraj integrity pin when available.

Natural Earth is public-domain, generalized cartography. It is not cadastral, legal, navigation-grade or authoritative sovereignty data; population and GDP are estimates, not a live statistical database. Higher-detail data must be managed by Siraj; availability depends on the packs installed on the site.

## 2. Architecture

- `geo/natural_earth.py` maps Siraj layer IDs to Camera's existing presentation, styles and aliases; it does not load a duplicate Camera bundle.
- `geo/siraj.py` is the allowlisted bridge. It checks Camera read and only temporarily elevates explicitly permitted reference calls for users without Siraj Place access.
- `api/natural_earth.py` exposes permission-checked Camera endpoints. Camera and Motion Event joins use Frappe's permission-aware queries.
- `public/js/camera_natural_earth.js` provides the interactive layer panel, inspector and choropleth; `public/css/camera_natural_earth.css` contains its styles.
- `page/camera_archive_map/camera_archive_map.js` initializes the panel and forwards zoom/click events.

The standalone `camera_archive_management/data/natural_earth_admin0_countries.geojson` is retained only as a geometry test fixture; it is not read at runtime or seeded into the database. Camera's seed creates only Camera and Vehicle classifications; Siraj owns new geographic data.

## 3. Backend API reference

All endpoints require Camera read and return JSON. Invalid input is reported as `frappe.ValidationError`; unauthenticated or unauthorized requests fail closed.

### `get_catalog()`

Returns available layer metadata, source/provenance, license, limitations and a summary by category, geometry and scale. It does not include geometry. Availability and revision come from Siraj.

### `get_layer(layer_id)`

Returns `{layer, geojson, attribution}` for an available layer ID (maximum 64 characters). Siraj checks integrity before returning geometry. Camera adapts the result to its presentation style and reports the feature count from the returned GeoJSON.

### `get_country_profile(code=None, latitude=None, longitude=None)`

Returns `{profile, attribution}`. Supply an ISO country code or a WGS84 latitude/longitude pair. Siraj supplies the country profile; Camera preserves the familiar response fields when provided. No result is returned for open ocean or unavailable reference data.

### `get_country_choropleth(metric="cameras", method="quantile", classes=5, values=None)`

Joins permission-filtered Camera or Motion Event data with Siraj geography and returns country values, class breaks and metadata. The camera scan is capped at 5,000 records; Motion Event read is required for movements. `population` and `gdp` use Natural Earth's own estimates; `custom` accepts a bounded external ISO-code-to-number mapping in `values` (maximum 300 entries). `method` may be `quantile` or `equal_interval`, and `classes` must be 2–9.

## 4. Interactive map panel

Open **Geography layers** in the archive map toolbox:

- **Reference layers:** toggle countries and other available cultural/physical layers. Country scale may be automatic, 1:110m or 1:50m; unavailable scales are not synthesized.
- **Thematic map:** choose a metric, number of classes and classification method; apply or clear the choropleth. The legend shows class ranges and a no-data swatch.
- **Inspector:** click a feature for its details, or empty map space to look up the country. A **Zoom to feature** action is offered when geometry bounds are available.

### Scale selection

In automatic mode, Camera selects 1:110m below zoom 5 and 1:50m at zoom 5 or higher when Siraj provides that detail. If the requested scale is unavailable, the panel shows the available reference instead.

### Attribution

The panel retains Natural Earth's public-domain attribution and Siraj's available revision/provenance. Generalization and sovereignty limitations remain visible.

### Localization (English / Arabic)

The panel is bilingual. Labels and controls use `__()` and `translations/ar.csv`; Arabic feature names use Natural Earth's `NAME_AR` when present, otherwise English. The panel follows Desk's LTR/RTL direction.

## 5. Disputed boundaries and point of view

If Siraj provides the disputed boundary or area layers, Camera displays them as optional red-dashed overlays; they are off by default. Natural Earth reflects its own default point of view, not an authoritative sovereignty determination.

## 6. Licensing and terms of use

Natural Earth vector data is public domain under its [Terms of Use](https://www.naturalearthdata.com/about/terms-of-use/). Siraj supplies source/provenance; Camera retains it in the catalog and attribution. No warranty is implied.

## 7. Limitations (read before operational use)

These layers are small-scale cartography, not cadastral, legal, street-level navigation, live traffic, imagery or live statistics. Accuracy depends on the scale and the source revision provided by Siraj. Geographic availability can change independently of Camera when Siraj packs are installed or updated.

## 8. Ecosystem fit

Siraj returns standard WGS84/EPSG:4326 GeoJSON. Camera's Leaflet map consumes it directly; data from Siraj can also be used by GIS tools that support GeoJSON.

## 9. Refreshing the bundle

Camera no longer ships a generator or duplicate vector bundle. Use Siraj Research's own data and pack management to update geographic sources. Camera's catalog and aliases adapt to the available Siraj layers without a Camera rebuild.

## 10. Tests

- `camera_archive_management/geo/test_natural_earth.py`: Siraj adapter, dynamic layers, aliases, data and failure behavior (no Frappe required).
- `camera_archive_management/api/test_natural_earth.py`: permission gates, layer serving and validation, profiles and permission-filtered choropleth joins (Frappe Bench).

```bash
python3 -m unittest camera_archive_management.geo.test_natural_earth camera_archive_management.geo.test_geometry
```
