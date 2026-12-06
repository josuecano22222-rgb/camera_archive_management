# Frappe v16 Test & Verification Report (`v16.62.2`)

- **Application:** `camera_archive_management` (`1.1.0`)
- **Target Framework:** Frappe Framework **`v16.62.2`** (`5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`)
- **Sandbox Runtimes:** Python `3.11.2` + Node.js `v22.22.3` (system), and **CPython `3.14.10`** (built from the official `python/cpython` `v3.14.10` source tag; no `ssl`/`zlib`/`ctypes`/`sqlite3`) + **Node.js `v24.23.0`** (npm-published `node-linux-x64@24` binary)
- **Live Bench / MariaDB / Redis Available in Sandbox:** **No**
- **Report Date:** 2026-12-04

> This report explicitly distinguishes **code inspection / static verification**, **executed offline automated tests**, and **unexecuted live Bench runtime tests**.

---

## 1. Automated Tests Executed in Sandbox (Verified)

Command executed:
```bash
python3 -m unittest \
  camera_archive_management.geo.test_tile_cache \
  camera_archive_management.geo.test_geometry \
  camera_archive_management.geo.test_natural_earth \
  camera_archive_management.camera_archive_management.test_doctype_interface \
  camera_archive_management.camera_archive_management.test_workspace \
  camera_archive_management.test_map_rendering \
  camera_archive_management.test_motion_map \
  camera_archive_management.camera_archive_management.test_v16_compat
```

| Test Module | Tests | Status | Duration / Notes |
|---|---:|---|---|
| `geo/test_tile_cache.py` | 14 | **PASS** | Atomic writes, locks, symlink rejection, SSRF/bounds, legacy path fallback |
| `geo/test_geometry.py` | 7 | **PASS** | WGS84 limits, decimal precision, polygon holes, multipolygon, haversine/bearing |
| `geo/test_natural_earth.py` | 19 | **PASS** | Catalog integrity, SHA-256 pins (18 layers), country lookup, choropleth quantiles (18 `def test_*` defs, 19 `unittest` cases) |
| `test_doctype_interface.py` | 10 | **PASS** | Field orders, permlevel-1 credentials, Arabic translations, hooks importability, view contracts |
| `test_workspace.py` | 8 | **PASS** | Workspace links, 4-element `filters_json`, Number Cards, charts, onboarding steps |
| `test_map_rendering.py` | 2 | **PASS** | Node.js `vm` verification of `camera_list.js` & `camera_archive_map.js` pin/popup rendering |
| `test_motion_map.py` | 3 | **PASS** | Node.js `vm` verification of `motion_event_list.js` clustering & popup rendering |
| `test_v16_compat.py` *(new)* | 16 | **PASS** | 9 static v16 contracts (incl. translation coverage: 0 untranslated `frappe.throw`/`msgprint`/report-label literals, full `ar.csv` coverage, placeholder parity), 6 Python unit tests (`_motion_settings_values`, `has_app_permission`, `_load_visible_image_map` w/ `limit=0` & chunking, `Camera._validate_image_gallery` `limit=0`, `MotionEvent._populate_nearby_cameras` multi-link & deleted-link, `_parse_map_datetime` UTC normalization), 1 Node.js v16 `MapView` harness (eager + lazy `list.bundle.js` Form→Map via `before_render()`, pre-`setup_view` coalescing, out-of-order cancellation, map replacement, `invalidateSize()`, unrelated passthrough) |
| **Total Executed** | **79** | **79 PASS / 0 FAIL** | Python 3.11.2 + Node 22.22.3: `1.126s`; **CPython 3.14.10 + Node 24.23.0: `1.271s`**; CPython 3.14.10 `-X dev -W error`: `1.554s` (baseline before migration: 63/63 in `1.163s`). The 15 Bench modules are reported by `unittest discover` as import errors (`No module named 'frappe'`) and are listed in §3. |

