# Migration Discovery & Inventory — `camera_archive_management`

- **Source Framework:** Frappe Framework v15 (`version-15`, `>=15,<16`)
- **Target Framework:** Frappe Framework v16 — specifically **v16.62.2** (`version-16`, commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`, published `2026-12-03T07:03:48Z`)
- **Application Name / Version:** `camera_archive_management` `1.1.0`
- **Repository:** `josuecano22222-rgb/camera_archive_management`
- **Base Commit:** `fca9add00fec4d9708e22ab889f6b288366813e1` (`main`)
- **Working Branch:** `arena/f866aff8-camera-archive-management`
- **Discovery Date:** 2026-12-04

---

## 1. Environment & Workspace Inspection

This checkout is a **standalone Frappe custom application repository** (not inside an initialized Frappe Bench directory).

| Component | Workspace / Sandbox State | Declared App Baseline (v15) | Target Baseline (Frappe v16.62.2) |
|---|---|---|---|
| Bench installation | Not present in sandbox (`bench` not installed) | Bench-managed Frappe `version-15` | Bench-managed Frappe `v16.62.2` (`version-16`) |
| ERPNext / other apps | Not installed (`required_apps = []`); optional soft integration with `siraj_research` | Optional `siraj_research.tile_cache` | Optional `siraj_research.tile_cache` (must be v16-compatible if co-installed) |
| Python runtime | Python `3.11.2` (`/usr/bin/python3`) | `requires-python = ">=3.10"` (CI: `3.10`) | `requires-python = ">=3.14,<3.15"` (CI: `3.14`) |
| Node.js runtime | Node `v22.22.3` (`/usr/local/bin/node`), `npm`, `yarn` | CI: Node `18` | `engines.node = ">=24"` (CI: `24`) |
| Database engine | Not present in sandbox | CI: `mariadb:10.6` | Frappe v16.62.2 CI: `mariadb:11.8` / `postgres:18.0` |
| Redis | Not present in sandbox | CI: `redis:alpine` (cache `13000`, queue `11000`) | Redis client `redis~=7.1.0` (cache + queue) |
| Build system | `flit_core >=3.4,<4` (`pyproject.toml`); no `package.json`, no `setup.py`, no `requirements.txt` | Plain non-bundled assets under `public/` | Plain non-bundled assets under `public/` (compatible with `bench build`) |
| Linters in sandbox | Not installed (`ruff`, `eslint` absent in sandbox; configured in `.pre-commit-config.yaml` and `.github/workflows/linter.yml`) | `ruff-pre-commit` `v0.8.1` (`py310`), `eslint` `v8.44.0`, `prettier` `v2.7.1`, `semgrep`, `pip-audit` | Frappe v16.62.2 uses `ruff-pre-commit` `v0.14.10` (`py314`) |
| Site config / env | Not present in sandbox | Site flags: `camera_archive_allow_demo_data`, `camera_archive_allow_online_tile_fetch`, `camera_archive_dataset_ids`, `camera_archive_tile_pack_ids` | Same keys (note v16 caches site config for up to 60s) |

---

## 2. Application Architecture & Module Structure

Single Frappe module declared in `camera_archive_management/modules.txt`: **`Camera Archive Management`**.

```text
camera_archive_management/
├── pyproject.toml                         # Build metadata, optional [geo] extra, ruff config
├── .eslintrc                              # ESLint config (v8 legacy format)
├── .pre-commit-config.yaml                # pre-commit hooks (ruff, prettier, eslint)
├── .github/workflows/
│   ├── ci.yml                             # Bench server tests workflow
│   └── linter.yml                         # Pre-commit + Frappe Semgrep + pip-audit
├── docs/                                  # Release runbooks & architecture docs
├── scripts/
│   └── build_natural_earth_bundle.py      # Offline bundle generator (maintainers)
└── camera_archive_management/
    ├── __init__.py                        # __version__ = "1.1.0"
    ├── hooks.py                           # App hooks, fixtures, assets, events, scheduler, after_migrate
    ├── modules.txt                        # "Camera Archive Management"
    ├── patches.txt                        # 3 pre_model_sync + 7 post_model_sync patches
    ├── api/                               # Whitelisted HTTP endpoints (map, natural_earth, spatial, tiles)
    ├── geo/                               # Pure/spatial helpers (coordinates, geometry, natural_earth, online, resolver, tile_cache)
    ├── jobs/                              # Background job dispatch & RQ workers (geo import, batch resolve)
    ├── setup/                             # Seeding, dashboard Number Card sync, private storage, opt-in demo scenario
    ├── tasks/                             # Daily reconciliation scheduler task
    ├── utils/                             # Safe Frappe file URL validator
    ├── patches/v1_0/                      # 10 idempotent, fail-closed v1.0/v1.1 migration patches
    ├── fixtures/                          # role.json (5 CAM roles), dashboard_chart.json (5 charts)
    ├── public/
    │   ├── css/                           # camera_archive.css, camera_natural_earth.css
    │   ├── js/                            # camera_geolocation_compat.js, camera_natural_earth.js
    │   └── vendor/                        # Vendored Leaflet + world-atlas 110m (no npm dependency)
    ├── data/                              # core_reference_data.json, demo PNGs, 18-layer Natural Earth pack (SHA-256 pinned)
    ├── translations/                      # ar.csv, en.csv
    ├── docs/                              # English & Arabic onboarding/operations docs
    └── camera_archive_management/         # Frappe module root
        ├── doctype/                       # 14 DocTypes (10 standalone, 1 Single, 3 child tables)
        ├── page/camera_archive_map/       # Custom Desk Page (Leaflet interactive map, 1,973 LOC)
        ├── report/                        # 3 Script Reports
        ├── workspace/camera_archive_management/ # Public Workspace JSON
        ├── number_card/                   # 5 standard Number Cards (synced via after_migrate)
        ├── module_onboarding/             # 1 Module Onboarding record
        └── onboarding_step/               # 16 Onboarding Step records
```

### Dependency Graph

```text
[Desk UI / Browser]
  ├── public/js/camera_geolocation_compat.js ──▶ frappe.ui.form.ControlGeolocation + /assets/frappe/js/lib/leaflet_draw/*
  ├── public/js/camera_natural_earth.js      ──▶ api/natural_earth.py (GET) + window.cam_natural_earth
  ├── page/camera_archive_map/               ──▶ vendored Leaflet + api/map.py + api/tiles.py + window.cam_natural_earth
  ├── doctype/camera/camera_list.js          ──▶ frappe.views.MapView + api/map.py + api/tiles.py + optional window.sirajIcons
  ├── doctype/motion_event/motion_event_list.js ▶ frappe.views.MapView + api/map.py + optional window.sirajIcons
  ├── doctype/geo_boundary/geo_boundary_list.js ▶ frappe.views.MapView + api/map.py
  ├── doctype/*/*.js                         ──▶ frappe.ui.form / frappe.db / frappe.ui.FileUploader
  └── report/*/*.js                          ──▶ frappe.query_reports

[Python Backend]
  ├── api/map.py           ──▶ geo/coordinates.py, utils/files.py, Frappe ORM (get_list/get_all)
  ├── api/natural_earth.py ──▶ geo/natural_earth.py, geo/coordinates.py, Frappe ORM (get_list)
  ├── api/spatial.py       ──▶ geo/coordinates.py, geo/resolver.py, geo/online.py, frappe.enqueue -> jobs/geo.py
  ├── api/tiles.py         ──▶ geo/tile_cache.py, frappe.cache, frappe.rate_limiter, werkzeug.wrappers.Response, optional siraj_research.tile_cache
  ├── geo/geometry.py      ──▶ optional shapely>=2,<3 (falls back to pure-Python ray casting)
  ├── geo/online.py        ──▶ requests (provided by Frappe), frappe.cache (Redis), Nominatim HTTPS API (opt-in)
  ├── geo/resolver.py      ──▶ frappe.qb (Cast), geo/coordinates.py, geo/geometry.py
  ├── geo/tile_cache.py    ──▶ requests (provided by Frappe), fcntl file locks, private/siraj_tile_cache
  ├── jobs/dispatch.py     ──▶ doc_events["Geo Dataset"]["on_update"] -> jobs/geo.py
  ├── jobs/geo.py          ──▶ geo/coordinates.py, geo/geometry.py, geo/resolver.py, File (private)
  ├── tasks/reconcile.py   ──▶ scheduler_events["daily"] -> jobs/geo.py
  ├── setup/seed.py        ──▶ after_migrate -> data/core_reference_data.json + data/natural_earth_admin0_countries.geojson
  ├── setup/dashboard.py   ──▶ after_migrate -> frappe.modules.import_file.import_file_by_path (5 Number Cards)
  └── setup/demo_data.py   ──▶ explicit bench execute only (requires camera_archive_allow_demo_data=True)
```

---

## 3. Complete Component Inventory

### 3.1 Custom DocTypes (14 total)

| DocType | Kind | Tree | Submittable | Autoname | Image Field | Default Sort | Controller Class | Notes |
|---|---|---|---|---|---|---|---|---|
| `CAM Geo Settings` | Single | No | No | — | — | `modified DESC` | `CAMGeoSettings(Document)` | Duplicate `System Manager` perm row in JSON |
| `CAM Vehicle` | Standalone | No | No | `naming_series:` | `vehicle_list_image` | `modified DESC` | `CAMVehicle(Document)` | Falls back to `Vehicle Type.vehicle_type_image` |
| `Camera` | Standalone | No | No | `naming_series:` | `primary_image` | `modified DESC` | `Camera(Document)` | Embedded JSON photo gallery; permlevel-1 credentials (System Manager only); hidden `Geolocation` field `location` |
| `Camera Area` | Standalone | Yes | No | `field:area_name` | — | `modified DESC` | `CameraArea(Document)` | Has `lft`/`rgt`/`old_parent`, `nsm_parent_field=parent_camera_area`; inherits `Document` (not `NestedSet`) |
| `Camera Nearby Camera` | Child Table | No | No | — | — | `modified DESC` | `CameraNearbyCamera(Document)` | Owned by `Camera.nearby_cameras` |
| `Camera Type` | Standalone | No | No | `field:type_name` | — | `modified DESC` | `CameraType(Document)` | Seeded additively from `core_reference_data.json` |
| `Geo Admin Area` | Standalone | Yes | No | `hash` | — | `modified DESC` | `GeoAdminArea(Document)` | Has `lft`/`rgt`/`old_parent`, `nsm_parent_field=parent_area`; inherits `Document` (not `NestedSet`) |
| `Geo Boundary` | Standalone | No | No | `hash` | — | `modified DESC` | `GeoBoundary(Document)` | Unique `(dataset, boundary_code)` via patch |
| `Geo Boundary Geometry` | Child Table | No | No | — | — | `modified DESC` | `GeoBoundaryGeometry(Document)` | Owned by `Geo Boundary.geometries`; WGS84 SRID 4326 |
| `Geo Dataset` | Standalone | No | No | `field:dataset_id` | — | `modified DESC` | `GeoDataset(Document)` | Triggers async GeoJSON import via `doc_events` |
| `Geo Gazetteer Place` | Standalone | No | No | `hash` | — | `modified DESC` | `GeoGazetteerPlace(Document)` | Unique `(dataset, place_code)` via patch |
| `Motion Event` | Standalone | No | Yes | `naming_series:` | — | `modified DESC` | `MotionEvent(Document)` | Immutable camera/location snapshots; pre-existing indentation bug in `_populate_nearby_cameras()` |
| `Motion Event Nearby Camera` | Child Table | No | No | — | — | `modified DESC` | `MotionEventNearbyCamera(Document)` | Owned by `Motion Event.nearby_cameras` |
| `Vehicle Type` | Standalone | No | No | `field:type_name` | `vehicle_type_image` | `modified DESC` | `VehicleType(Document)` | `on_update` refreshes `CAM Vehicle.vehicle_list_image` |

### 3.2 Whitelisted Methods & REST Endpoints (11 total)

| Endpoint | File | Allowed HTTP Methods | Permission Gate | Rate Limit |
|---|---|---|---|---|
| `camera_archive_management.api.map.get_core_country_boundaries` | `api/map.py` | `GET` | Non-Guest + `Camera` read | None |
| `camera_archive_management.api.map.get_custom_map_coords` | `api/map.py` | **Unrestricted** (`@frappe.whitelist()`) | `frappe.has_permission(doctype, "read")` for 3 allowlisted DocTypes | None |
| `camera_archive_management.api.map.map_payload` | `api/map.py` | `GET` | Non-Guest + `Camera` read (+ per-doctype checks) | None |
| `camera_archive_management.api.natural_earth.get_catalog` | `api/natural_earth.py` | `GET` | Non-Guest + `Camera` read | None |
| `camera_archive_management.api.natural_earth.get_layer` | `api/natural_earth.py` | `GET` | Non-Guest + `Camera` read | None |
| `camera_archive_management.api.natural_earth.get_country_profile` | `api/natural_earth.py` | `GET` | Non-Guest + `Camera` read | None |
| `camera_archive_management.api.natural_earth.get_country_choropleth` | `api/natural_earth.py` | `GET` | Non-Guest + `Camera` read (+ `Motion Event` read for `movements`) | None |
| `camera_archive_management.api.spatial.resolve_coordinates` | `api/spatial.py` | `GET`, `POST` (`allow_external` requires `POST`) | `Geo Dataset` read | None |
| `camera_archive_management.api.spatial.queue_camera_resolution` | `api/spatial.py` | `POST` | `CAM Geo Settings` write + per-Camera write | None |
| `camera_archive_management.api.spatial.queue_geo_dataset_import` | `api/spatial.py` | `POST` | `Geo Dataset` write | None |
| `camera_archive_management.api.tiles.tile` | `api/tiles.py` | `GET` | Non-Guest + `Camera` read | `1200 / 60s` |
| `camera_archive_management.api.tiles.config` | `api/tiles.py` | `GET` | Non-Guest + `Camera` read | `60 / 60s` |

*(12 whitelisted endpoints total across 4 modules. `api/tiles.refresh_stale_tile` is an internal RQ worker, not whitelisted.)*

### 3.3 Hooks & Fixtures (`hooks.py`)

- `fixtures`: `Role` (5 custom `CAM *` roles), `Dashboard Chart` (5 charts)
- `app_include_js`: `camera_geolocation_compat.js`, content-hashed `camera_natural_earth.js?v=<sha256[:12]>`
- `app_include_css`: `camera_archive.css`, content-hashed `camera_natural_earth.css?v=<sha256[:12]>`
- `doc_events`: `Geo Dataset.on_update` -> `jobs.dispatch.queue_geo_dataset_import`
- `scheduler_events`: `daily` -> `tasks.reconcile.requeue_pending_work`
- `after_migrate`: `setup.seed.seed_core_reference_data`, `setup.dashboard.sync_number_cards`
- **Not used:** `override_doctype_class`, `extend_doctype_class`, `override_whitelisted_methods`, `has_permission`, `permission_query_conditions`, `doctype_js`, `doctype_list_js`, `website_route_rules`, `web_include_*`, `get_translated_dict`, `add_to_apps_screen` (missing for v16!).

### 3.4 Custom Pages, Reports, Dashboards, Workspace, Onboarding & Print Formats

- **Pages (1):** `camera-archive-map` (`page/camera_archive_map/camera_archive_map.js`, 1,973 lines; offline IndexedDB snapshot cache, movement replay, geodesic measure tools, Siraj shared tile proxy, Natural Earth vector layers).
- **Script Reports (3):** `Camera Coverage`, `Geo Location Quality`, `Vehicle Movement Timeline`.
- **Query Reports (0):** None.
- **Print Formats (0):** None (no Classic or Jinja print formats).
- **Web Pages / Portal / `www/` (0):** Empty `templates/pages/__init__.py` only.
- **Dashboard Charts (5, fixtures):** `Camera Archive - Camera Status`, `Camera Archive - Daily Movements`, `Camera Archive - Movement Direction`, `Camera Archive - Vehicles by Type`, `Camera Archive - Cameras by Area`.
- **Number Cards (5, module JSON imported via `after_migrate`):** `Total Cameras`, `Active Cameras`, `Camera Areas`, `Recorded Movements`, `Registered Vehicles`.
- **Workspace (1):** `Camera Archive Management` (public, 6 roles, 4 Card Breaks, 22 links, 15 shortcuts, 5 number cards, 5 charts, 1 onboarding block).
- **Module Onboarding (1) & Onboarding Steps (16):** `Camera Archive Management Setup`.

### 3.5 Client-Side Scripts & Public Assets (4,216 LOC total, excluding vendored Leaflet/world-atlas)

- Form scripts: `camera.js` (217), `motion_event.js` (114), `cam_vehicle.js` (40), `cam_geo_settings.js` (6), plus 5 scaffold stubs.
- List/Map view scripts: `camera_list.js` (576), `motion_event_list.js` (340), `geo_boundary_list.js` (3).
- Page script: `camera_archive_map.js` (1,973).
- Global public scripts: `camera_geolocation_compat.js` (71), `camera_natural_earth.js` (545).
- Global public CSS: `camera_archive.css` (246), `camera_natural_earth.css` (45).
- Vendored libraries: `public/vendor/leaflet/` (JS/CSS/images), `public/vendor/world-atlas/countries-110m.json`.

### 3.6 Migration Patches (`patches.txt`, 10 total)

- **`[pre_model_sync]` (3):** `rename_vehicle_camera`, `rename_geo_settings`, `assert_doctype_namespace`.
- **`[post_model_sync]` (7):** `ensure_child_table_columns`, `migrate_camera_photo_gallery`, `ensure_unique_keys`, `normalize_camera_geolocation`, `remove_camera_archive_overview_page`, `merge_camera_credentials`, `remove_archive_doctypes`.

### 3.7 External Integrations & Third-Party Dependencies

- **Python direct optional dependency:** `shapely>=2,<3` (`[project.optional-dependencies].geo`). Verified on PyPI: `shapely 2.2.0` publishes 18 `cp314` wheels supporting Python 3.14.
- **Indirect Python dependencies (supplied by Frappe v16.62.2):** `requests` (`~=2.33.0`), `Werkzeug` (`==3.1.9`).
- **Optional co-installed Frappe app:** `siraj_research` (`siraj_research.tile_cache` on backend; `window.sirajIcons` / `window.sirajColours` on frontend). Soft-imported with graceful fallback when absent.
- **Opt-in external HTTP service:** OpenStreetMap Nominatim reverse geocoding (`https://nominatim.openstreetmap.org/reverse`), disabled by default, requires POST + explicit setting + contact User-Agent, Redis rate-limited (`1 req/s` + per-minute cap).
- **Opt-in external raster tiles:** Delegated exclusively to `siraj_research.tile_cache` provider allowlist, double opt-in (`CAM Geo Settings` + `Siraj Geo Settings`), SSRF-hardened, circuit-broken via Redis.

### 3.8 Test Suite Inventory (22 files, 158 test methods)

- **Framework-independent `unittest.TestCase` (7 files, 63 test methods):** `geo/test_tile_cache.py` (14), `geo/test_geometry.py` (7), `geo/test_natural_earth.py` (19), `test_doctype_interface.py` (10), `test_workspace.py` (8), `test_map_rendering.py` (2, invokes Node.js), `test_motion_map.py` (3, invokes Node.js). **Baseline: 63/63 passing in 1.16s.**
- **Frappe-dependent `FrappeTestCase` (15 files, 95 test methods):** `api/test_map.py` (23), `api/test_natural_earth.py` (13), `api/test_permissions.py` (5), `api/test_tiles.py` (7), `patches/v1_0/test_migration_guards.py` (19), `setup/test_demo_data.py` (2), and 9 DocType test modules (26). Require a live Frappe Bench site to execute.

---

## 4. Critical Business Functionality

1. **Camera inventory & embedded image gallery:** Exact decimal WGS84 coordinate strings (`latitude`/`longitude`) synced with hidden `Geolocation` field (`location`), ordered JSON photo gallery backed by attached Frappe `File` records, single primary image for native Image view & circular map pin portrait.
2. **System Manager-only credential protection:** Permlevel-1 fields on `Camera` (`username`, `password`, `secondary_secret`, `credential_label`, `credentials_active`, `last_rotated_at`, `credential_notes`), encrypted in `__Auth`, stripped from non-admin reads, excluded from search/list/reports/map payloads.
3. **Submittable vehicle motion events:** Immutable camera/location snapshots captured on `before_insert`, automatic nearby-camera population by radius + configured links, nearby-camera alert dialogs on save/submit.
4. **Interactive Camera Archive Map (`/desk/camera-archive-map`):** Offline-capable IndexedDB snapshot cache, movement replay, geodesic measurement, shared Siraj tile proxy, 18-layer SHA-256-pinned Natural Earth vector geography & choropleth theming, Arabic/English RTL localization.
5. **Native DocType Map Views:** `Camera`, `Motion Event`, and `Geo Boundary` Map views via the List View switcher.
6. **Local-first spatial lookup & GeoJSON dataset import:** Async bounded GeoJSON import (`<=25 MiB`, `<=5000` features), point-in-polygon resolution with bbox pre-filter (`frappe.qb` + `Cast`), gazetteer fallback, optional Nominatim reverse lookup.

---

## 5. Initial Compatibility Risks Identified

1. **Query Builder refactor (`frappe.get_list`):** Raw SQL string `"count(name) as total"` in `api/map.py` and `api/natural_earth.py` fails under v16's strict `SQLFunctionParser`.
2. **Native `MapView` rewrite (PR #32207):** `get_coords_method` is no longer executed by `MapView`, `this.coords` is gone, `setup_view()` is async, and `render_map_data(features)` receives a feature array — breaking `Camera`, `Motion Event`, and `Geo Boundary` Map views.
3. **Runtime & CI metadata:** Pinned to Python `3.10`, Node `18`, MariaDB `10.6`, and Frappe `version-15` (`>=15,<16`) instead of v16.62.2's Python `3.14`, Node `24`, MariaDB `11.8`, and `version-16`.
4. **v16 Navigation & Desktop Grid:** Missing `add_to_apps_screen` and `app_home` (`/desk/camera-archive-management`) in `hooks.py`. Documentation references `/app/...` instead of `/desk/...`.
5. **Deprecated v16 APIs (removal in v17):** `frappe.tests.utils.FrappeTestCase` (15 test files), `frappe.cache()` callable syntax (6 calls), `limit_page_length=` kwarg (41 calls), DocType `sort_field: "modified"` (14 JSONs).
6. **Latent pre-existing bugs found during audit:** `remove_archive_doctypes.py:96` iterates dict keys instead of values on legacy table rows; `motion_event.py:224-226` dedents loop body outside `for row in linked_cameras:`; duplicate `System Manager` permission row in `cam_geo_settings.json`.
7. **Missing `methods=` restriction:** `api/map.py:get_custom_map_coords` allows `PUT`/`DELETE` via bare `@frappe.whitelist()`.

---

## 6. Missing Information & Migration Prerequisites

- **Missing in sandbox (external to this repo):**
  - No live Frappe Bench v16.62.2 runtime (Python 3.14, Node 24, MariaDB 11.8 / PostgreSQL 18, Redis).
  - No production/staging site database or `site_config.json`.
  - No `siraj_research` source code checkout (optional companion app; must be verified separately on v16.62.2 if installed alongside this app).
  - No target production server topology (supervisor/systemd, nginx, TLS, worker counts).
- **Prerequisites before production upgrade:**
  - Verified full database backup (`bench --site <site> backup --with-files`) and tested restore on a staging clone.
  - Host upgraded to **Python 3.14**, **Node.js 24+**, **MariaDB 11.8** (or supported v16 DB engine), **Redis**, and **frappe-bench** compatible with v16.
  - Confirm `siraj_research` v16 compatibility if co-installed.
  - Execute full 158+ test suite (`bench --site <staging> run-tests --app camera_archive_management`) on Frappe `v16.62.2`.
