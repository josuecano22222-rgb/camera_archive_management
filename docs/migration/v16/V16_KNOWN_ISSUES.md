# Frappe v16 Known Issues, Limitations & Follow-Ups (`v16.62.2`)

- **Application:** `camera_archive_management` (`1.1.0`)
- **Target Baseline:** Frappe Framework **`v16.62.2`** (`5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`)
- **Date:** 2026-12-04

---

## 1. Live Runtime Validation Status

Live checks run in GitHub Actions on PR #3 (`.github/workflows/ci.yml`). The `tests` job is a matrix of three legs, so the pinned tag is executed rather than inferred:

| Leg | Frappe | Result (CI run `47729062145`, `9144bcb`) |
|---|---|---|
| `v16.62.2` | **16.62.2** (`5cd95b9`, the exact tag) | **220/220 pass** (126 integration + 94 unit) |
| `version-16` | 16.63.1 (`042b589`) | **220/220 pass** |
| `version-16 + siraj_research` | 16.63.1 + Siraj-Research `497eda3` | **220/220 pass**; `companion_status`: installed, importable, `contract_ok`, `settings_ok`, layers aerial/hybrid/standard |

The job fails if fewer than 190 tests are discovered. Python 3.14, MariaDB 11.8 (`MARIADB_ROOT_PASSWORD`), Redis.

1. **v15 → v16 `bench migrate` — EXECUTED (CI, `upgrade` job):** a Frappe 15.130.0 site built from the v15 baseline (`fca9add`) with the synthetic demo scenario is backed up with files, restored onto a v16 bench (`version-16` = 16.63.1) and migrated. Row counts of all 13 app DocTypes are identical (Camera 12, Motion Event 72, Geo Boundary 177, Geo Boundary Geometry 177, Motion Event Nearby Camera 288, CAM Vehicle 8, Vehicle Type 12, Camera Type 7, Camera Area 4, Geo Dataset 1); 0 unlogged patches; `CAM Geo Settings` 2 DocPerm rows; 5 Number Cards; no non-`creation` `sort_field`; Geo Boundary centroids **177/177** after the backfill patch; every `File` row has its bytes on disk on both sides (32 public files).
2. **Workers, scheduler, REST — see §1.1.**
3. **`bench build` + browser smoke — EXECUTED (CI, Chromium via Playwright, `.github/scripts/browser_smoke.py`):** apps-screen entry with logo, the app's Dock entry in the desk rail, workspace (5 number cards, 5 charts, 15 shortcuts), native MapView for Camera / Motion Event / Geo Boundary (point markers from centroids), `/desk/camera-archive-map` (177 shapes), Camera map after a form round-trip (DEFECT-02 path), the 3 script reports with unique column labels, and an Arabic pass (`dir=rtl`). Uncaught app JS errors fail the job. Screenshots: `browser-smoke` artifact.
4. **Linters — EXECUTED (CI + local):** `Linters` workflow on `825bf8f`: Semgrep (`frappe/semgrep-rules` + `r/python.lang.correctness`) **exit 0, 0 findings**, reported as an annotation on every run; `pip-audit` 0 vulnerabilities; `pre-commit run --all-files` 12/12 hooks. On `096f985` Semgrep failed. The log could not be downloaded, so the finding was not seen; the only candidate (implicit string concatenation inside a list in `live_jobs_check.py`, a `python.lang.correctness` pattern) was removed in `02c810a`.
5. **Not executed anywhere:** a migrate of a **real production backup** (only synthetic demo data was migrated), `ControlGeolocation` + Leaflet.Draw drawing interactions, tile-pack/Natural-Earth imports with real datasets, and manual visual review by a human. These remain staging tasks (`V16_DEPLOYMENT_GUIDE.md`).

### 1.1 Workers, scheduler and REST API (live)

**EXECUTED (CI `upgrade` job, run `47729062145`, all steps green) on the migrated v16 site (16.63.1), with a real `bench worker` (short, default, long) and `bench schedule`:**