Additional Python 3.14 checks: all **102** `.py` files compile on CPython 3.14.10 with `SyntaxWarning`/`DeprecationWarning` promoted to errors; no imports of stdlib modules removed in 3.12–3.14 (`distutils`, `imp`, `asynchat`, `cgi`, `pipes`, `telnetlib`, `imghdr`, …) and no `datetime.utcnow()` / `utcfromtimestamp()` / `codecs.open()` / `ast.Num|Str` usage. Node 24.23.0: `node --check` **18/18**.

---

## 2. Static, Linter & Security Verification Executed in Sandbox (Verified)

| Check | Scope | Result |
|---|---|---|
| Python compilation (`py_compile`) & AST | All **102** `.py` files (`camera_archive_management/` + `scripts/`) | **PASS** (102/102; 0 `breakpoint()`, 0 merge conflict markers) |
| JavaScript syntax (`node --check`) | All **18** non-vendor `.js` files | **PASS** (18/18) |
| JSON validity (`json.loads`) | All **46** non-vendor `.json` files | **PASS** (46/46) |
| TOML validity (`tomllib.loads`) | `pyproject.toml` | **PASS** (1/1) |
| YAML validity (`PyYAML` `safe_load`) | `.pre-commit-config.yaml`, `.github/workflows/{ci,linter}.yml` | **PASS** (3/3) |
| Ruff check (`ruff==0.14.10`, `py314`) | `camera_archive_management/` + `scripts/` | **PASS** (0 errors after fixing `UP017` in `api/map.py:315` and `RUF046` in `geo/natural_earth.py:320`) |
| Ruff format (`ruff==0.14.10`) | Whole repo (`--check`) | **PASS** — one-time style-only pass reformatted the 34 pre-existing drifting files (plus files touched by the translation pass); 102/102 formatted |
| ESLint (`eslint@8.44.0`) | All **18** non-vendor `.js` files (errors + warnings) | **PASS** (0 errors, 0 warnings) |
| Prettier (`prettier@2.7.1`, `.editorconfig`: tabs / 99 cols) | All non-vendor `.js` | **PASS** — 12 pre-existing drifting files reformatted (style-only, all JS harness tests still pass); `public/vendor/` now excluded from Prettier/ESLint hooks |
| `pre-commit run --all-files` (`pre-commit 4.7.0`, repo config) | Whole repo (12 hooks) | **PASS** (12/12; previously failing: `ruff-format`, `prettier`, `eslint` on vendored `leaflet.js`) |
| Semgrep (`semgrep==1.188.0`, `frappe/semgrep-rules`) | `camera_archive_management/` (`*.py`, `*.js`, excl. vendor) | **0 ERROR, 19 WARNING** (was 216). Fixed: 191 missing `_()` (`frappe-missing-translate-function-python` / `-in-report-python`), 4 `unchecked-frappe-permission-call` (ERROR; permission result now bound to a variable), 1 `frappe-manual-commit` (`setup/dashboard.py`; v16 `after_migrate` runs inside the `@atomic` `post_schema_updates`), 1 `frappe-sql-format-injection` (allowlisted identifiers; documented `# nosemgrep`), plus 3 `frappe-format-string-injection` introduced and fixed during the pass (`str(exc)`). Remaining: 19 `missing-argument-type-hint` (WARNING, see Known Issues §3.12). `r/python.lang.correctness` (local registry clone): **0 findings**. |
| Dependency audit (`pip-audit==2.10.1`) | `pyproject.toml` + optional `shapely==2.2.0` | **PASS** (0 known vulnerabilities) |
| Companion repo check (`Siraj-Research@main`) | `pyproject.toml`, `hooks.py`, `tile_cache.py` (GitHub API) | **COMPATIBLE INTERFACE / v15 REPO** — `tile_cache.py` exports `LAYERS`, `_settings()`, `_ENABLE_FLAG` with 0 v15 DB/cache patterns; however `Siraj-Research@main` still declares `frappe~=15.0.0`, `>=3.10`, `route: "/app/siraj-research"` (no v16 branch). `api/tiles.py` fails closed cleanly when absent. |
| `frappe/frappe@v16.62.2` source verification | 25+ core framework files inspected via GitHub API | **PASS** |
| PyPI Python 3.14 wheel verification | `shapely==2.2.0` (`>=2,<3`) | **PASS** (18 `cp314` wheels published) |

