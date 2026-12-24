# Developer guide

How to work on Camera Archive Management itself: set up a development bench, follow the code layout, run the tests and linters, and cut a release. Architecture is described in [architecture.md](architecture.md), the HTTP API in [api-reference.md](api-reference.md).

---

## 1. Development bench

Follow [installation.md](installation.md) §2–§7 (Python 3.14, Node 24, MariaDB or PostgreSQL, `bench init --frappe-branch version-16`). Then install the app from **your clone** instead of GitHub, so edits are live:

```bash
cd ~/frappe-bench
bench get-app camera_archive_management ~/src/camera_archive_management   # path to your git clone
bench new-site dev.localhost --admin-password admin --db-root-password <root>
bench --site dev.localhost install-app camera_archive_management
bench --site dev.localhost set-config developer_mode 1
bench --site dev.localhost set-config allow_tests true
bench --site dev.localhost set-config camera_archive_allow_demo_data true --parse
bench --site dev.localhost execute camera_archive_management.setup.demo_data.create_demo_scenario
bench use dev.localhost
bench start                                  # http://dev.localhost:8000
```

`bench get-app <path>` clones your local repository into `apps/`. Commit in your clone and pull into `apps/camera_archive_management`, or develop directly in `apps/camera_archive_management` and push from there. Optional: `bench pip install "shapely>=2,<3"` for faster geometry; results are identical without it.

With `developer_mode` on, saving a DocType, Report, Workspace, Number Card or Sidebar in the desk writes its JSON back into the app. Review those diffs carefully: Frappe also rewrites `modified` timestamps and key order.

## 2. Repository layout

```text
camera_archive_management/                 repository root
├── camera_archive_management/             Python package (the Frappe app)
│   ├── hooks.py                           app wiring: fixtures, assets, doc_events, scheduler, after_migrate
│   ├── patches.txt, patches/v1_0/         data migrations (pre_model_sync / post_model_sync)
│   ├── camera_archive_management/         the Frappe *module*
│   │   ├── doctype/                       26 app DocTypes (controllers, JSON, list/form JS, tests)
│   │   ├── report/                        11 reports
│   │   ├── page/camera_archive_map/       the Leaflet map page
│   │   ├── workspace/, number_card/, module_onboarding/, onboarding_step/
│   │   ├── sidebar/<name>/<name>.json     6 shipped v16 Sidebars
│   │   └── test_*.py                      module-level tests (workspace, sidebar, dock, v16 compat, release)
│   ├── api/                               whitelisted endpoints: map, natural_earth, spatial, tiles
│   ├── geo/                               pure-Python geometry, resolver, Natural Earth, tile cache
│   ├── jobs/                              background jobs (dataset import, bulk resolution)
│   ├── tasks/                             scheduled jobs (daily reconciliation)
│   ├── setup/                             seed reference data, number cards, demo scenario
│   ├── dock/                              v16 Dock entry
│   ├── fixtures/                          roles, dashboard charts
│   ├── data/                              bundled reference data and Natural Earth pack (+ catalog.json pins)
│   ├── public/                            JS/CSS, vendored Leaflet plugins (see public/vendor/NOTICE.md)
│   ├── translations/                      en.csv, ar.csv
│   ├── change_log/v2/                     in-desk "What's new" notes
│   └── docs/                              in-app docs (tile cache, offline storage, onboarding en/ar)
├── docs/                                  this documentation set
├── scripts/build_natural_earth_bundle.py  rebuilds the Natural Earth pack from a pinned revision
└── .github/                               CI, linters, diagnostics and smoke-test scripts
```

## 3. Conventions