| Check | Result |
|---|---|
| `bench doctor` | Workers online: 1; scheduler enabled |
| API keys | created with the framework's `generate_keys` (`bench execute`) |
| RQ worker: Geo Dataset import over REST (`upload_file` → `/api/resource/Geo Dataset` → `queue_geo_dataset_import`) | `Complete` after 2.0 s; 2 boundaries, both with centroids, parent link resolved; test rows deleted afterwards |
| Scheduler: app's daily Scheduled Job Type (`reconcile.requeue_pending_work`) enqueued with `execute_event` | Scheduled Job Log `Complete` after 2.0 s |
| Guest call to `tiles.config` | HTTP 403 |
| Authenticated `tiles.config` | layers `[]`, `fetch_enabled=false` (no tile provider configured: the safe default) |
| Authenticated `get_custom_map_coords` (Geo Boundary) | 177 features, `truncated=false` |
| Encrypted credential | a Camera password encrypted on v15 decrypts on v16 after migrate |
| Worker/scheduler logs | no traceback through this app |

Found and fixed while making this step pass (all in the CI harness, not in the app): the v15 demo site had no `encryption_key` (v15 creates it lazily), so the harness wrote the literal string `null` as the v16 key and every encryption failed; and a Fernet key that starts with `-` was rejected by `bench set-config` unless passed after `--`. Both are now in `V16_DEPLOYMENT_GUIDE.md` §4, because an operator copying the key by hand can hit them too.

---

## 2. Backward Compatibility Trade-Offs (Intentional)

- **Not dual-compatible with Frappe v15:** Replacing raw `"count(name) as total"` with v16's dict aggregate syntax `{"COUNT": "name", "as": "total"}` (`api/map.py`, `api/natural_earth.py`) and pinning `requires-python = ">=3.14"` make this branch **Frappe v16-only**. Keep v15 deployments on the `main` / v15 release tag (`fca9add00fec4d9708e22ab889f6b288366813e1`).
- **Default list sorting changed from `modified` to `creation`:** All 14 DocTypes now set `"sort_field": "creation"` per official v16 guidance (reduces write contention by dropping the automatic `modified` index). `tasks/reconcile.py` still queries `Geo Dataset` with `order_by="modified asc, name asc"`, which is safe because `Geo Dataset` tables are very small (tens of rows). If a deployment accumulates thousands of `Geo Dataset` records, add a database index on `tabGeo Dataset.modified`.

---

## 3. Architectural Debt & Follow-Ups

1. **`Camera Area` and `Geo Admin Area` inherit `Document`, not `NestedSet` (`INFO-02`):**
   - Both DocTypes declare `"is_tree": 1`, `lft`, `rgt`, `old_parent`, and `nsm_parent_field`, yet their Python controllers (`camera_area.py`, `geo_admin_area.py`) subclass `frappe.model.document.Document` rather than `frappe.utils.nestedset.NestedSet`.
   - **Risk of changing blindly:** Converting to `NestedSet` changes validation/delete semantics and requires running `rebuild_tree()` on existing production sites. Left untouched during v16 migration; evaluate in a separate task with staging DB verification.
2. **MariaDB-specific backtick quoting in legacy v1.0 patches (`INFO-03`):**
   - `patches/v1_0/merge_camera_credentials.py` and `patches/v1_0/remove_archive_doctypes.py` use MariaDB backticks (`` `tab...` ``) in raw SQL/DDL inside `if table_exists(...)` guards.
   - Safe on **MariaDB 11.8** (primary Frappe v16 target) and skipped on fresh sites that lack the retired tables. Would require identifier quoting updates (`frappe.qb` or DB-dialect quoting) before upgrading a pre-1.0 site on **PostgreSQL 18**.
