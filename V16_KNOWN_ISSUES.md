# Frappe v16 Known Issues, Limitations & Follow-Ups (`v16.62.2`)

- **Application:** `camera_archive_management` (`1.1.0`)
- **Target Baseline:** Frappe Framework **`v16.62.2`** (`5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`)
- **Date:** 2026-12-04

---

## 1. Live Runtime Validation Status

Live checks now run in GitHub Actions on PR #3 (`.github/workflows/ci.yml`, run `47715872935` on `3142a4a`, all jobs green). **Important:** the CI benches install Frappe from the `version-16` branch, which resolved to **Frappe 16.63.1** (`042b589`), not the pinned `v16.62.2` tag. Behaviour on exactly `v16.62.2` is therefore inferred (same major line, static analysis against `5cd95b9`), not executed.

1. **Bench test suite — EXECUTED (CI, `tests` job):** 177 tests discovered and passing (97 integration + 80 unit) on Python 3.14 / MariaDB 11.8 / Redis. The job fails if fewer than 150 tests are discovered.
2. **v15 → v16 `bench migrate` — EXECUTED (CI, `upgrade` job):** a Frappe 15.130.0 site built from the v15 baseline (`fca9add`) with the synthetic demo scenario is backed up with files, restored onto a v16 bench and migrated. Row counts of all 13 app DocTypes are identical before/after (e.g. Camera 12, Motion Event 72, Geo Boundary 177, Motion Event Nearby Camera 288); 0 unlogged patches; `CAM Geo Settings` has 2 DocPerm rows; 5 Number Cards; no non-`creation` `sort_field`; every `File` row has its bytes on disk on both sides.
3. **`bench build` + browser smoke — EXECUTED (CI, Chromium via Playwright, `.github/scripts/browser_smoke.py`):** apps-screen entry with logo (HTTP 200), workspace (5 number cards, 5 charts, 15 shortcuts), native MapView for Camera (12 markers) / Motion Event (8) / Geo Boundary (container renders, see §3.14), `/desk/camera-archive-map` (177 shapes), Camera map after a form round-trip (DEFECT-02 path), the 3 script reports with unique column labels, and an Arabic pass (`dir=rtl`, Arabic map, Arabic report labels). Uncaught app JS errors fail the job. Screenshots are uploaded as the `browser-smoke` artifact.
4. **Linters — EXECUTED (CI + local):** `Linters` workflow green (Semgrep with `frappe/semgrep-rules`: 0 findings of any level; `pip-audit`: 0 vulnerabilities); `pre-commit run --all-files` 12/12 hooks.
5. **Not executed anywhere:** a migrate of a **real production backup** (only synthetic demo data was migrated), `ControlGeolocation` + Leaflet.Draw drawing interactions, tile-pack/Natural-Earth imports with real datasets, and manual visual review by a human. These remain staging tasks (`V16_DEPLOYMENT_GUIDE.md`).

---

## 2. Backward Compatibility Trade-Offs (Intentional)

- **Not dual-compatible with Frappe v15:** Replacing raw `"count(name) as total"` with v16's dict aggregate syntax `{"COUNT": "name", "as": "total"}` (`api/map.py`, `api/natural_earth.py`) and pinning `requires-python = ">=3.14"` make this branch **Frappe v16-only**. Keep v15 deployments on the `main` / v15 release tag (`fca9add00fec4d9708e22ab889f6b288366813e1`).
- **Default list sorting changed from `modified` to `creation`:** All 14 DocTypes now set `"sort_field": "creation"` per official v16 guidance (reduces write contention by dropping the automatic `modified` index). `tasks/reconcile.py` still queries `Geo Dataset` with `order_by="modified asc, name asc"`, which is safe because `Geo Dataset` tables are very small (tens of rows). If a deployment accumulates thousands of `Geo Dataset` records, add a database index on `tabGeo Dataset.modified`.

---

## 3. Architectural Debt Noted (Intentionally Not Changed During Migration)

1. **`Camera Area` and `Geo Admin Area` inherit `Document`, not `NestedSet` (`INFO-02`):**
   - Both DocTypes declare `"is_tree": 1`, `lft`, `rgt`, `old_parent`, and `nsm_parent_field`, yet their Python controllers (`camera_area.py`, `geo_admin_area.py`) subclass `frappe.model.document.Document` rather than `frappe.utils.nestedset.NestedSet`.
   - **Risk of changing blindly:** Converting to `NestedSet` changes validation/delete semantics and requires running `rebuild_tree()` on existing production sites. Left untouched during v16 migration; evaluate in a separate task with staging DB verification.
2. **MariaDB-specific backtick quoting in legacy v1.0 patches (`INFO-03`):**
   - `patches/v1_0/merge_camera_credentials.py` and `patches/v1_0/remove_archive_doctypes.py` use MariaDB backticks (`` `tab...` ``) in raw SQL/DDL inside `if table_exists(...)` guards.
   - Safe on **MariaDB 11.8** (primary Frappe v16 target) and skipped on fresh sites that lack the retired tables. Would require identifier quoting updates (`frappe.qb` or DB-dialect quoting) before upgrading a pre-1.0 site on **PostgreSQL 18**.