- **Python 3.14 and Frappe v16 only.** Use `frappe.qb` or `frappe.get_all` with explicit `fields`, `order_by` and `limit`. v16 `get_all` is unbounded by default, so always cap it.
- **Both databases.** Use Frappe's functions, and the helpers in `utils/database.py` for text that people type. The rules are in [databases.md §8](databases.md#8-rules-for-developers). Run the suite on MariaDB and on PostgreSQL.
- **Permissions in the controller and API, not the UI.** Every whitelisted method checks permission explicitly (`frappe.has_permission`, `frappe.throw(..., frappe.PermissionError)`). Guests are rejected. Mutating endpoints use `methods=["POST"]`.
- **No silent network.** Anything that leaves the server (geocoding, tiles) is off by default, opt-in via CAM Geo Settings, time-boxed and circuit-broken.
- **Bounded work.** Input sizes are capped (`MAX_*` constants). Background jobs use deterministic `job_id` and `deduplicate=True`.
- **Translations.** Wrap user-facing strings in `_()` (Python) or `__()` (JS) and add the Arabic text to `translations/ar.csv`. Keep the `{0}` placeholders identical.
- **Patches.** Add new patches to `patches/v2_x/` and list them in `patches.txt`, never edit an applied one. They must be idempotent and fail closed on ambiguous data (see `merge_camera_credentials`).
- **Assets.** Non-bundle JS/CSS in `app_include_*` get a content-hash query in `hooks.py`, so browsers refetch on change. Keep that when adding files.
- **Lint.** Ruff (lint and format, line length 110, tabs), Prettier and ESLint for JS, plus the standard pre-commit hygiene hooks. Never weaken a rule to make a change pass.

## 4. Tests

There are three layers:

| Layer | What | Where it runs | Count |
|---|---|---|---|
| Offline (stdlib) | Geometry, fields of view, CSV reading, Natural Earth pack integrity, tile cache, DocType interface, release consistency | Any Python ≥ 3.11, no Frappe | 100 (the command below) |
| Bench | Everything above plus DocType controllers, API, permissions, patches, sidebar, dock, workspace, reports | `bench run-tests` on a Frappe v16 site | 518 (CI fails below 500) |
| Live | v15 → v16 upgrade with workers, scheduler, REST, simultaneous requests, browser smoke (en + ar) | GitHub Actions `upgrade` and `upgrade-postgres` jobs | — |

**Offline**, from the repository root:

```bash
python -m unittest \
  camera_archive_management.geo.test_tile_cache \
  camera_archive_management.geo.test_geometry \
  camera_archive_management.geo.test_natural_earth \
  camera_archive_management.geo.test_fov \
  camera_archive_management.geo.test_local_tiles \
  camera_archive_management.utils.test_tables \
  camera_archive_management.camera_archive_management.test_doctype_interface \
  camera_archive_management.camera_archive_management.test_release -v
```

`test_release` guards each release. It checks that the version is semantic, that `change_log/v<major>/v<x_y_z>.md` exists, that `CHANGELOG.md` and the README title name the version, that every relative Markdown link and `#anchor` in the docs resolves, and that the onboarding documentation URL points into this repository.

**Bench** (disposable site with `allow_tests`):

```bash
bench --site dev.localhost run-tests --app camera_archive_management
bench --site dev.localhost run-tests --module camera_archive_management.api.test_tiles     # one module
bench --site dev.localhost run-tests --doctype "Motion Event"                               # one DocType
```

The bench suite creates and deletes records, so never point it at production.

**Core workflow.** `.github/scripts/live_workflow_check.py` follows one camera over the HTTP API while a real worker runs the jobs: dataset import, photo, location lookup, then a motion event that is recorded, submitted and cancelled. CI does not run it. On a disposable site with `bench serve` and `bench worker --queue short,default,long` running, and the keys of a System Manager from `generate_keys`:

```bash
LIVE_BASE_URL=http://127.0.0.1:8000 LIVE_API_KEY=… LIVE_API_SECRET=… python3 .github/scripts/live_workflow_check.py
```

**Browser smoke.** `.github/scripts/browser_smoke.py` (Playwright Chromium) signs in and opens the workspace, the three list map views, the archive map, a Camera form and the reports, in English and Arabic. It fails on uncaught errors from the app's assets, missing or empty maps, a failing report or missing RTL; console noise is reported as notices. It is used by CI and by `collect_diagnostics.sh --smoke URL`.