3. **Optional `siraj_research` companion app (`INFO-04`) — coexistence TESTED; Siraj itself NOT migrated:**
   - `api/tiles.py` uses four private attributes of `siraj_research.tile_cache` (`LAYERS`, `_ENABLE_FLAG`, `_settings`, `_resolve_url`); frontend scripts inspect optional `window.sirajIcons` / `window.sirajColours`.
   - **Fallback (`2b3ed7e`, `6d0829a`):** if Siraj is absent the map silently serves the local tile cache; if it is installed but fails to import (for example a build not ported to v16) or lacks any contract attribute, it is treated as absent and the failure is logged (throttled to once per 5 minutes; the first failure always logs). A missing catalog layer is skipped instead of raising. `companion_status()` (`bench --site <site> execute camera_archive_management.api.tiles.companion_status`) reports installed / importable / missing attributes / layers, never settings values. Covered by `TestSirajCompanionFallback` (7 tests).
   - **Coexistence:** the CI leg `version-16 + siraj_research` installs Siraj-Research next to this app on a v16 site and runs the full suite. It used `main` (`497eda3`, v2.2.0, still `frappe~=15.0.0`) until `058fece` (205/205, contract OK); it is now pinned to tag **`v2.9.6`** (`15a05e3`, branch `arena/528970d5-siraj-research`), the release deployed on the user's bench.
   - **Siraj-Research v2.9.6 is a v16 port** (done in that repository, not here): `requires-python = ">=3.14,<3.15"`, Frappe v16. Its `tile_cache.py` still defines `LAYERS` (standard, aerial, hybrid, plus others), `_ENABLE_FLAG`, `_settings()` and `_resolve_url(spec, s, variant, z)`, the same signature this app calls (`geo/tile_cache.py` `_source_url`). Since 2.9.6, `_resolve_url` raises when a layer needs an API key that is not set; none of the three layers this app uses needs one, and the call is already inside a `try` that degrades to "upstream unavailable". Its `add_to_apps_screen` route is still `/app/siraj-research` (Frappe redirects `/app` to `/desk`); that is Siraj's to change.
4. **Native `MapView` prototype patching (`camera_list.js`, `motion_event_list.js`, `geo_boundary_list.js`):**
   - Because Frappe v16's `MapView` dropped `get_coords_method` execution without adding a declarative hook for nonstandard coordinate fields (`latitude_snapshot`/`longitude_snapshot`, `centroid_lat`/`centroid_lon`), the app wraps `MapView.prototype.{setup_view, render, render_map_data}` with per-DocType guards.
   - If a future Frappe v16 minor/v17 release introduces an official `MapView` subclass registration or custom coordinate hook, migrate off prototype patching.
5. **Legacy ESLint v8 config (`.eslintrc` + `.pre-commit-config.yaml`):**
   - `.pre-commit-config.yaml` uses `mirrors-eslint v8.44.0` and `mirrors-prettier v2.7.1` with legacy `.eslintrc` (no root `package.json`). Still works in pre-commit today; plan an eventual upgrade to ESLint v9 flat config when updating JS tooling.
6. **`ruff` pre-commit hook alias:**
   - `.pre-commit-config.yaml` uses `ruff-pre-commit v0.14.10` with `id: ruff` (valid alias for `ruff-check`). Future major versions of `ruff-pre-commit` may require renaming `id: ruff` to `id: ruff-check`.
7. **Module `Sidebar` — SHIPPED (`653d4cf`, `fcf3401`):**
   - The computed v16 sidebar listed the first 15 DocTypes in creation order with no groups. The app now ships a grouped standard sidebar (`camera_archive_management/sidebar/camera_archive_management/camera_archive_management.json`; layout in `V16_DEPLOYMENT_GUIDE.md` §6). Written from the framework sources and the ERPNext/HRMS `version-16` files rather than **Export to App**, then verified: imported by migrate on 16.62.2 and 16.63.1, resolved per user and per language by the framework (`test_sidebar_sync.py`), and drawn in the browser on the v15 → v16 upgrade path in en and ar.
   - Child-table DocTypes (`Camera Nearby Camera`, `Motion Event Nearby Camera`, `Geo Boundary Geometry`) remain linked in the workspace (required for discoverability) but are grouped under their parent domain cards; Frappe's permission check hides them from users who cannot read the child table.
