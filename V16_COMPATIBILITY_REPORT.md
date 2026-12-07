# Frappe v16 Compatibility Gap Report (`v16.62.2`)

- **Application:** `camera_archive_management` (`1.1.0`)
- **Baseline Compared Against:** `frappe/frappe` tag **`v16.62.2`** (commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`, published `2026-12-03T07:03:48Z`)
- **Official References Consulted:**
  - Frappe v16 Migration Wiki: `https://github.com/frappe/frappe/wiki/Migrating-to-version-16`
  - Query Builder Migration Wiki: `https://github.com/frappe/frappe/wiki/query-builder-migration`
  - Direct source inspection of `frappe/frappe@v16.62.2` (`pyproject.toml`, `package.json`, `.pre-commit-config.yaml`, `.github/workflows/_base-server-tests.yml`, `frappe/__init__.py`, `frappe/apps.py`, `frappe/handler.py`, `frappe/exceptions.py`, `frappe/permissions.py`, `frappe/rate_limiter.py`, `frappe/model/sync.py`, `frappe/model/qb_query.py`, `frappe/model/rename_doc.py`, `frappe/database/query.py`, `frappe/database/schema.py`, `frappe/query_builder/functions.py`, `frappe/modules/import_file.py`, `frappe/utils/redis_wrapper.py`, `frappe/utils/typing_validations.py`, `frappe/utils/background_jobs.py`, `frappe/utils/file_manager.py`, `frappe/tests/__init__.py`, `frappe/tests/utils/__init__.py`, `frappe/desk/doctype/sidebar/sidebar.py`, `frappe/desk/doctype/workspace_sidebar/workspace_sidebar.py`, `frappe/desk/doctype/desktop_icon/desktop_icon.py`, `frappe/desk/doctype/workspace/workspace.json`, `frappe/public/js/frappe/views/map/map_view.js`, `frappe/public/js/frappe/list/list_view_select.js`, `frappe/public/js/frappe/form/controls/geolocation.js`)

---

## Summary by Severity

| Classification | Count | Summary |
|---|---:|---|
| **Critical** | 1 | Raw SQL aggregate string `"count(name) as total"` in `frappe.get_list()` (throws `ValidationError` at runtime in v16) |
| **High** | 2 | Native `MapView` rewrite breaks `Camera`, `Motion Event`, and `Geo Boundary` Map views; runtime/metadata/CI pinned to v15 / Python 3.10 / Node 18 / MariaDB 10.6 |
| **Medium** | 5 | Missing `add_to_apps_screen` & `app_home` (`/desk/...`); unrestricted HTTP methods on `get_custom_map_coords`; duplicate `System Manager` permission row in `CAM Geo Settings`; latent dict-key bug in `remove_archive_doctypes.py`; latent loop-dedent bug in `motion_event.py` |
| **Low** | 5 | Deprecated `FrappeTestCase` (15 test files); deprecated `frappe.cache()` callable (6 sites); deprecated `limit_page_length=` kwarg (41 sites); implicit `order_by` change on unordered/grouped queries; DocType `sort_field: "modified"` (14 JSONs) + stale v15/`/app` doc strings |
| **Informational** | 4 | N+1 `File` query in `vehicle_movement_timeline.py`; `is_tree=1` controllers inherit `Document` (not `NestedSet`); MariaDB backtick quoting in legacy patches; indirect dependency on Frappe-bundled `requests`/`Werkzeug` & optional `siraj_research` v16 compatibility |

---

## Confirmed Compatibility Gaps & Detailed Analysis

### GAP-01 — Raw SQL aggregate strings in `frappe.get_list()` (`Critical`)

1. **File paths:**
   - `camera_archive_management/api/map.py` (line 110)
   - `camera_archive_management/api/natural_earth.py` (line 149)
2. **Affected functions:** `get_custom_map_coords`, `_movement_country_counts`
3. **Current implementation:**
   ```python
   # api/map.py
   fields=["vehicle", "count(name) as total"],
   group_by="vehicle",

   # api/natural_earth.py
   fields=["camera", "count(name) as total"],
   group_by="camera",
   ```
4. **Identified v16 incompatibility:** In v16, `frappe.get_list()` routes through `frappe.model.qb_query.DatabaseQuery` -> `frappe.database.query.Engine.parse_fields()` -> `parse_string_field()`. `FIELD_PARSE_REGEX` rejects raw SQL function strings and throws `frappe.ValidationError: Could not parse field: count(name) as total`. Both Motion Event map vehicle totals and Natural Earth `movements` choropleth fail at runtime.
5. **Official reference:** PR #32381; `https://github.com/frappe/frappe/wiki/query-builder-migration`; `frappe/database/query.py` (`SQLFunctionParser`, `FUNCTION_MAPPING["COUNT"] = functions.Count`) at `v16.62.2`.
6. **Recommended modification:** Use the v16 dict function syntax plus explicit deterministic `order_by`:
   ```python
   fields=["vehicle", {"COUNT": "name", "as": "total"}],
   group_by="vehicle",
   order_by="vehicle asc",
   limit=5000,
   ```
   and `fields=["camera", {"COUNT": "name", "as": "total"}], group_by="camera", order_by="camera asc", limit=MAX_CHOROPLETH_CAMERAS`.
7. **Potential side effects:** Breaks Frappe v15 `db_query` (intentional — target is Frappe v16). Output shape (`row.vehicle` / `row.camera` + `row.total`) is identical.
8. **Testing requirements:** Unit test assertions verifying dict syntax + live `bench run-tests` on v16.62.2 with MariaDB verifying SQL execution & row counts.

---

### GAP-02 — Native `MapView` rewrite breaks `Camera`, `Motion Event`, and `Geo Boundary` Map views (`High`)

1. **File paths:**
   - `camera_archive_management/camera_archive_management/doctype/camera/camera_list.js`
   - `camera_archive_management/camera_archive_management/doctype/motion_event/motion_event_list.js`
   - `camera_archive_management/camera_archive_management/doctype/geo_boundary/geo_boundary_list.js`
2. **Affected components:** `frappe.views.MapView.prototype.setup_view`, `render`, `render_map_data`, `frappe.listview_settings[...].get_coords_method`.
3. **Current implementation:**
   - Relies on Frappe v15's `MapView` automatically calling `listview_settings[doctype].get_coords_method` and storing the GeoJSON `FeatureCollection` on `this.coords`.
   - `camera_list.js` invokes `load_camera_map_tiles(this)` synchronously after `originalSetup.apply(this, arguments)`.
   - `camera_list.js` and `motion_event_list.js` read `this.coords?.features || []` inside `render_map_data()` (ignoring positional arguments).
   - `geo_boundary_list.js` only sets `get_coords_method` with no `MapView` adapter.
4. **Identified v16 incompatibility:** In `frappe/public/js/frappe/views/map/map_view.js` at `v16.62.2` (PR #32207):
   - `MapView` extends `ListView` directly and **no longer invokes `get_coords_method`** or populates `this.coords`.
   - `setup_view()` is **asynchronous**: `return Promise.resolve(this.load_lib).then(() => this.setup_map());`. Synchronous `load_camera_map_tiles(this)` runs before `this.map` exists and aborts early.
   - `render()` executes `const coords = this.convert_to_geojson(this.data); this.render_map_data(coords);`, passing a `Feature[]` array directly to `render_map_data(features)`.
   - Because `Motion Event` uses `latitude_snapshot`/`longitude_snapshot` and `Geo Boundary` uses `centroid_lat`/`centroid_lon`, `convert_to_geojson()` returns empty arrays; `Camera`'s override reads `this.coords` (`undefined`), also yielding an empty map!
   - Note: `frappe/public/js/frappe/list/list_view_select.js:174` still checks `this.list_view.settings.get_coords_method` to enable "Map" in the view switcher, so `get_coords_method` must remain set.
5. **Official reference:** PR #32207; `https://github.com/frappe/frappe/wiki/Migrating-to-version-16#map-view-now-behaves-like-list-view`; `frappe/public/js/frappe/views/map/map_view.js` & `list_view_select.js` at `v16.62.2`.
6. **Recommended modification:**
   - Keep `get_coords_method: "camera_archive_management.api.map.get_custom_map_coords"` in all three `listview_settings`.
   - Await `Promise.resolve(originalSetup.apply(this, arguments))` (stored on `this.__camMapReady`) before calling `load_camera_map_tiles(this)` or rendering markers.
   - Wrap `MapView.prototype.render` with per-DocType idempotent guards so `Camera`, `Motion Event`, and `Geo Boundary` fetch the permission-filtered FeatureCollection from `get_custom_map_coords` using `this.get_filters_for_args()`, guard against stale out-of-order responses with a request token, store `this.coords`, and call `this.render_map_data(features)` (plus preserve `$paging_area` layout).
   - Update `render_map_data(features)` in `camera_list.js` and `motion_event_list.js` to accept `Array.isArray(features) ? features : (this.coords?.features || [])` and guard against `!this.map`.
7. **Potential side effects:** Uses `get_custom_map_coords` (up to 5,000 filtered features) to preserve rich popup details, vehicle imagery, movement counts, and snapshot/centroid markers. Other DocTypes' `MapView` instances pass straight through to stock `originalRender` / `originalRenderMapData`.
8. **Testing requirements:** Node.js `vm` regression tests simulating v16 `MapView` (`async setup_view`, `render()`, `get_filters_for_args()`, `render_map_data(features)`) for all 3 DocTypes, plus manual browser verification on a v16.62.2 site.

---

### GAP-03 — Runtime constraints, CI workflows, and linter config pinned to Frappe v15 (`High`)

1. **File paths:** `pyproject.toml`, `.github/workflows/ci.yml`, `.github/workflows/linter.yml`, `.pre-commit-config.yaml`
2. **Affected components:** Package metadata, Ruff target version, pre-commit Ruff rev, GitHub Actions CI & linter jobs.
3. **Current implementation:**
   - `pyproject.toml`: `requires-python = ">=3.10"`, `frappe-version = ">=15,<16"`, `frappe-branch = "version-15"`, `target-version = "py310"`.
   - `.github/workflows/ci.yml`: Python `3.10`, Node `18`, `mariadb:10.6`, `--frappe-branch version-15`.
   - `.github/workflows/linter.yml`: Python `3.10`.
   - `.pre-commit-config.yaml`: `ruff-pre-commit` `v0.8.1` (predates `py314` target).
4. **Identified v16 incompatibility:** `frappe@v16.62.2` declares `requires-python = ">=3.14,<3.15"`, Node `>=24`, `mariadb:11.8` in CI, and `ruff-pre-commit` `v0.14.10` with `target-version = "py314"`.
5. **Official reference:** `frappe/frappe@v16.62.2` `pyproject.toml`, `package.json`, `.pre-commit-config.yaml`, `.github/workflows/_base-server-tests.yml`.
6. **Recommended modification:**
   - Update `pyproject.toml` to `requires-python = ">=3.14"`, `frappe-version = ">=16,<17"`, `frappe-branch = "version-16"`, `frappe-tested-version = "16.62.2"`, `target-version = "py314"`.
   - Update `.github/workflows/ci.yml` to Python `3.14`, Node `24`, `mariadb:11.8`, `--frappe-branch v16.62.2` (or `version-16` — pin `v16.62.2` as default or configurable workflow ref; use `version-16` matching Frappe convention with `v16.62.2` documented).
   - Update `.github/workflows/linter.yml` to Python `3.14`.
   - Update `.pre-commit-config.yaml` `ruff-pre-commit` to `v0.14.10` and `pre-commit-hooks` to `v6.0.0` (matching `frappe@v16.62.2`).
7. **Potential side effects:** `pip install` on Python `<3.14` will reject installation (matches Frappe v16 requirement). Pure stdlib `python -m unittest` continues to work on Python 3.11+ without package install.
8. **Testing requirements:** TOML/YAML syntax validation; CI run in GitHub Actions against Frappe v16.

---

### GAP-04 — Missing `add_to_apps_screen` & `app_home` navigation hooks (`Medium`)

1. **File paths:** `camera_archive_management/hooks.py`, `camera_archive_management/api/map.py` (or dedicated helper `has_app_permission`)
2. **Affected components:** v16 Desktop / Apps screen registration and `/desk` routing.
3. **Current implementation:** Neither `add_to_apps_screen` nor `app_home` is declared in `hooks.py`.
4. **Identified v16 incompatibility:** In v16 (`frappe/apps.py` at `v16.62.2`), Desk moved from `/app` to `/desk` (`DESK_APP_PATTERN = re.compile(r"^/desk(/.*)?$")`), and `frappe.apps.get_apps()` skips any app that lacks an `add_to_apps_screen` entry. Also note an important `v16.62.2`-specific finding: `Workspace Sidebar` (`frappe/desk/doctype/workspace_sidebar/workspace_sidebar.py`) is **already an inert archive** in `v16.62.2`, replaced by `Sidebar` (`frappe/desk/doctype/sidebar/sidebar.py`), which automatically computes a module sidebar from its Workspace, DocTypes, Reports, and Pages when no JSON sidebar is shipped.
5. **Official reference:** `https://github.com/frappe/frappe/wiki/Migrating-to-version-16#changes-to-navigation`; `frappe/apps.py`, `frappe/hooks.py`, `frappe/desk/doctype/sidebar/sidebar.py`, `frappe/desk/doctype/workspace_sidebar/workspace_sidebar.py` at `v16.62.2`.
6. **Recommended modification:**
   - Add a lightweight SVG app icon under `public/images/camera_archive_logo.svg`, referenced from `add_to_apps_screen[0]["logo"]` (**not** the global `app_logo_url` hook, which v16.62.2 `get_app_logo()` would use as the site-wide desk logo on a two-app bench), and configure `app_home = "/desk/camera-archive-management"` and `add_to_apps_screen` in `hooks.py` pointing to `/desk/camera-archive-management`, with a `has_permission` callable returning explicit `bool` (`True` if user is non-Guest and has read permission on `Camera`, `Motion Event`, `CAM Vehicle`, or `Geo Dataset`, else `False`).
   - Rely on v16.62.2's automatic computed `Sidebar` (do **not** ship deprecated `workspace_sidebar/` JSON) and document optional curated `<module>/sidebar/` authoring in `V16_DEPLOYMENT_GUIDE.md`.
   - *Update (`653d4cf`):* a grouped standard `Sidebar` is now shipped under `<module>/sidebar/`, replacing the computed one (`V16_DEPLOYMENT_GUIDE.md` §6). No `workspace_sidebar/` JSON was added.
7. **Potential side effects:** `hooks.py` must remain importable without `frappe` installed (asserted by `test_doctype_interface.py`); declaring `has_permission` as a dotted string keeps `hooks.py` pure-Python.
8. **Testing requirements:** Verify `hooks.py` loads standalone (`test_doctype_interface.py`); verify `has_app_permission()` returns explicit `bool`; verify icon appears on `/desk` in live v16.62.2 Bench.

---

### GAP-05 — Unrestricted HTTP methods on `get_custom_map_coords` (`Medium`)

1. **File path:** `camera_archive_management/api/map.py` (line 61)
2. **Affected function:** `get_custom_map_coords`
3. **Current implementation:** `@frappe.whitelist()` (defaults in `frappe/__init__.py` to `["GET", "POST", "PUT", "DELETE"]`).
4. **Identified incompatibility / security gap:** Read-only endpoint needlessly accepts `PUT` and `DELETE`. All other endpoints in `api/` specify explicit `methods=`.
5. **Official reference:** `frappe/__init__.py:whitelist()` at `v16.62.2`; Phase 3.5 API security audit requirements.
6. **Recommended modification:** Change to `@frappe.whitelist(methods=["GET", "POST"])` (allows read-only `GET` as well as Frappe's default `POST` `frappe.call` when filters are large, while rejecting `PUT`/`DELETE`).
7. **Potential side effects:** None for legitimate `GET` or `POST` callers.
8. **Testing requirements:** Verify method metadata & existing `api/test_map.py` suite.

---

### GAP-06 — Duplicate `System Manager` permission row in `CAM Geo Settings` (`Medium`)

1. **File path:** `camera_archive_management/camera_archive_management/doctype/cam_geo_settings/cam_geo_settings.json`
2. **Affected component:** `permissions` array.
3. **Current implementation:** Contains two byte-identical `System Manager` `permlevel=0` entries.
4. **Identified incompatibility / risk:** Duplicate role/permlevel rows can cause redundant `DocPerm` records or validation rejections during strict schema sync/export.
5. **Official reference:** `DocType` permission metadata inspection (`validate_permissions`).
6. **Recommended modification:** Remove the duplicate `System Manager` entry, keeping the single `System Manager` (`rwcd...`) and `CAM Geo Administrator` (`rw`) entries.
7. **Potential side effects:** None — effective permissions are identical.
8. **Testing requirements:** `test_doctype_interface.py` + `bench migrate` on v16.62.2.

---

### GAP-07 — Latent patch bug: `remove_archive_doctypes.py` reads dict keys instead of values (`Medium`, discovered in Phase 6 audit)

1. **File path:** `camera_archive_management/patches/v1_0/remove_archive_doctypes.py` (lines 95–98)
2. **Affected function:** `_motion_settings_values()`
3. **Current implementation:**
   ```python
   legacy_rows = frappe.db.sql(..., as_dict=True)
   ...
   if legacy_rows:
       for field, value in zip(legacy_fields, legacy_rows[0], strict=True):
           if values.get(field) is None and value is not None:
               values[field] = value
   ```
4. **Identified bug:** Because `legacy_rows` uses `as_dict=True`, iterating `legacy_rows[0]` yields column **names** (strings) instead of column **values**, writing `"nearby_camera_radius"` into the `Int` field `CAM Geo Settings.nearby_camera_radius` when migrating a pre-consolidation site with a legacy `tabArchive Settings` table.
5. **Recommended modification:**
   ```python
   if legacy_rows:
       first_row = legacy_rows[0]
       for field in legacy_fields:
           value = first_row.get(field)
           if values.get(field) is None and value is not None:
               values[field] = value
   ```
6. **Potential side effects:** None on sites without legacy `tabArchive Settings`; prevents silent data corruption on sites upgrading from pre-1.0 layouts.
7. **Testing requirements:** Add regression test in `patches/v1_0/test_migration_guards.py` for single legacy `tabArchive Settings` row.

---

### GAP-08 — Latent controller bug: loop body dedented in `MotionEvent._populate_nearby_cameras()` (`Medium`, discovered in Phase 3.3 audit)

1. **File path:** `camera_archive_management/camera_archive_management/doctype/motion_event/motion_event.py` (lines 224–226)
2. **Affected method:** `MotionEvent._populate_nearby_cameras()`
3. **Current implementation:** `link_note = ...`, `entry["note"] = ...`, `cameras[row.name] = entry` are dedented outside `for row in linked_cameras:`.
4. **Identified bug:** When 2+ cameras are linked, only the last row in `linked_cameras` receives `Configured connection` and is added to `cameras`; when `linked_cameras` is empty (e.g., stale link to a deleted camera), it raises `UnboundLocalError`.
5. **Recommended modification:** Indent lines 224–226 by one tab so they execute inside `for row in linked_cameras:`.
6. **Potential side effects:** Restores intended multi-camera link behavior; existing single-link test in `test_motion_event.py` remains satisfied.
7. **Testing requirements:** Verify with existing + multi-camera test in `test_motion_event.py`.

---

### GAP-09 — Deprecated `FrappeTestCase` import (`Low`, removal in v17)

1. **File paths:** All 15 Frappe-dependent test files (`api/test_{map,natural_earth,permissions,tiles}.py`, `patches/v1_0/test_migration_guards.py`, `setup/test_demo_data.py`, and 9 DocType `test_*.py` files).
2. **Current implementation:** `from frappe.tests.utils import FrappeTestCase`
3. **Identified v16 incompatibility:** Deprecated in v16 (`frappe/tests/utils/__init__.py` constructs it via `get_tests_CompatFrappeTestCase()`), scheduled for removal in v17.
4. **Official reference:** `https://github.com/frappe/frappe/wiki/Migrating-to-version-16#tests`; `frappe/tests/__init__.py` at `v16.62.2`.
5. **Recommended modification:** Replace with `from frappe.tests import IntegrationTestCase` across all 15 files (none override `setUpClass`).
6. **Testing requirements:** Full `bench --site <site> run-tests --app camera_archive_management` on v16.62.2.

---

### GAP-10 — Deprecated `frappe.cache()` callable syntax (`Low`, removal in v17)

1. **File paths:**
   - `camera_archive_management/api/tiles.py` (lines 112, 119, 158)
   - `camera_archive_management/geo/online.py` (lines 24, 33, 71)
2. **Current implementation:** `frappe.cache().get_value(...)`, `frappe.cache().set_value(...)`, `redis = frappe.cache()`.
3. **Identified v16 incompatibility:** In `frappe/utils/redis_wrapper.py` at `v16.62.2`, `RedisWrapper.__call__` logs: `deprecation_warning("2026-11-20", "v17", "\`frappe.cache()\` is deprecated, use \`frappe.cache\` instead.")`.
4. **Official reference:** `frappe/utils/redis_wrapper.py` & `frappe/__init__.py:77` at `v16.62.2`.
5. **Recommended modification:** Replace `frappe.cache()` with `frappe.cache`.
6. **Testing requirements:** Static scan for zero remaining `frappe.cache(` calls; live tile-breaker & Nominatim cache tests on v16.62.2.

---

### GAP-11 — Deprecated `limit_page_length=` kwarg in `get_all` / `get_list` (`Low`, removal in v17)

1. **File paths:** 11 Python modules (41 call sites) + 1 test assertion (`api/test_map.py:403`).
2. **Current implementation:** `frappe.get_all(..., limit_page_length=N)` / `frappe.get_list(..., limit_page_length=N)`.
3. **Identified v16 incompatibility:** `frappe/model/qb_query.py:162-167` at `v16.62.2` emits `deprecation_warning("2024-01-01", "v17", "The 'limit_page_length' parameter is deprecated. Use 'limit' instead.")` for every non-zero `limit_page_length`. `limit=0` means no limit (`if limit:` is skipped in `query.py`).
4. **Official reference:** `frappe/model/qb_query.py:162-167` at `v16.62.2`.
5. **Recommended modification:** Replace `limit_page_length=` with `limit=` across all Python modules and update `api/test_map.py:403` to assert `call.kwargs["limit"] == 0`.
6. **Testing requirements:** Static check + `api/test_map.py` + live v16.62.2 test run.

---

### GAP-12 — Implicit query `order_by` changed from `modified desc` to `creation desc` (`Low`)

1. **File paths:** `api/map.py` (lines 107, 127), `api/natural_earth.py` (lines 114, 147), `doctype/camera/camera.py` (line 142).
2. **Current implementation:** Several bounded or `GROUP BY` `frappe.get_list`/`frappe.get_all` calls omit `order_by`.
3. **Identified v16 incompatibility:** Default sort changed from `modified desc` to `creation desc`. On PostgreSQL or strict `ONLY_FULL_GROUP_BY`, applying an implicit `ORDER BY creation DESC` alongside `GROUP BY vehicle` / `GROUP BY camera` triggers a `UserWarning` or SQL error. On bounded queries (`MAX_CHOROPLETH_CAMERAS + 1`), truncation order changes if unspecified.
4. **Official reference:** `https://github.com/frappe/frappe/wiki/Migrating-to-version-16#default-sorting-changed-from-modified-to-creation`; `frappe/database/query.py` (`apply_order_by` warning on `group_by`).
5. **Recommended modification:** Add explicit `order_by="vehicle asc"`, `order_by="camera asc"`, and `order_by="name asc"` to the affected queries. Remaining unordered calls in `patches/v1_0/` and `setup/demo_data.py` build sets/dicts or delete all matching rows (`limit=0`) and are order-independent.

---

### GAP-13 — DocType `sort_field: "modified"` and stale v15/`/app/` references (`Low`)

1. **File paths:** All 14 DocType `*.json` files (`"sort_field": "modified"`); `hooks.py` comments; `setup/dashboard.py` docstring; `README.md`; `docs/doctype-interface.md`; `camera_archive_management/docs/onboarding/README.md`; `camera_archive_management/docs/ar/onboarding/README.md`.
2. **Identified v16 incompatibility:** Official v16 guide recommends changing `sort_field` from `"modified"` to `"creation"` across all DocTypes so Frappe does not maintain dual indexes on both `creation` and `modified` (reduces write contention). Desk URLs changed from `/app/...` to `/desk/...`.
3. **Official reference:** `https://github.com/frappe/frappe/wiki/Migrating-to-version-16#default-sorting-changed-from-modified-to-creation` and `#changes-to-navigation`.
4. **Recommended modification:** Update `"sort_field": "creation"` in all 14 DocType JSONs (note: `tasks/reconcile.py` queries `Geo Dataset` by `modified asc, name asc`, which stays valid and fast since `Geo Dataset` is small). Update `/app/camera-archive-management` -> `/desk/camera-archive-management` and `v15` -> `v16` (`16.62.2`) in docs/comments.

---

## Informational & Audit Items (Non-Blocking)

| ID | File | Observation | Action |
|---|---|---|---|
| INFO-01 | `report/vehicle_movement_timeline/vehicle_movement_timeline.py` | `_visible_image()` executes a `File` `get_all` query per event row (N+1 pattern, up to 5,000 events). | Batch `File` lookup once per report execution using a helper (same pattern as `api/map.py:_load_file_map`) while preserving `_visible_image()` for direct unit tests (`api/test_map.py:175`). |
| INFO-02 | `doctype/camera_area/camera_area.py`, `doctype/geo_admin_area/geo_admin_area.py` | Both DocTypes set `is_tree: 1` with `lft`/`rgt`/`old_parent`, yet controllers inherit from `Document` instead of `frappe.utils.nestedset.NestedSet`. | **Do not change blindly** without verifying existing site nested-set data and tests (`test_camera_area.py`); documented in `V16_KNOWN_ISSUES.md`. |
| INFO-03 | `patches/v1_0/merge_camera_credentials.py`, `remove_archive_doctypes.py` | Raw SQL / DDL uses MariaDB backtick quoting (`` `tab...` ``). | Safe on MariaDB (primary Frappe v16 DB, `mariadb:11.8`). Documented as MariaDB-specific in `V16_KNOWN_ISSUES.md` if PostgreSQL 18 is ever used. |
| INFO-04 | `api/tiles.py`, `geo/online.py`, `geo/tile_cache.py` | Indirect imports of `requests` and `werkzeug.wrappers.Response` (both shipped by `frappe@v16.62.2`: `requests~=2.33.0`, `Werkzeug==3.1.9`). Soft integration with `siraj_research`. | Verify `siraj_research` v16 compatibility before co-installing on v16.62.2. |

---

## Verified Compatible Areas (No Change Required)

All checked directly against `frappe/frappe@v16.62.2` (`5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`):

- **`frappe.query_builder.functions.{Cast, Count}`:** Both exported via `from pypika.functions import *`.
- **`frappe.has_permission(dt, ptype, doc, throw=False)`:** Public signature in `frappe/__init__.py` unchanged (only internal `frappe.permissions.has_permission` dropped `raise_exception`, which this app never calls).
- **`@frappe.whitelist` + `from __future__ import annotations`:** `typing_validations.py` ignores `ForwardRef | str` annotations, so existing `frappe.ValidationError` behavior (including `test_natural_earth.py:get_layer(123)`) is preserved under Python 3.14 + PEP 563.
- **Returning `werkzeug.wrappers.Response` from `@frappe.whitelist`:** Confirmed still handled directly in `frappe/handler.py:handle()`.
- **`frappe.rate_limiter.rate_limit`:** Signature unchanged.
- **`frappe.enqueue(..., deduplicate=True, enqueue_after_commit=True, job_id=...)`:** Signature unchanged.
- **`frappe.database.schema.add_column`:** Signature unchanged.
- **`frappe.modules.import_file.import_file_by_path`:** Signature unchanged; **verified** that `number_card` is STILL absent from `IMPORTABLE_DOCTYPES` in `frappe/model/sync.py`, so `after_migrate` `sync_number_cards` remains required in v16.62.2.
- **`frappe.rename_doc` & `frappe.utils.file_manager.save_file`:** Signatures unchanged.
- **Document hooks & transactions:** `queue_geo_dataset_import` never calls `frappe.db.commit()`.
- **JSON `filters_json`:** All 5 Number Cards and 5 Dashboard Charts use `[]` or 4-element arrays (no removed 5th element).
- **`ControlGeolocation` & Leaflet.Draw:** `ControlGeolocation.prototype.load_lib` and `/assets/frappe/js/lib/leaflet_draw/leaflet.draw.{js,css}` remain present in `v16.62.2`.
- **IIFE wrapping for Page & Report JS (PR #33973):** All page/report scripts register onto `frappe.pages[...]` / `frappe.query_reports[...]` and share state exclusively via `window.cam_natural_earth` — no reliance on implicit global scope.
- **Removed modules/APIs not used:** Zero occurrences of Energy Points, Newsletter, Blog, Backup Integrations, Transaction Log, GeoIP, `get_translated_dict`, `frappe.get_lang_dict`, `bleach`, `sanitize_html`, `frappe.flags.in_test`, `db.value_cache`, `site_cache`, `meta.get_valid_columns`, `override_doctype_class`, `has_permission` hooks, `Time` fields, or Classic Print Formats.
- **Optional `shapely>=2,<3`:** `shapely 2.2.0` on PyPI provides 18 `cp314` wheels.
- **Python 3.14 stdlib:** Zero removed stdlib modules or deprecated `datetime.utcnow()` calls.

---

## Prioritized Migration Checklist

- [ ] **P0 (Critical):** Replace `"count(name) as total"` with `{"COUNT": "name", "as": "total"}` in `api/map.py` and `api/natural_earth.py` (GAP-01).
- [ ] **P1 (High):** Update `camera_list.js`, `motion_event_list.js`, and `geo_boundary_list.js` for v16 `MapView` (`async setup_view`, `render()`, `render_map_data(features)`) (GAP-02).
- [ ] **P1 (High):** Update `pyproject.toml`, `.github/workflows/ci.yml`, `.github/workflows/linter.yml`, and `.pre-commit-config.yaml` for Frappe v16.62.2 / Python 3.14 / Node 24 / MariaDB 11.8 (GAP-03).
- [ ] **P2 (Medium):** Add `app_home`, `add_to_apps_screen` (with logo), and `has_app_permission` for v16 `/desk` navigation (GAP-04).
- [ ] **P2 (Medium):** Restrict `get_custom_map_coords` to `methods=["GET", "POST"]` (GAP-05).
- [ ] **P2 (Medium):** Remove duplicate `System Manager` permission row in `cam_geo_settings.json` (GAP-06).
- [ ] **P2 (Medium):** Fix dict-key iteration bug in `remove_archive_doctypes.py:_motion_settings_values()` (GAP-07).
- [ ] **P2 (Medium):** Fix loop-body dedent bug in `motion_event.py:_populate_nearby_cameras()` (GAP-08).
- [ ] **P3 (Low):** Migrate 15 test files from `FrappeTestCase` to `from frappe.tests import IntegrationTestCase` (GAP-09).
- [ ] **P3 (Low):** Replace `frappe.cache()` with `frappe.cache` in `api/tiles.py` and `geo/online.py` (GAP-10).
- [ ] **P3 (Low):** Replace `limit_page_length=` with `limit=` across 11 Python modules + `api/test_map.py` (GAP-11).
- [ ] **P3 (Low):** Add explicit `order_by` on grouped/bounded queries (GAP-12).
- [ ] **P3 (Low):** Update DocType `sort_field` from `"modified"` to `"creation"` (14 JSONs) and update stale v15/`/app/` doc references (GAP-13).
- [ ] **P4 (Perf):** Batch `File` lookup inside `vehicle_movement_timeline.py:execute()` while preserving `_visible_image()` (INFO-01).
- [ ] **P4 (Tests):** Add unit/Node.js regression tests for v16 `MapView`, dict `COUNT` aggregation, `has_app_permission`, and legacy patch row parsing.
