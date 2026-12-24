# API reference

Every endpoint is a Frappe whitelisted method at `/api/method/<dotted.path>`. Authenticate as with any Frappe API, using a session cookie or token auth (`Authorization: token <api_key>:<api_secret>` for a user with an API key). Guests are refused everywhere. Errors use Frappe's standard JSON error shape with HTTP 403 (permission) or 417 (validation), except the tile endpoint, which returns compact JSON errors (see [Tiles](#tiles)).

Standard REST for records (`/api/resource/Camera`, `/api/resource/Motion Event`, …) honours the role matrix in [configuration.md §2](configuration.md#2-roles-and-permissions). Camera username, password, and secondary-secret values are plain Data columns restricted to System Managers at permission level 1; permission-aware resource reads and standard exports omit them for other users. Map payloads and the portable bundle omit credential values for everyone. Portable bundles are available at `camera_archive_management.api.camera_bundle.export_camera_bundle` (GET with `camera_name`) and `camera_archive_management.api.camera_bundle.import_camera_bundle` (POST with a previously uploaded private Frappe File URL and optional target Camera name). Export requires Camera export, Camera read and File read permissions; import requires Camera create or write and validates archive paths and SHA-256 checksums. Bundles include attached file bytes, but never restricted fields. See [Security](security.md).

```bash
BASE=https://cam.example.com
AUTH="Authorization: token $API_KEY:$API_SECRET"        # keep keys out of shell history and logs
curl -sH "$AUTH" "$BASE/api/method/camera_archive_management.api.natural_earth.get_catalog" | jq '.message.summary'
```

All prefixes below are `camera_archive_management.api.`.

---

## Camera Accounts

### `accounts.get_account_cameras` · GET, POST

Returns permission-filtered, non-credential camera overview fields for one Camera Account. Requires read access to both the requested Camera Account and Camera. It accepts an account DocType name and filters for category, country, governorate, city, street, status, priority, type, and free-text query. Place filters may use either the locality record ID or its title. Results are ordered by Camera name and exclude credential values and profile metadata.

## Map

### `map.map_payload` · GET

The data behind `/desk/camera-archive-map`.

| Parameter | Type | Notes |
|---|---|---|
| `camera`, `vehicle`, `event`, `area` | name | Exact filters; each must be readable by the caller |
| `start`, `end` | datetime | Event window |
| `camera_status` | `Active` / `Inactive` / `Maintenance` | Defaults to active cameras when no exact filter is given |
| `include_demo` | 0/1 | Include records tagged as synthetic demo data |

Returns `{cameras: [...], movements: [...], limits: {cameras: 500, movements: 2000}, tile_layers: [...]}`. Cameras carry location, status, type, area, address, lookup metadata and gallery URLs. Movements carry event, camera snapshot, vehicle, direction, time and the stored nearby-camera snapshot. Results are permission-filtered per record, and credentials are never included.

### `map.get_custom_map_coords` · GET, POST

The adapter Frappe v16's list **Map** view calls for Camera, Motion Event and Geo Boundary (`get_coords_method`).

| Parameter | Notes |
|---|---|
| `doctype` | `Camera`, `Motion Event` or `Geo Boundary` |
| `filters` | The list view's current filters (JSON) |

Returns a GeoJSON `FeatureCollection` of points with foreign members `truncated`, `limit` (5000) and `skipped` (rows without valid coordinates).

### `map.get_core_country_boundaries` · GET

Returns the bundled Natural Earth 1:110m country outlines (≤ 200) as a `FeatureCollection`, so the map has context with no tile access. Requires Camera read.

## Natural Earth

All require a signed-in user with Camera read. Data is served from the integrity-checked bundle in `camera_archive_management/data/natural_earth` (SHA-256 pinned in `catalog.json`). No network is involved. Full details: [natural-earth-vector.md](natural-earth-vector.md).

| Method | Parameters | Returns |
|---|---|---|
| `natural_earth.get_catalog` · GET | — | Layer metadata, provenance, licence and limitations, plus `summary` (no geometry) |
| `natural_earth.get_layer` · GET | `layer_id` (≤ 64 chars, from the catalog) | One layer as a `FeatureCollection` |
| `natural_earth.get_country_profile` · GET | `code` (ISO) **or** `latitude` + `longitude` | `{profile, attribution}`. The profile holds name, `name_ar`, long and sovereign names, code, capital, continent, region, subregion, population and GDP (with year), economy, income group and label point. Static bundle data, no record counts |
| `natural_earth.get_country_choropleth` · GET | `metric` = `cameras` / `movements` / `population` / `gdp` / `custom`; `method` = `quantile` / `equal_interval`; `classes` (int); `values` (JSON `{ISO: number}`, ≤ 300, for `custom`) | Per-country values, class breaks, min/max and metadata. `cameras` / `movements` count only records the caller can read (≤ 5000 cameras) |

## Coverage

All of these need Camera read and only use cameras that the caller may read. Requests are limited per user.

| Method | Parameters | Returns |
|---|---|---|
| `fov.map_views` · GET | `bbox` (`west,south,east,north`), `zoom`, camera filters | `views` with `geometry`, `truncated`, `too_small` |
| `fov.cameras_seeing_point` · GET | `latitude`, `longitude` | `cameras` with `score` and `reasons`, `missing` with `reason` |
| `fov.camera_view` · GET | `camera` | view values, presets, completeness |
| `fov.save_view` · POST | `camera`, `values`, `modified` | the saved view; refused when someone else saved in between |
| `fov.parse_position` · GET | `text` | `latitude`, `longitude` |
| `fov.estimate_view` · GET | `sensor`, `focal_length_mm` or `preset`, `resolution_px`, `mount_height_m`, `tilt_deg` | width, ranges in meters, formulas |
| `fov.area_shape` · GET | `area` | outline, targets, defaults |
| `fov.area_coverage` · POST | `area` or `boundary`, `scenario` (at most 20 views) | coverage in percent, gaps, targets; saves nothing |
| `fov.possible_duplicates` · GET | name, serial number, position, area | hints before a camera is created |
| `fov.compare_cameras` · GET | `cameras` (two to four) | facts side by side, shared view |

## Tables, events and cases

Import calls take the text of the file in `content`, a `mapping` from column to field, and `date_order` (`YMD`, `DMY`, `MDY`). Call the preview first: it reports each row and saves nothing.

| Method | Purpose |
|---|---|
| `camera_table.preview_camera_import`, `camera_table.import_cameras` · POST | Cameras from CSV; needs Camera create |
| `camera_table.camera_import_template` · GET | An empty file with the known columns |
| `camera_table.export_cameras` · GET | `file_format` = `csv`, `json` or `geojson`; never holds connection data |
| `camera_table.camera_card` · GET | Facts and QR code for an identity card |
| `events.preview_event_import`, `events.import_events` · POST | Motion events from CSV |
| `events.event_import_template` · GET | An empty file with the known columns |
| `events.create_sequence` · POST | Up to 50 events as one track |
| `events.set_track` · POST | Puts events in a track, or takes them out |
| `events.search_events` · GET | By period, area, section of the map, camera, vehicle, track and words |
| `events.next_cameras` · GET | Cameras to check after an event, with reasons |
| `events.recent_vehicles` · GET | Vehicles seen last, first those of one camera |
| `cases.case_timeline` · GET, `cases.add_exhibits` · POST | Exhibits of a case |
| `cases.export_case` · GET, `cases.case_report` · GET | ZIP with SHA-256 manifest; HTML for printing. Both are logged |
| `map_views.list_views` · GET, `map_views.save_view` · POST, `map_views.delete_view` · POST | Saved map views of the caller |
| `map_views.log_map_export` · POST | Records that a picture of the map was exported |

## Spatial

### `spatial.search_locations` · POST

Searches the active dataset's local gazetteer and administrative areas first; up to eight local matches are returned. Only when the local search is empty does it call the explicitly enabled online provider. Requires a signed-in user with Camera read permission.

| Parameter | Notes |
|---|---|
| `query` | 2–180 characters; only the server-configured provider may receive it. Nominatim search is disabled by default and requires a contact-bearing User Agent in CAM Geo Settings. |

Returns a list of `{label, latitude, longitude, address, provider}` objects. Online search sends the typed query off-site; see [Security §3](security.md#3-network-egress) before enabling it.

### `spatial.resolve_coordinates` · GET, POST

Resolve one point against a Geo Dataset.

| Parameter | Notes |
|---|---|
| `latitude`, `longitude` | Decimal degrees, validated |
| `dataset` | Geo Dataset name; default is the active dataset. Requires read on it |
| `radius_m` | Gazetteer search radius (default from settings, 5000) |
| `allow_external` | `1` to permit the online geocoder. **POST only**, and only if enabled in CAM Geo Settings |

Response:

```json
{
  "dataset": "natural-earth-110m-countries",
  "coordinates": {"latitude": "52.3731", "longitude": "4.8922"},
  "boundary": {"name": "…", "code": "NLD", "label": "Netherlands", "level": 0, "admin_area": null},
  "hierarchy": [], "admin_hierarchy": [],
  "nearest_place": null,
  "provenance": "local_boundary",
  "confidence": 0.95,
  "ambiguous": false,
  "candidates": [{"name": "…", "code": "NLD", "label": "Netherlands"}],
  "on_land": true
}
```

| `provenance` | `confidence` | Meaning |
|---|---|---|
| `local_boundary` | 0.95 | Inside exactly one boundary at the finest matching level |
| `local_boundary` | 0.6 | Inside a boundary, but others at the same level also contain the point (`ambiguous: true`) |
| `local_gazetteer` | 0.55 | No boundary; nearest gazetteer place within the radius |
| `external_provider` | provider's | No local match; online geocoder result (`external_result`) |
| `no_local_match` | 0 | Nothing found |

### `spatial.queue_camera_resolution` · POST

Bulk-apply lookups to cameras. Requires write on CAM Geo Settings (CAM Geo Administrator, System Manager) and read on every camera in the list. The job writes the lookup result only.

| Parameter | Notes |
|---|---|
| `camera_names` | JSON list, 1–250 unique names |
| `dataset` | Optional dataset |
| `overwrite` | `1` to look up cameras that already have a Geo Boundary or Admin Area as well |

Returns `{queued: true, count, job_id}`. The job runs on the `long` queue and skips cameras without coordinates. With `overwrite`, the links follow the position: they are replaced by a new match and cleared where nothing matches. An ambiguous result never picks a boundary; an existing link stays only if it is one of the candidates. A camera that cannot be saved is named in the Error Log and does not affect the others.

### `spatial.queue_geo_dataset_import` · POST

Parameter `dataset_name`. Requires write on that Geo Dataset, which must have a private GeoJSON attached. Returns `{queued: true, dataset}`. Works for the first import and for a new version of the file. Format rules: [user-guide.md §6](user-guide.md#6-geographic-data).

## Tiles

### `tiles.tile` · GET · 1200 requests / 60 s per user

Frappe before 16.54 counts per IP address instead of per user.

| Parameter | Values |
|---|---|
| `layer` / `variant` | `standard`/`base`, `aerial`/`base`, `hybrid`/`base`, `hybrid`/`overlay` |
| `z`, `x`, `y` | Integers; `z` ≤ 19 and within the layer's zoom range |

Returns the image bytes with cache headers. Errors are JSON `{"error": code, "message": …}`:

| HTTP | `error` | When |
|---|---|---|
| 400 | `invalid_tile` | Bad layer, variant or coordinates |
| 403 | `layer_disabled` | Layer disabled in Siraj Geo Settings |
| 404 | `tile_missing` | Not cached and fetching not allowed |
| 4xx/5xx | `cache_invalid` | Cached file failed validation |
| 5xx | `tile_unavailable` | Provider refused or failed. After a failure the server does not ask the provider for 20 seconds |
| 503 | `tile_service_unavailable` | Unexpected error while serving (logged) |

Not signed in or no Camera read gives Frappe's standard 403.

### `tiles.config` · GET · 60 requests / 60 s per user

Returns `layers` (enabled raster layers: `id`, `label`, `attribution`, `minZoom`, `maxZoom`, `overlay`), `fetch_enabled` (true only when online fetching **and** shared-cache writes are allowed in CAM and Siraj), `server_cache` and `browser_offline`. Settings values and provider URLs with keys are never exposed.

The key `local` describes the basemap that is stored on this server (`label`, `attribution`, `minZoom`, `maxZoom`), or is `null`.

### `tiles.local_tile` · GET

`z`, `x`, `y` → one image from the folder or MBTiles file in `private/cam_tiles`.

### `tiles.companion_status` (server-side only)

Not whitelisted. Run it with `bench --site <site> execute camera_archive_management.api.tiles.companion_status`. It returns `installed`, `importable`, `missing`, `contract_ok`, `settings_ok` and `layers`.

---

## Background jobs and hooks (for integrators)

| Hook | Target |
|---|---|
| `doc_events["Geo Dataset"].on_update` | Queues the import when status is *Queued* |
| `scheduler_events.daily` | `tasks.reconcile.requeue_pending_work` |
| `after_migrate` | Seed reference data; sync number cards |

To react to new motion events from another app, use your own `doc_events` on `Motion Event` (`on_submit`). Don't patch this app's controllers.