8. **Indirect Python dependencies (`requests`, `Werkzeug`):**
   - Both are required by and bundled in `frappe@v16.62.2` (`requests~=2.33.0`, `Werkzeug==3.1.9`). Not duplicated in `pyproject.toml` to keep version ownership with Bench/Frappe.
9. **`Dock` record (desk rail) — SHIPPED (`7d1a77b`):**
   - `camera_archive_management/dock/camera_archive_management/camera_archive_management.json` declares one `Sidebar` item for the `Camera Archive Management` module (icon `geo-pin-soft`), in the same shape as the ERPNext and HRMS `version-16` docks. Frappe imports it on install and migrate (`frappe/model/sync.py` `APP_ROOTED_DOCTYPES`).
   - `test_v16_compat.py` checks the file statically; `test_dock.py` (bench) checks that the framework imports it and resolves the entry through `get_app_entry_set`; the browser smoke asserts the rail entry. It was not produced with **Export to App** on a live site (no interactive v16 site was available): the JSON was written from the framework sources and the ERPNext/HRMS examples, then verified by the import test.
10. **`File` lookup by `file_url` — FIXED (`3a50a48`):**
   - `geo_dataset.py` and `jobs/geo.py` looked up a `File` by non-unique `file_url` without `order_by`, so with duplicate rows v16's `creation desc` default could pick a different row than v15. Both now call `geo/files.py` `resolve_private_source_file()`: the private row attached to the dataset, else the oldest private row with that URL; public rows are never used. Tests: `geo/test_files.py` (6, incl. Frappe's attach-on-save behaviour).
11. **Workspace widget naming:**
   - Workspace content blocks are resolved by child-row **label** in `frappe/public/js/frappe/views/workspace/blocks/block.js` `make()`. The 5 chart blocks previously referenced Dashboard Chart record names (pre-existing defect present on v15 too: the charts rendered as empty wrappers); they now reference the row labels, and `test_workspace.py` enforces the label join for charts and number cards.
12. **`@frappe.whitelist` argument type hints — RESOLVED (`cf90737`):**
   - All 19 previously unannotated parameters across the 12 whitelisted endpoints in `api/spatial.py`, `api/natural_earth.py`, `api/map.py`, `api/tiles.py` are now annotated (Semgrep `missing-argument-type-hint`: 19 → 0). The modules use `from __future__ import annotations`, so the hints are strings and Frappe's `transform_parameter_types` skips them: HTTP payload coercion is unchanged, which `test_v16_compat.py` asserts. The live `api/test_permissions.py` / `api/test_map.py` suites pass in CI.
13. **Translations for server messages:**
   - All `frappe.throw`/`frappe.msgprint` literals and report column labels are now wrapped in `_()` (225 call sites, incl. 42 f-strings converted to `_("… {0} …").format(...)`, exception values passed as `str(exc)` per `frappe-format-string-injection`). 48 new Arabic rows were added to `translations/ar.csv`; `test_v16_compat.py` enforces 0 untranslated literals, full Arabic coverage of Python `_()` strings, unique sources and identical `{n}` placeholders. The Arabic wording is machine-authored and should get a native-speaker review.

---

14. **Geo Boundary list MapView had no point markers — FIXED (`14d0e32`):**
   - The Natural Earth seed filled geometry but no `centroid_lat`/`centroid_lon` (0/177, also on v15), so the list map was empty. `GeoBoundary.validate` now fills a missing centroid with `geo/geometry.py` `label_point()` (a point inside the largest polygon, not the bounding-box centre), and the idempotent patch `patches/v1_0/backfill_geo_boundary_centroids.py` fills existing rows without overwriting set values. CI upgrade: 177/177; offline check: 0 of 177 points outside their country.
