# Frappe v16 Migration Changelog (`v16.62.2`)

- **Application:** `camera_archive_management` (`1.1.0`)
- **Target Framework:** Frappe Framework **`v16.62.2`** (`version-16`, commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`)
- **Branch:** `arena/f866aff8-camera-archive-management` (base commit `fca9add00fec4d9708e22ab889f6b288366813e1`)
- **Date:** 2026-12-04
- **Total Files Modified:** 60 modified, 2 added app/test files (`camera_archive_logo.svg`, `test_v16_compat.py`), plus 8 migration documentation deliverables in repository root.

---

## 1. Critical Breaking Fixes

- **Query Builder aggregate syntax (`GAP-01`, PR #32381):**
  - `camera_archive_management/api/map.py`: Replaced `"count(name) as total"` with `{"COUNT": "name", "as": "total"}` and added explicit `order_by="vehicle asc"`.
  - `camera_archive_management/api/natural_earth.py`: Replaced `"count(name) as total"` with `{"COUNT": "name", "as": "total"}` and added explicit `order_by="camera asc"`.

## 2. High-Severity Breaking Fixes

- **Native `MapView` v16 adapters (`GAP-02`, PR #32207):**
  - `camera_archive_management/camera_archive_management/doctype/camera/camera_list.js`: Awaited async `setup_view()` (`this.__camMapReady`) before invoking `load_camera_map_tiles()` and rendering; wrapped `MapView.prototype.render` for `Camera` to fetch `get_custom_map_coords` (`POST`) with request-ID stale-response suppression; updated `render_map_data(features)` to accept the v16 `Feature[]` argument (with `this.coords?.features` fallback) and guard `!this.map`; scoped `try/catch` strictly around `frappe.call` so rendering errors are never swallowed.
  - `camera_archive_management/camera_archive_management/doctype/motion_event/motion_event_list.js`: Awaited async `setup_view()`; wrapped `MapView.prototype.render` for `Motion Event` to fetch snapshot coordinates from `get_custom_map_coords` with stale-response suppression; updated `render_map_data(incomingFeatures)` to accept `Feature[]`.
  - `camera_archive_management/camera_archive_management/doctype/geo_boundary/geo_boundary_list.js`: Added v16 `MapView` `setup_view`/`render` adapter for `Geo Boundary` fetching centroid markers from `get_custom_map_coords`, normalizing `properties.title` for v16's `get_popup_content()`, and delegating to stock `MapView.prototype.render_map_data(features)`.
  - Preserved `get_coords_method: "camera_archive_management.api.map.get_custom_map_coords"` on all three `listview_settings` (still checked by `list_view_select.js:174` in v16.62.2 to show **Map** in the view switcher).
- **Runtime, packaging, pre-commit & CI metadata (`GAP-03`):**
  - `pyproject.toml`: Updated `requires-python = ">=3.14"`, `frappe-version = ">=16,<17"`, `frappe-branch = "version-16"`, added `frappe-tested-version = "16.62.2"`, updated `[tool.ruff] target-version = "py314"`.
  - `.pre-commit-config.yaml`: Bumped `pre-commit-hooks` `v5.0.0` -> `v6.0.0` and `ruff-pre-commit` `v0.8.1` -> `v0.14.10` (matching `frappe@v16.62.2`).
  - `.github/workflows/ci.yml`: Updated Python `3.10` -> `3.14`, Node `18` -> `24`, MariaDB `10.6` -> `11.8`, Bench `--frappe-branch version-15` -> `version-16`, job name to `Frappe v16 server tests`.
  - `.github/workflows/linter.yml`: Updated Python `3.10` -> `3.14` in both jobs.

## 3. Navigation, Security & Bug Fixes (Medium)

- **v16 `/desk` navigation & app switcher (`GAP-04`):**
  - Added `camera_archive_management/public/images/camera_archive_logo.svg`.
  - Updated `camera_archive_management/hooks.py` with `app_home = "/desk/camera-archive-management"` and `add_to_apps_screen` (logo `/assets/camera_archive_management/images/camera_archive_logo.svg`) referencing `camera_archive_management.api.map.has_app_permission`.
  - **Verification-pass correction:** removed the initially added `app_logo_url` hook. In `v16.62.2`, `frappe/core/doctype/navbar_settings/navbar_settings.py` `get_app_logo()` returns `logos[1]` when exactly two apps declare `app_logo_url`, so on a Frappe + Camera Archive bench it would have replaced the **site-wide** desk/navbar logo. The apps-screen tile, sidebar header (`boot.py`) and change log (`utils/change_log.py`) all read `add_to_apps_screen[0]["logo"]` first; `test_v16_compat.py` now asserts `app_logo_url` is not declared.
  - Added `has_app_permission() -> bool` in `camera_archive_management/api/map.py` (returns explicit `False` for `Guest` and users lacking read permission on `Camera`, `Motion Event`, `CAM Vehicle`, and `Geo Dataset`).
  - Intentionally omitted deprecated `workspace_sidebar/` JSON (`Workspace Sidebar` is inert in `v16.62.2`; `Sidebar` auto-computes module sidebars).
- **HTTP method allowlist (`GAP-05`):**
  - `camera_archive_management/api/map.py`: Restricted `get_custom_map_coords` from bare `@frappe.whitelist()` to `@frappe.whitelist(methods=["GET", "POST"])`.
- **Duplicate DocPerm cleanup (`GAP-06`):**
  - `camera_archive_management/camera_archive_management/doctype/cam_geo_settings/cam_geo_settings.json`: Removed duplicate identical `System Manager` permission row (3 -> 2 permission rows).
- **Legacy patch dict-key bug fix (`GAP-07`):**
  - `camera_archive_management/patches/v1_0/remove_archive_doctypes.py`: Fixed `_motion_settings_values()` to read `first_row.get(field)` instead of `zip(legacy_fields, legacy_rows[0], strict=True)` (which iterated dict keys on `as_dict=True` rows).
- **Multi-linked camera alert bug fix (`GAP-08`):**
  - `camera_archive_management/camera_archive_management/doctype/motion_event/motion_event.py`: Indented lines 224–226 back inside `for row in linked_cameras:` in `_populate_nearby_cameras()`, fixing dropped peer links and preventing `UnboundLocalError` when `linked_cameras` is empty.

## 4. Deprecation Removals & Query Ordering (Low)

- **`FrappeTestCase` -> `IntegrationTestCase` (`GAP-09`, removal in v17):**
  - Updated all 15 Frappe-dependent test files from `from frappe.tests.utils import FrappeTestCase` to `from frappe.tests import IntegrationTestCase`.
- **`frappe.cache()` -> `frappe.cache` (`GAP-10`, removal in v17):**
  - Updated 6 call sites across `camera_archive_management/api/tiles.py` (3) and `camera_archive_management/geo/online.py` (3).
- **`limit_page_length=` -> `limit=` (`GAP-11`, removal in v17):**
  - Replaced all 41 production call sites across 16 Python files plus 1 mock-kwarg assertion in `camera_archive_management/api/test_map.py`.
- **Explicit deterministic `order_by` (`GAP-12`):**
  - Added explicit `order_by` on `api/map.py` (`vehicle asc`, `name asc`), `api/natural_earth.py` (`name asc`, `camera asc`), and `doctype/camera/camera.py` (`name asc`).
- **DocType `sort_field` & doc URLs (`GAP-13`):**
  - Updated `"sort_field": "modified"` -> `"sort_field": "creation"` in all 14 DocType `*.json` files.
  - Updated Frappe v15 comments and `/app/camera-archive-management` URLs to Frappe v16 (`v16.62.2`) and `/desk/camera-archive-management` in `hooks.py`, `setup/dashboard.py`, `README.md`, `docs/doctype-interface.md`, `camera_archive_management/docs/onboarding/README.md`, and `camera_archive_management/docs/ar/onboarding/README.md`.

## 5. Performance Improvement (Phase 8 Audit)

- **Batched `File` visibility query (`INFO-01`):**
  - `camera_archive_management/camera_archive_management/report/vehicle_movement_timeline/vehicle_movement_timeline.py`: Added `_load_visible_image_map()` to resolve vehicle/type image visibility in 500-URL chunks with `limit=0` and `order_by="file_url asc, name asc"` once per `execute()` call instead of per-event N+1 queries (preserving `_visible_image()` for direct callers/tests and matching `api/map.py:_load_file_map()`).
  - `camera_archive_management/camera_archive_management/doctype/camera/camera.py`: Changed `_validate_image_gallery()` `File` lookup from `limit=len(urls) * 2` to `limit=0` with `order_by="file_url asc, name asc"` to prevent truncation when duplicate `File` rows exist for a gallery URL.

## 6. Automated Regression Tests & Linter Fixes Added

- **Workspace charts (pre-existing defect, v15 and v16):** `camera_archive_management/camera_archive_management/workspace/camera_archive_management/camera_archive_management.json` content blocks referenced the 5 charts by Dashboard Chart record name (e.g. `Camera Archive - Camera Status`), but Frappe's `workspace/blocks/block.js` `make()` resolves blocks by the child row `label` (e.g. `Camera status`) and silently renders an empty wrapper on a miss. Repointed the 5 chart blocks to the row labels (1-line JSON change; translated labels match on both server `_()` and client `__()` sides). Corrected `test_workspace.py`, which compared against the wrong key, to enforce the label join for charts and number cards (verified failing on the original JSON, passing after the fix). Existing sites pick this up on `bench migrate` via the changed file hash.
- Fixed 2 `ruff==0.14.10` (`py314`) findings surfaced by live linter execution: `UP017` (`timezone.utc` -> `datetime.UTC`) in `camera_archive_management/api/map.py:6,315` and `RUF046` (redundant `int(math.floor(...))` -> `math.floor(...)`) in `camera_archive_management/geo/natural_earth.py:320`. Formatted `test_v16_compat.py` (`ruff format`) and `geo_boundary_list.js` (`prettier@2.7.1`).
- Added `camera_archive_management/camera_archive_management/test_v16_compat.py` (16 framework-independent tests: 9 static v16 contract checks [incl. 2 translation-coverage checks added in §7], 6 mocked Python unit/regression tests covering `_motion_settings_values`, `has_app_permission`, `_load_visible_image_map` `limit=0` + 500-URL chunking, `Camera._validate_image_gallery` `limit=0`, `MotionEvent._populate_nearby_cameras` multi-link & deleted-link, and `_parse_map_datetime` UTC normalization, plus 1 Node.js v16 `MapView` runtime harness covering `Camera`, `Motion Event`, `Geo Boundary`, unrelated DocType passthrough, eager & lazy `list.bundle.js` Form→Map via `before_render()`, pre-`setup_view` coalescing, single tile load, stale-response cancellation, map replacement, and `invalidateSize()`).
- Added `test_remove_archive_doctypes_reads_values_not_keys_from_legacy_row` to `camera_archive_management/patches/v1_0/test_migration_guards.py`.
- Added `test_event_includes_multiple_connected_cameras_outside_radius` to `camera_archive_management/camera_archive_management/doctype/motion_event/test_motion_event.py`.

## 7. CI Hardening: Linter Clean-Up, Translations & Workflow Actions

- **pre-commit now passes end-to-end** (`pre-commit run --all-files`, 12/12 hooks):
  - `.pre-commit-config.yaml`: added `camera_archive_management/public/vendor/.*` to the Prettier and ESLint `exclude` blocks (vendored `leaflet.js` produced 139 ESLint errors and a Prettier diff).
  - One-time, style-only `ruff format` (34 pre-existing files + files touched below) and `prettier@2.7.1` (12 pre-existing `.js` files, using `.editorconfig`: tabs, 99 columns). No logic changes; all JS `vm` harness tests still pass.
  - `geo/resolver.py`: loop variables `_` -> `_depth` (ruff `F402`: would shadow the newly imported `_` translator).
- **Server-side translations (Semgrep `frappe-missing-translate-function-*`, 191 findings -> 0):**
  - Wrapped all `frappe.throw` / `frappe.msgprint` literals (143) and Script Report column labels (40) in `_()`; converted 42 interpolating f-strings to `_("... {0} ...").format(...)`; added `from frappe import _` to 33 modules. Edits were applied by exact AST source positions; English output is unchanged.
  - Exception values are passed as `str(exc)` (`frappe-format-string-injection`).
  - `translations/ar.csv`: +48 Arabic rows (placeholder parity checked).
- **Other Semgrep fixes:**
  - `unchecked-frappe-permission-call` (ERROR, 4): `api/map.py` and `report/vehicle_movement_timeline/vehicle_movement_timeline.py` bind `frappe.has_permission(...)` to `can_read_vehicles` / `can_read_vehicle_types` before the conditional (same behaviour, rule-compliant).
  - `frappe-manual-commit` (1): removed `frappe.db.commit()` from `setup/dashboard.py:sync_number_cards`; its only caller is the `after_migrate` hook, which v16 runs inside the `@atomic` `Migration.post_schema_updates()` (commit on success, rollback on failure).
  - `frappe-sql-format-injection` (1): `patches/v1_0/remove_archive_doctypes.py` interpolates only allowlisted column identifiers; documented and suppressed with `# nosemgrep: frappe-sql-format-injection`.
- **GitHub Actions aligned with the Frappe v16 app boilerplate (`frappe/utils/boilerplate.py`):**
  - `ci.yml`: `actions/checkout@v6`, `actions/setup-python@v6`, `actions/setup-node@v6`.
  - `linter.yml`: `actions/checkout@v6`, `actions/setup-python@v6`, `actions/cache@v5`.
- **Tests:** `test_v16_compat.py` gained `test_user_facing_python_messages_are_translated` (verified failing on the pre-change tree) and `test_arabic_translations_preserve_placeholders_and_are_unique`; its fake `frappe` modules now provide an identity `_`.

## 8. Live Validation in CI & Fixes Found by It

- **Whitelisted argument type hints** (`cf90737`): 19 Semgrep `missing-argument-type-hint` WARNINGs → 0 across `api/map.py`, `api/natural_earth.py`, `api/spatial.py`, `api/tiles.py`. The modules use `from __future__ import annotations`, so Frappe's request-time `transform_parameter_types` skips these string annotations and HTTP coercion is unchanged (asserted by `test_whitelisted_arguments_are_annotated_but_not_runtime_enforced`).
- **`ci.yml` `tests` job:** tees `run-tests` output, emits a test-count summary and per-failure annotations, and fails when too few tests are discovered (guards against silent discovery loss; threshold now 190, see §9). Result at the time: 177/177 pass.
- **`ci.yml` `upgrade` job (new):** builds a Frappe 15 bench from the v15 baseline (`fca9add`), creates the synthetic demo scenario, backs up with files, restores onto a v16 bench (`version-16` branch, currently 16.63.1), runs `bench migrate`, then checks row counts for all 13 app DocTypes, unlogged patches, DocPerm/sort-field/Number Card contracts, Geo Boundary centroid coverage and File-row-vs-disk consistency on both sides. It then runs `bench build`, completes the setup wizard, serves the site and runs `.github/scripts/browser_smoke.py` (Playwright Chromium, English + Arabic RTL). Screenshots and the server log are uploaded as the `browser-smoke` artifact; server tracebacks are surfaced as annotations.
- **Fix — Vehicle Movement Timeline:** the thumbnail column label "Vehicle" (duplicate of the vehicle-name column, pre-existing on v15) is now "Vehicle Image". New `test_script_report_column_labels_are_unique`; the browser smoke also fails on duplicate live labels or empty reports.
- **Documented at the time, fixed in §9:** the Geo Boundary list map had no point markers on the seeded Natural Earth data because those records carried no `centroid_lat`/`centroid_lon` (identical on v15).

## 9. Follow-Up Fixes, Dock, Siraj Fallback, CI Matrix & Diagnostics

- **Geo Boundary centroids** (`14d0e32`): `GeoBoundary.validate` fills a missing `centroid_lat`/`centroid_lon` with `geo/geometry.py` `label_point()` (a point inside the largest polygon). The idempotent patch `patches/v1_0/backfill_geo_boundary_centroids.py` fills existing rows and never overwrites set values. The Geo Boundary list map now shows markers (CI upgrade: 177/177 centroids).
- **Map feature cap** (`39be1b0`): `get_custom_map_coords` reads at most `MAX_MAP_FEATURES = 5000` rows with an explicit order and returns `truncated`, `limit` and `skipped` (rows with missing or invalid coordinates). The three list-view map adapters show a translated alert when the result was truncated. It never depended on the list view's page size.
- **File lookup by URL** (`3a50a48`): `geo/files.py` `resolve_private_source_file()` replaces two unordered `File` lookups (`geo_dataset.py`, `jobs/geo.py`): the private row attached to the dataset, else the oldest private row; public rows are never used.
- **Siraj-Research fallback** (`2b3ed7e`, `6d0829a`): an installed Siraj that fails to import or lacks one of the four contract attributes is treated as absent and logged; a missing catalog layer is skipped. `companion_status()` reports the companion's state without settings values. A throttling bug that dropped the first failure on hosts up for less than 5 minutes was found by CI and fixed with a regression test.
- **Dock** (`7d1a77b`): `dock/camera_archive_management/camera_archive_management.json` puts the app in the v16 desk rail; covered by `test_dock.py`, a static check and the browser smoke.
- **CI** (`a98abda`, `825bf8f`, `b818562`, `74e6b44`, `32429a1`, `9144bcb`): the `tests` job is a matrix (exact `v16.62.2` tag, `version-16`, `version-16` + Siraj-Research) with a 190-test guard; the MariaDB service uses `MARIADB_ROOT_PASSWORD` (the variable the `mariadb` image documents, as in Frappe's own workflows). The `upgrade` job runs a real `bench worker` and `bench schedule`, checks `bench doctor`, then `.github/scripts/live_jobs_check.py` imports a GeoJSON dataset through the REST API and the worker, enqueues the app's daily Scheduled Job Type and checks its log, and checks guest refusal and the authenticated map endpoint. A Camera password encrypted on v15 must decrypt on v16 after migrate. `linter.yml` reports Semgrep findings as annotations. Harness fixes: the v15 `encryption_key` is copied only if present (v15 creates it lazily; `jq` printed `null`), and passed after `--` because Fernet keys can start with `-`.
- **Diagnostics** (`096f985`): `.github/scripts/collect_diagnostics.sh` builds `camera_archive_diagnostics.tar.gz` with a checksum file, `MANIFEST.sha256`, and redaction plus a fail-closed secret scan (`V16_DEPLOYMENT_GUIDE.md` §9).
- **Tests:** 205 bench tests (from 178), 84 offline.

## 10. Grouped Module Sidebar

- **Sidebar** (`653d4cf`, `fcf3401`): ships `camera_archive_management/sidebar/camera_archive_management/camera_archive_management.json`, a standard v16 `Sidebar` for the module, replacing the computed one (15 DocTypes in creation order, no groups). Layout: Home, Camera Archive Map, Camera, Motion Event, CAM Vehicle; *Map & Geographic Data*; *Reports* and *Setup* (start closed); CAM Geo Settings. No child tables. Legacy `type`/`link_type` columns so the same file imports on 16.62.2 and 16.63+. `ar.csv`: `Setup,الإعدادات` (Frappe's own wording).
- **Tests:** `test_sidebar.py` (10, offline), `test_sidebar_sync.py` (5, bench: import, icons in the framework sprite, order, Arabic labels, CAM Viewer filtering), browser smoke sidebar checks (en, ar). A first CI run caught a test defect — the per-user check resolved while the session was still Administrator, which Frappe's `is_item_allowed` passes everything for — fixed in `fcf3401`.
- **Totals:** 220 bench tests (126 integration + 94 unit), all passing on 16.62.2, 16.63.1 and 16.63.1 + Siraj-Research v2.9.6 (CI `47734682499`); offline 113 discovered, 94 pass, 19 bench-only.

