# Frappe v16 Migration Plan (`v16.62.2`)

- **Application:** `camera_archive_management` (`1.1.0` -> `1.2.0` or v16-compatible `1.1.0` line — keeping `__version__` update clean; see Task 1)
- **Target Baseline:** Frappe Framework **`v16.62.2`** (`version-16`, commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`)
- **Branch:** `arena/f866aff8-camera-archive-management`
- **Destructive DB operations in this plan:** **None.** All changes are reversible code, metadata, test, CI, and documentation updates.

---

## Workstream Plan

### 1. Runtime and Dependency Upgrades
- **Priority:** P1 (High)
- **Dependencies:** None
- **Files affected:** `pyproject.toml`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `.github/workflows/linter.yml`
- **Implementation details:**
  - `pyproject.toml`: set `requires-python = ">=3.14"`, `[tool.camera_archive_management]` `frappe-version = ">=16,<17"`, `frappe-branch = "version-16"`, `frappe-tested-version = "16.62.2"`, `[tool.ruff]` `target-version = "py314"`. Retain optional `shapely>=2,<3` (`2.2.0` ships `cp314` wheels).
  - `.pre-commit-config.yaml`: bump `pre-commit-hooks` to `v6.0.0` and `ruff-pre-commit` to `v0.14.10` (matching `frappe@v16.62.2`).
  - `.github/workflows/ci.yml`: bump Python to `3.14`, Node to `24`, MariaDB to `11.8`, Bench `--frappe-branch version-16`, job name to `Frappe v16 server tests`.
  - `.github/workflows/linter.yml`: bump Python to `3.14`.
- **Risks:** Package installation rejects Python `<3.14` (required by Frappe v16.62.2).
- **Verification:** `tomllib.loads()` on `pyproject.toml`; YAML parse check on `.pre-commit-config.yaml` and workflow files; CI execution on GitHub Actions.
- **Rollback:** `git revert` commit.

### 2. Framework Compatibility Fixes
- **Priority:** P3 (Low — prevents v16 deprecation warnings & v17 removal)
- **Dependencies:** None
- **Files affected:** `api/tiles.py`, `geo/online.py`
- **Implementation details:** Replace all 6 `frappe.cache()` calls with `frappe.cache`.
- **Risks:** None on Frappe v16 (`frappe.cache` is `RedisWrapper`).
- **Verification:** Grep confirms 0 remaining `frappe.cache(` calls; AST syntax check; live tests on v16.62.2.
- **Rollback:** `git revert` commit.

### 3. Python Backend Refactoring
- **Priority:** P2 (Medium)
- **Dependencies:** None
- **Files affected:** `camera_archive_management/camera_archive_management/doctype/motion_event/motion_event.py`, `camera_archive_management/patches/v1_0/remove_archive_doctypes.py`, `camera_archive_management/setup/dashboard.py`
- **Implementation details:**
  - Fix loop-body dedent in `MotionEvent._populate_nearby_cameras()` (lines 224–226).
  - Fix dict-key iteration bug in `remove_archive_doctypes.py:_motion_settings_values()` (lines 95–98).
  - Update docstring comment in `setup/dashboard.py` noting `number_card` remains outside `IMPORTABLE_DOCTYPES` in `v16.62.2`.
- **Risks:** Low; strictly fixes latent defects and documentation.
- **Verification:** Python AST check + unit tests (including new regression tests).
- **Rollback:** `git revert` commit.

### 4. Database and Query Builder Updates
- **Priority:** P0 (Critical) & P3 (Low)
- **Dependencies:** None
- **Files affected:** `api/map.py`, `api/natural_earth.py`, `doctype/camera/camera.py`, `doctype/motion_event/motion_event.py`, `doctype/vehicle_type/vehicle_type.py`, `report/camera_coverage/camera_coverage.py`, `report/geo_location_quality/geo_location_quality.py`, `report/vehicle_movement_timeline/vehicle_movement_timeline.py`, `geo/resolver.py`, `jobs/geo.py`, `patches/v1_0/{merge_camera_credentials,migrate_camera_photo_gallery,normalize_camera_geolocation,remove_archive_doctypes}.py`, `setup/demo_data.py`, `tasks/reconcile.py`
- **Implementation details:**
  - Replace `"count(name) as total"` with `{"COUNT": "name", "as": "total"}` in `api/map.py` and `api/natural_earth.py`.
  - Add explicit `order_by` to grouped and bounded queries (`vehicle asc`, `camera asc`, `name asc`).
  - Replace all 41 deprecated `limit_page_length=` kwargs with `limit=`.
- **Risks:** `{"COUNT": "name", "as": "total"}` is v16-specific syntax (intentional; app targets v16).
- **Verification:** Grep confirms zero raw SQL function strings in `get_all`/`get_list` and zero `limit_page_length=`; unit tests + live v16.62.2 SQL execution.
- **Rollback:** `git revert` commit.

### 5. DocType and Controller Updates
- **Priority:** P2/P3 (Medium/Low)
- **Dependencies:** None
- **Files affected:** All 14 `doctype/*/*.json` files
- **Implementation details:**
  - Deduplicate the repeated `System Manager` permission row in `cam_geo_settings.json`.
  - Change `"sort_field": "modified"` -> `"sort_field": "creation"` across all 14 DocType JSONs per official v16 guidance.
  - Leave `CameraArea` / `GeoAdminArea` `Document` inheritance untouched (documented in `V16_KNOWN_ISSUES.md` as high-risk to change without live nested-set rebuild verification).
- **Risks:** Default list sort changes from `modified DESC` to `creation DESC`; `bench migrate` drops the automatic `modified` index on these tables.
- **Verification:** `test_doctype_interface.py`, `test_workspace.py`, JSON validation, and live `bench migrate`.
- **Rollback:** `git revert` commit + `bench migrate`.

### 6. Hooks and Override Updates
- **Priority:** P2 (Medium)
- **Dependencies:** None
- **Files affected:** `camera_archive_management/hooks.py`, `camera_archive_management/public/images/camera_archive_logo.svg`, `camera_archive_management/api/map.py`
- **Implementation details:**
  - Add minimal clean app icon SVG at `public/images/camera_archive_logo.svg`.
  - Set `app_home = "/desk/camera-archive-management"` and `add_to_apps_screen` (with `logo`) in `hooks.py` pointing to `camera_archive_management.api.map.has_app_permission`. *(Superseded detail: `app_logo_url` was dropped during verification because v16.62.2 `get_app_logo()` would use it as the site-wide desk logo on a two-app bench.)*
  - Add `has_app_permission() -> bool` in `api/map.py` returning explicit `True`/`False` (never `None`).
  - Update comments referencing Frappe v15 to Frappe v16.62.2.
- **Risks:** `hooks.py` must stay importable without `frappe` installed (tested by `test_doctype_interface.py`).
- **Verification:** `test_doctype_interface.py` + `has_app_permission` test + live `/desk` verification.
- **Rollback:** `git revert` commit + `bench clear-cache`.

### 7. API and Permission Updates
- **Priority:** P2 (Medium)
- **Dependencies:** Task 4
- **Files affected:** `camera_archive_management/api/map.py`
- **Implementation details:** Restrict `get_custom_map_coords` from `@frappe.whitelist()` to `@frappe.whitelist(methods=["GET", "POST"])`. Confirm all state-changing endpoints (`queue_camera_resolution`, `queue_geo_dataset_import`, `resolve_coordinates(..., allow_external=1)`) enforce `POST`.
- **Risks:** None for `GET`/`POST` callers.
- **Verification:** Verify `@frappe.whitelist(methods=...)` on every endpoint across `api/*.py`.
- **Rollback:** `git revert` commit.

### 8. JavaScript and Frontend Updates
- **Priority:** P1 (High)
- **Dependencies:** Task 7
- **Files affected:**
  - `camera_archive_management/camera_archive_management/doctype/camera/camera_list.js`
  - `camera_archive_management/camera_archive_management/doctype/motion_event/motion_event_list.js`
  - `camera_archive_management/camera_archive_management/doctype/geo_boundary/geo_boundary_list.js`
- **Implementation details:**
  - Keep `get_coords_method: "camera_archive_management.api.map.get_custom_map_coords"` on all three `listview_settings` (required by v16 `list_view_select.js`).
  - Track `Promise.resolve(originalSetup.apply(this, arguments))` as `this.__camMapReady` before loading Siraj tiles (`Camera`) or rendering markers.
  - Wrap `MapView.prototype.render` cleanly with independent per-DocType guards to fetch `get_custom_map_coords` with `this.get_filters_for_args()`, drop stale responses using a per-instance request counter, populate `this.coords`, and call `this.render_map_data(features)` (while preserving `$paging_area`).
  - Update `render_map_data(features)` in `camera_list.js` and `motion_event_list.js` to accept `Array.isArray(features) ? features : (this.coords?.features || [])` and guard `!this.map`.
  - Confirm all existing helper function signatures extracted by `test_map_rendering.py` and `test_motion_map.py` remain unchanged at column 0 (`^function ...`).
- **Risks:** Patching `MapView.prototype` must remain strictly scoped to the three app DocTypes and order-independent when multiple list scripts load in the same Desk session.
- **Verification:** `node --check` on every JS file; existing `test_map_rendering.py` + `test_motion_map.py`; new Node.js v16 `MapView` regression test covering all 3 DocTypes + async `setup_view` + stale-request cancellation.
- **Rollback:** `git revert` commit + `bench build --app camera_archive_management`.

### 9. Workspace and Navigation Updates
- **Priority:** P3 (Low)
- **Dependencies:** Task 6
- **Files affected:** `README.md`, `docs/doctype-interface.md`, `camera_archive_management/docs/onboarding/README.md`, `camera_archive_management/docs/ar/onboarding/README.md`
- **Implementation details:**
  - Keep `workspace/camera_archive_management/camera_archive_management.json` intact (compatible with v16.62.2 `workspace.json` schema; do **not** create inert `workspace_sidebar/` JSON since v16.62.2 uses `Sidebar` and auto-computes a sidebar for every module).
  - Update `/app/camera-archive-management` -> `/desk/camera-archive-management` and v15 notes to v16.62.2.
- **Risks:** None.
- **Verification:** `test_workspace.py` + `test_doctype_interface.py`.
- **Rollback:** `git revert` commit.

### 10. Reports and Print Formats
- **Priority:** P4 (Performance / Low)
- **Dependencies:** Task 4
- **Files affected:** `camera_archive_management/camera_archive_management/report/vehicle_movement_timeline/vehicle_movement_timeline.py`
- **Implementation details:** Replace per-row `_visible_image()` query loop inside `execute()` with a single batched `File` lookup (500-URL chunks), retaining `_visible_image()` for backward compatibility with direct unit tests. Print formats: none exist.
- **Risks:** Low; permission logic (`len(matches) == 1` + `is_private` read check) is identical.
- **Verification:** Existing report test in `api/test_map.py` + Python syntax check + live report execution on v16.62.2.
- **Rollback:** `git revert` commit.

### 11. Integrations and Third-Party Applications
- **Priority:** P2 (Informational / Verification)
- **Dependencies:** None
- **Files affected:** None (documented in `V16_DEPLOYMENT_GUIDE.md` & `V16_KNOWN_ISSUES.md`).
- **Implementation details:** Preserve soft import of `siraj_research.tile_cache` and opt-in Nominatim reverse geocoding without modification to security boundaries or rate limits.

### 12. Automated Tests and Regression Fixes
- **Priority:** P3 (Low)
- **Dependencies:** Tasks 3, 4, 6, 8
- **Files affected:** 15 Frappe-dependent test files + new regression tests in `test_map_rendering.py` / `test_v16_compat.py` (or inside existing test modules).
- **Implementation details:**
  - Migrate all 15 files from `from frappe.tests.utils import FrappeTestCase` to `from frappe.tests import IntegrationTestCase`.
  - Update `api/test_map.py:403` (`limit_page_length` -> `limit`) and assert dict `{"COUNT": "name", "as": "total"}` in `api/test_map.py` and `api/test_natural_earth.py`.
  - Add regression test for single legacy `tabArchive Settings` row in `patches/v1_0/test_migration_guards.py`.
  - Add multi-connected-camera test in `doctype/motion_event/test_motion_event.py`.
  - Add framework-independent Node.js regression test for v16 `MapView` async `setup_view` + `render()` + `get_custom_map_coords` across `Camera`, `Motion Event`, and `Geo Boundary`, plus Python static contract tests ensuring zero v15 regressions (`FrappeTestCase`, `frappe.cache()`, `limit_page_length=`, raw `count(` strings in `get_list`/`get_all`).
- **Verification:** Run all framework-independent tests locally (Python + Node.js) and syntax-check all 15 Frappe-dependent test files. Record unexecuted Bench tests honestly in `V16_TEST_REPORT.md`.

### 13. Deployment and Production Readiness
- **Priority:** P1 (Required Deliverable)
- **Dependencies:** All prior tasks
- **Files affected:** `V16_MIGRATION_CHANGELOG.md`, `V16_TEST_REPORT.md`, `V16_DEPLOYMENT_GUIDE.md`, `V16_ROLLBACK_GUIDE.md`, `V16_KNOWN_ISSUES.md`
- **Verification:** Complete acceptance criteria matrix with honest distinction between Verified, Partially Verified, and Unverified (pending live Bench v16.62.2).