15. **Vehicle Movement Timeline duplicate column label — FIXED:**
   - The thumbnail column was labelled "Vehicle", same as the vehicle-name column (pre-existing on v15). Renamed to "Vehicle Image" (Arabic `صورة المركبة` already present); `test_v16_compat.py` and the browser smoke now reject duplicate report labels.

---

## 4. Historical Release Runbook

- `docs/v1.1.0-release-runbook.md` was left unmodified as an immutable historical record of the v1.1.0 release on Frappe v15. Use `V16_DEPLOYMENT_GUIDE.md` and `V16_ROLLBACK_GUIDE.md` for Frappe v16.62.2 deployments.

---

## 5. Final Acceptance Criteria Matrix

| Criterion | Status | Evidence |
|---|---|---|
| Migration documentation deliverables | **VERIFIED** | `MIGRATION_DISCOVERY.md`, `V16_COMPATIBILITY_REPORT.md`, `V16_MIGRATION_PLAN.md`, `V16_MIGRATION_CHANGELOG.md`, `V16_TEST_REPORT.md`, `V16_DEPLOYMENT_GUIDE.md`, `V16_ROLLBACK_GUIDE.md`, `V16_KNOWN_ISSUES.md` |
| Known v16.62.2 breaking changes fixed | **VERIFIED (CI on the exact tag)** | `GAP-01` `COUNT` dict syntax, `GAP-02` MapView adapters, `GAP-03` Python 3.14 / Node 24 / MariaDB 11.8 pins; 220/220 on `v16.62.2` (CI `47734682499`) |
| v16 deprecations (v17 removal) eliminated | **VERIFIED** (static contract test) | 0 `FrappeTestCase`, 0 `frappe.cache()`, 0 `limit_page_length=` in app code |
| `/desk` navigation, apps screen, Dock | **VERIFIED (CI browser, 16.63.1)** | `app_home`, `add_to_apps_screen` with logo, shipped Dock (§3.9); `app_logo_url` intentionally not declared |
| Security boundaries & permissions preserved | **VERIFIED (CI bench)** | permlevel-1 credentials; all 12 whitelisted endpoints declare `methods=`; `api/test_permissions.py`; guest `tiles.config` refused live (§1.1) |
| Full bench test suite on v16 | **VERIFIED (CI)** | 220/220 on 16.62.2, 16.63.1 and 16.63.1 + Siraj (CI `47734682499`) |
| Offline tests (no Frappe) | **VERIFIED** | 113 discovered: 94 pass; the other 19 are bench-only modules that import `frappe` (run in CI) |
| `bench migrate` & `bench build` (v15 → v16) | **VERIFIED on synthetic data (CI)**; production clone **NOT DONE** | `upgrade` job, row counts identical, centroids 177/177 |
| Workers, scheduler, REST on a live site | **VERIFIED (CI, 16.63.1)** | §1.1: worker import, scheduled job log, guest 403, map 177 features, v15 credential decrypts |
| Geospatial edge cases (empty, single, many, missing/invalid coords, > cap, restricted) | **VERIFIED (CI bench)** | `api/test_map.py`; cap `MAX_MAP_FEATURES=5000` with `truncated`/`skipped` and a user alert |
| Siraj-Research coexistence / fallback | **VERIFIED**; Siraj v16 port **NOT DONE** (separate repo, not authorized) | §3.3 |
| Linters (`ruff`, `eslint`, `semgrep`, `pip-audit`, `npm audit`) | **VERIFIED (CI + local)** | pre-commit 12/12; Semgrep 0; pip-audit 0; Leaflet 1.9.4 (latest) `npm audit` 0 |
| End-to-end browser verification | **VERIFIED automated (CI Chromium, en + ar)**; human visual review **NOT DONE** | `browser-smoke` artifact |
| Arabic translations | **Machine-authored**; native review **NOT DONE** | `test_v16_compat.py` coverage checks |