3. **Optional `siraj_research` companion app (`INFO-04`):**
   - `api/tiles.py` and `geo/tile_cache.py` soft-import `siraj_research.tile_cache`; frontend scripts inspect optional `window.sirajIcons` / `window.sirajColours`.
   - Read-only inspection of `josuecano22222-rgb/Siraj-Research@main`: `siraj_research/tile_cache.py` still exports the three symbols `api/tiles.py` consumes (`LAYERS`, `_settings()`, `_ENABLE_FLAG`), but the app itself still targets Frappe v15 (`frappe~=15.0.0`, `requires-python >=3.10`, `add_to_apps_screen` route `/app/siraj-research`) and has no v16 branch. Migrate `Siraj-Research` to v16 before installing both apps on the same v16 Bench. When absent, `camera_archive_management` safely serves local cache tiles and fallback pins.
4. **Native `MapView` prototype patching (`camera_list.js`, `motion_event_list.js`, `geo_boundary_list.js`):**
   - Because Frappe v16's `MapView` dropped `get_coords_method` execution without adding a declarative hook for nonstandard coordinate fields (`latitude_snapshot`/`longitude_snapshot`, `centroid_lat`/`centroid_lon`), the app wraps `MapView.prototype.{setup_view, render, render_map_data}` with per-DocType guards.
   - If a future Frappe v16 minor/v17 release introduces an official `MapView` subclass registration or custom coordinate hook, migrate off prototype patching.
5. **Legacy ESLint v8 config (`.eslintrc` + `.pre-commit-config.yaml`):**
   - `.pre-commit-config.yaml` uses `mirrors-eslint v8.44.0` and `mirrors-prettier v2.7.1` with legacy `.eslintrc` (no root `package.json`). Still works in pre-commit today; plan an eventual upgrade to ESLint v9 flat config when updating JS tooling.
6. **`ruff` pre-commit hook alias:**
   - `.pre-commit-config.yaml` uses `ruff-pre-commit v0.14.10` with `id: ruff` (valid alias for `ruff-check`). Future major versions of `ruff-pre-commit` may require renaming `id: ruff` to `id: ruff-check`.
7. **Auto-computed `Sidebar` vs. curated JSON:**
   - In `v16.62.2`, `Workspace Sidebar` is inert and replaced by `Sidebar` (`frappe/desk/doctype/sidebar/`). No sidebar JSON was hand-authored without a live v16 schema export; Frappe auto-computes the module sidebar cleanly. Optional curated ordering can be exported from a running v16.62.2 site later.
8. **Indirect Python dependencies (`requests`, `Werkzeug`):**
   - Both are required by and bundled in `frappe@v16.62.2` (`requests~=2.33.0`, `Werkzeug==3.1.9`). Not duplicated in `pyproject.toml` to keep version ownership with Bench/Frappe.
9. **No shipped `Dock` record (desk rail):**
   - In `v16.62.2` an app's left-hand desk rail is a `Dock` document shipped at `<app>/dock/<app>/<app>.json` (`frappe/hooks.md`, `frappe/utils/boilerplate.py`, `frappe/model/sync.py` `APP_ROOTED_DOCTYPES`). Per the framework's own boilerplate, "an app that ships none has no rail: its sidebar gets a switcher in the header instead" — navigation still works (apps-screen tile, `/desk/camera-archive-management`, computed module sidebar).
   - Not hand-authored here: the record should be produced with **Manage Dock → Export to App** on a developer-mode v16.62.2 site so icon names and rows are validated by the running framework.
10. **`frappe.db.get_value("File", {"file_url": ...})` implicit ordering:**
   - `doctype/geo_dataset/geo_dataset.py:35` and `jobs/geo.py:19` look up a `File` by non-unique `file_url` without `order_by`. v16 changes the implicit order from `modified desc` to `creation desc`, so if duplicate `File` rows exist for one URL a different (newest-created) row may be picked. Normally there is one `File` per uploaded dataset URL; left unchanged as behaviour-neutral in the common case.
11. **Workspace widget naming:**
   - Workspace content blocks are resolved by child-row **label** in `frappe/public/js/frappe/views/workspace/blocks/block.js` `make()`. The 5 chart blocks previously referenced Dashboard Chart record names (pre-existing defect present on v15 too: the charts rendered as empty wrappers); they now reference the row labels, and `test_workspace.py` enforces the label join for charts and number cards.
12. **`@frappe.whitelist` argument type hints — RESOLVED (`cf90737`):**
   - All 19 previously unannotated parameters across the 12 whitelisted endpoints in `api/spatial.py`, `api/natural_earth.py`, `api/map.py`, `api/tiles.py` are now annotated (Semgrep `missing-argument-type-hint`: 19 → 0). The modules use `from __future__ import annotations`, so the hints are strings and Frappe's `transform_parameter_types` skips them: HTTP payload coercion is unchanged, which `test_v16_compat.py` asserts. The live `api/test_permissions.py` / `api/test_map.py` suites pass in CI.