## 5. Linters

```bash
python3 -m venv /tmp/cam-venv && /tmp/cam-venv/bin/pip install pre-commit
/tmp/cam-venv/bin/pre-commit install          # once per clone
/tmp/cam-venv/bin/pre-commit run --all-files
```

CI additionally runs [Frappe's Semgrep rules](https://github.com/frappe/semgrep-rules) and checks the optional Shapely (`pip-audit`) and the bundled Leaflet (`npm audit`) for known vulnerabilities (workflow **Linters**). That check also runs every Monday.

## 6. Continuous integration

```mermaid
flowchart LR
  P[pull request / push to main] --> T1[tests: v16.62.2, version-16, version-16 + Siraj-Research<br/>each on MariaDB 11.8 and PostgreSQL 18, one on PostgreSQL 15]
  P --> U[upgrade: v15 bench + demo data → backup → restore on v16 → migrate → live checks → browser smoke]
  P --> UP[upgrade-postgres: the same way on PostgreSQL 18]
  T1 --> OK[CI passed on MariaDB and PostgreSQL]
  U --> OK
  UP --> OK
  P --> L[Linters on pull requests: Semgrep + dependency check]
```

- **tests** (matrix): fresh bench, `install-app`, full `run-tests`. Fails if fewer than 500 tests are discovered, so a green run that silently tested nothing is impossible. On `version-16` also backup, restore, uninstall and a second installation, on both databases.
- **upgrade:** builds a Frappe v15 site with the last v15 app commit (`fca9add`) and demo data, writes an encrypted Camera credential and backs up. It restores into v16 with the original key and migrates to current code, verifying legacy credentials are recovered into permission-level-1 plaintext Data fields and the obsolete `__Auth` rows are removed, plus row counts, schema, centroids, patch log, Camera Files, worker, scheduler, REST, guest denial, Dock/Sidebar records and browser smoke. Attachment bundle export/re-import should also be included in the integration matrix before release.
- **upgrade-postgres:** the same upgrade on PostgreSQL. `site_state.py` compares every record before and after, the full suite runs on the migrated site, and the browser smoke test on top.
- Both upgrade jobs run `live_concurrency_check.py`: eight clients record events at the same moment, and an import is disturbed while it runs.
- **CI passed on MariaDB and PostgreSQL** succeeds only when all of these do. Make it a required status check of `main` (repository settings → Branches), and no pull request can be merged while one database fails. Release only commits of `main` that have it.
- Results are surfaced as check-run annotations (`::notice` / `::error`), readable through the GitHub API.

## 7. Making a change

1. Branch from `main`.
2. Write the test first for behaviour changes; for defects, add a regression test that fails without the fix.
3. `pre-commit run --all-files`, the offline tests, and the bench suite on your dev site.
4. Update the docs in the same PR (the link checker keeps them honest), plus `CHANGELOG.md` under *Unreleased*.
5. Open a PR. CI and Linters must be green.

## 8. Releasing

Use semantic versioning: a major for framework moves or destructive data changes, a minor for features, a patch for fixes.

1. Bump `camera_archive_management/__init__.py`.
2. Add `camera_archive_management/change_log/v<major>/v<x_y_z>.md`. It is short Markdown that Frappe shows as *What's new* to users whose last seen version is older.
3. Move *Unreleased* in `CHANGELOG.md` to `## [x.y.z] – YYYY-MM-DD` and update the README title.
4. Run `test_release` and the full checks. Merge to `main`.
5. Tag the merge commit `vX.Y.Z`, push the tag, and create the GitHub release with notes (`gh release create vX.Y.Z --notes-file …`).
6. Write or update the release runbook in `docs/releases/`.

The v2.2.0 credential and catalog migration is documented in [releases/v2.2.0-release-runbook.md](releases/v2.2.0-release-runbook.md); the earlier Frappe v16 transition is recorded in [releases/v2.0.0-release-runbook.md](releases/v2.0.0-release-runbook.md).