---

## 3. Frappe Bench Integration Tests — Pending Live Environment (Unverified at Runtime)

The following **15** `IntegrationTestCase` modules (**97** test methods, including 2 new regression tests) require a live Frappe **`v16.62.2`** Bench site (Python 3.14, MariaDB 11.8, Redis) and could **not** be executed in this standalone sandbox:

| Test File | Methods | Key Coverage |
|---|---:|---|
| `api/test_map.py` | 23 | `get_custom_map_coords` (`COUNT` dict aggregate), `map_payload`, `File` visibility, `limit=0` |
| `api/test_natural_earth.py` | 13 | Catalog, layers, `get_layer(123)` validation, country profile, `movements` choropleth (`COUNT` dict aggregate) |
| `api/test_permissions.py` | 5 | Role permissions, Guest denial, permlevel-1 credential stripping |
| `api/test_tiles.py` | 7 | Shared tile proxy, rate limit, double opt-in fetch, breaker cache (`frappe.cache`) |
| `patches/v1_0/test_migration_guards.py` | 20 *(+1)* | Idempotency & fail-closed guards on all 10 patches + legacy row dict-value regression |
| `setup/test_demo_data.py` | 2 | Opt-in demo dataset flag & clean teardown |
| `doctype/cam_geo_settings/test_cam_geo_settings.py` | 3 | Single settings defaults & tile fetch opt-in validation |
| `doctype/cam_vehicle/test_cam_vehicle.py` | 3 | Vehicle creation & fallback image sync |
| `doctype/camera/test_camera.py` | 5 | Coordinate normalization, gallery validation, credential protection |
| `doctype/camera_area/test_camera_area.py` | 3 | Operational area hierarchy |
| `doctype/camera_nearby_camera/test_camera_nearby_camera.py` | 1 | Child table constraints |
| `doctype/camera_type/test_camera_type.py` | 2 | Core catalog preservation |
| `doctype/motion_event/test_motion_event.py` | 6 *(+1)* | Snapshot immutability, radius alerts, multi-connected-camera alert regression |
| `doctype/motion_event_nearby_camera/test_motion_event_nearby_camera.py` | 1 | Child table constraints |
| `doctype/vehicle_type/test_vehicle_type.py` | 3 | Image propagation on update |
| **Total Pending Bench Execution** | **97** | Run via `bench --site <site> run-tests --app camera_archive_management` |

*(Combined repo total: `79 + 97 = 176` runtime tests [`175` `def test_*` methods] across 23 test files.)*

---

## 4. Bugs Caught & Resolved During Testing

1. **Over-broad `try/catch` in v16 `MapView` adapters:** Initial draft of `render_custom_*_map()` wrapped `mapView.render_map_data(features)` inside `try/catch`, which hid a mock exception in Node.js (`0 !== 1`). Scoped `try/catch` strictly around `await frappe.call(...)` in all three `*_list.js` files so real rendering errors always surface.
2. **Pre-existing `remove_archive_doctypes.py:96` bug (`GAP-07`):** Verified via mocked unit test that `first_row.get(field)` returns actual values instead of column name strings.
3. **Pre-existing `motion_event.py:224-226` bug (`GAP-08`):** Fixed dedented loop body; added `test_event_includes_multiple_connected_cameras_outside_radius` (pending live Bench run).
4. **Ruff `0.14.10` (`py314`) lint findings:** Replaced `timezone.utc` with `datetime.UTC` (`UP017`) in `camera_archive_management/api/map.py:315` and removed redundant `int()` around `math.floor()` (`RUF046`) in `camera_archive_management/geo/natural_earth.py:320`; added `test_parse_map_datetime_uses_utc_normalization` regression test.
5. **Workspace chart blocks never rendered (pre-existing, v15 and v16):** content blocks referenced Dashboard Chart record names while Frappe's `block.js` `make()` matches child-row `label`; repointed the 5 blocks to row labels. `test_workspace.py` previously asserted the wrong join key; the corrected assertion fails on the original JSON (5 dangling refs listed) and passes after the fix.
6. **`app_logo_url` site-wide branding side effect (introduced earlier in this migration):** removed from `hooks.py`; v16.62.2 `get_app_logo()` uses `logos[1]` on a two-app bench. Regression assertion added to `test_v16_compat.py`.