13. **Translations for server messages:**
   - All `frappe.throw`/`frappe.msgprint` literals and report column labels are now wrapped in `_()` (225 call sites, incl. 42 f-strings converted to `_("… {0} …").format(...)`, exception values passed as `str(exc)` per `frappe-format-string-injection`). 48 new Arabic rows were added to `translations/ar.csv`; `test_v16_compat.py` enforces 0 untranslated literals, full Arabic coverage of Python `_()` strings, unique sources and identical `{n}` placeholders. The Arabic wording is machine-authored and should get a native-speaker review.

---

14. **Geo Boundary list MapView shows no point markers on seeded data:**
   - `api/map.py` maps `Geo Boundary` to `centroid_lat`/`centroid_lon`; the bundled Natural Earth seed fills geometry (`Geo Boundary Geometry`) but no centroids (CI: `Geo Boundary centroids=0/177`, identical on v15). The list map therefore renders an empty Leaflet container — boundaries are shown on `/desk/camera-archive-map` (177 shapes). Behaviour is unchanged from v15; computing centroids at import time is a functional enhancement, not a migration fix.
15. **Vehicle Movement Timeline duplicate column label — FIXED:**
   - The thumbnail column was labelled "Vehicle", same as the vehicle-name column (pre-existing on v15). Renamed to "Vehicle Image" (Arabic `صورة المركبة` already present); `test_v16_compat.py` and the browser smoke now reject duplicate report labels.

---

## 4. Historical Release Runbook

- `docs/v1.1.0-release-runbook.md` was left unmodified as an immutable historical record of the v1.1.0 release on Frappe v15. Use `V16_DEPLOYMENT_GUIDE.md` and `V16_ROLLBACK_GUIDE.md` for Frappe v16.62.2 deployments.

---

## 5. Final Acceptance Criteria Matrix

| Criterion | Status | Evidence |
|---|---|---|
| All 8 migration documentation deliverables created | **VERIFIED** | `MIGRATION_DISCOVERY.md`, `V16_COMPATIBILITY_REPORT.md`, `V16_MIGRATION_PLAN.md`, `V16_MIGRATION_CHANGELOG.md`, `V16_TEST_REPORT.md`, `V16_DEPLOYMENT_GUIDE.md`, `V16_ROLLBACK_GUIDE.md`, `V16_KNOWN_ISSUES.md` |
| Known v16.62.2 breaking changes fixed with official evidence | **VERIFIED** (code/static/unit) | `GAP-01` (`COUNT` dict syntax), `GAP-02` (`MapView` v16 adapters + Node harness), `GAP-03` (Python 3.14 / Node 24 / MariaDB 11.8 / `version-16` pins) |
| v16 deprecations (v17 removal) eliminated | **VERIFIED** (static contract test) | 0 `FrappeTestCase`, 0 `frappe.cache()`, 0 `limit_page_length=` across repo |
| v16 `/desk` navigation & app switcher configured | **VERIFIED (CI browser, 16.63.1)** | `app_home`, `add_to_apps_screen` (with SVG logo), `has_app_permission()` unit-tested against v16.62.2 `apps.py`/`boot.py` contracts; `app_logo_url` intentionally **not** declared (would replace the site-wide desk logo on a single-app bench); no `Dock` record shipped (header switcher instead of rail); live `/desk` visual check pending Bench |
| Security boundaries & permissions preserved | **VERIFIED (CI bench, 16.63.1)** | Permlevel-1 credentials verified in `test_doctype_interface.py`; all 12 `@frappe.whitelist` endpoints specify `methods=` and every browser caller uses an allowed verb; live RBAC test suite (`api/test_permissions.py`) pending Bench |
| Existing offline automated tests + new v16 regression tests pass | **VERIFIED** | 96 discovered offline: **81 PASS** + 15 modules that import `frappe` (run in CI instead); Python 3.11 and 3.14 |
| All Python/JS/JSON/TOML/YAML files parse without errors | **VERIFIED** | 102 `.py` (3.11 and 3.14), 18 `.js` (Node 22 and 24), 46 `.json`, `pyproject.toml`, 3 YAML |
| Full Frappe Bench test suite on v16 | **VERIFIED (CI, Frappe 16.63.1)** | 177/177 pass (97 integration + 80 unit), Python 3.14, MariaDB 11.8 |
| `bench migrate` & `bench build` (v15 → v16) | **VERIFIED on synthetic data (CI)**; production clone pending | `upgrade` job: v15 15.130.0 → v16 16.63.1, row counts identical, 0 unlogged patches, files intact |
| Linters (`ruff`, `eslint`, `semgrep`, `pip-audit`) pass | **VERIFIED (CI + local)** | pre-commit 12/12; Semgrep 0 findings (all levels); pip-audit 0 vulns |
| End-to-end browser verification | **VERIFIED automated (CI Chromium, en + ar)**; human visual review pending | `browser-smoke` artifact screenshots |