---

## 5. Required Staging / CI Commands to Complete Runtime Verification

```bash
# 1. Run pre-commit & security linters (Python 3.14)
pre-commit run --all-files
pip-audit --desc on .

# 2. Install & migrate on a Frappe v16.62.2 Bench site (fresh + cloned v15 DB)
bench --site <staging_site> migrate
bench build --app camera_archive_management
bench --site <staging_site> clear-cache

# 3. Execute all 176 server & unit tests with Python 3.14
bench --site <staging_site> set-config allow_tests true
bench --site <staging_site> run-tests --app camera_archive_management

# 4. Run live deprecation-warning audit (confirm zero app-originated v17 warnings)
PYTHONWARNINGS=default bench --site <staging_site> run-tests --app camera_archive_management
```

---

## 6. Manual Functional Test Checklist (Staging Browser on Frappe `v16.62.2`)

- [ ] `/desk` Apps screen displays **Camera Archive Management** SVG tile for authorized CAM roles and hides it for `Guest` / unauthorized users.
- [ ] Clicking tile routes to `/desk/camera-archive-management`; auto-computed v16 `Sidebar` exposes DocTypes, Reports, and Camera Archive Map.
- [ ] All 5 Number Cards and 5 Dashboard Charts load values without JS console errors or HTTP 4xx/5xx.
- [ ] Onboarding checklist (`Camera Archive Management Setup`) displays when `System Settings.enable_onboarding` is enabled.
- [ ] `Camera` -> List / Image / **Map** view switcher: Map loads shared Siraj tiles (if configured), circular camera portrait pins, hover/click popups, photo gallery prev/next, filter refresh.
- [ ] `Motion Event` -> **Map** view: clusters and single vehicle markers render from `latitude_snapshot`/`longitude_snapshot` with total vehicle movement counts.
- [ ] `Geo Boundary` -> **Map** view: centroid markers render with clickable boundary links (`title` populated).
- [ ] `Geo Gazetteer Place` -> **Map** view: stock v16 `MapView` still renders unaffected.
- [ ] Custom Page `/desk/camera-archive-map`: offline snapshot cache (IndexedDB), movement replay, geodesic measure, coordinate copy, Natural Earth 18 vector layers, `cameras` & `movements` choropleth theming, Arabic RTL switching.
- [ ] `Camera` form: hidden `location` Geolocation control + Leaflet.Draw edit works; permlevel-1 **Access Credentials** tab visible only to `System Manager`, invisible & stripped from API/report reads for `CAM Viewer` / `CAM Operator` / `CAM Analyst`.
- [ ] `Motion Event` form: create, submit (captures snapshots), verify nearby-camera alerts for 2+ explicitly connected peer cameras outside radius.
- [ ] Script Reports: `Camera Coverage`, `Geo Location Quality`, `Vehicle Movement Timeline` (verify single batched `File` lookup, private image permission enforcement).
- [ ] Background jobs: `Geo Dataset` upload triggers `queue_geo_dataset_import` via RQ worker without transaction warnings; daily `requeue_pending_work` executes cleanly.
