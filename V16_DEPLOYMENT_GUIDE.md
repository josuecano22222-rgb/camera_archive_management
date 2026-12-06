# Frappe v16 Deployment & Upgrade Guide (`v16.62.2`)

- **Application:** `camera_archive_management` (`1.1.0`, v16 branch)
- **Target Framework:** Frappe Framework **`v16.62.2`** (`version-16`, commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`)
- **Date:** 2026-12-04

---

## 1. Supported Infrastructure Prerequisites

| Requirement | Minimum / Tested Target | Notes |
|---|---|---|
| Frappe Framework | **`v16.62.2`** (`>=16,<17`) | Pin tag `v16.62.2` for reproducible rollout |
| Python | **3.14.x** (`>=3.14,<3.15`) | Mandatory in `frappe@v16.62.2` `pyproject.toml` |
| Node.js | **24.x LTS** (`>=24`) | Mandatory in `frappe@v16.62.2` `package.json`; Yarn v1 |
| Database | **MariaDB 11.8** (`utf8mb4` / `utf8mb4_unicode_ci`) | Recommended; legacy patches contain MariaDB backtick quoting |
| Redis | Redis 7.x | Cache + Queue instances (`redis~=7.1.0` client) |
| `frappe-bench` CLI | Latest v5.x supporting Python 3.14 / v16 | Install in host/user env |
| Optional `shapely` extra | `shapely>=2,<3` (`2.2.0` has `cp314` wheels) | Optional; pure-Python fallback works if omitted |
| Optional `siraj_research` app | v16-compatible release (verify separately) | Soft integration; tile proxy falls back safely when absent |

---

## 2. Pre-Deployment Checklist (Staging First)

1. Confirm zero uncommitted local overrides on the target Bench (`bench status` / `git status` per app).
2. Confirm `siraj_research` (if co-installed) supports Frappe `v16.62.2`.
3. Clone production DB & files into an isolated **staging** environment before touching production.
4. Notify users of maintenance window and **URL change from `/app/...` to `/desk/...`** (Frappe v16 redirects or serves Desk under `/desk`; update external bookmarks, reverse-proxy rules, and SSO redirect URIs if hardcoded to `/app`).
5. Review `site_config.json` flags (note v16 caches `site_config.json` for up to 60s):
   - `camera_archive_allow_demo_data` — must be `false` / omitted in production.
   - `camera_archive_allow_online_tile_fetch` — leave `false` unless explicitly authorized.
   - `camera_archive_dataset_ids`, `camera_archive_tile_pack_ids` — retain existing allowlists if set.
6. Verify disk space: at least 3× current DB + private files size (`private/siraj_tile_cache/` can be large).

---

## 3. Full Backup (Mandatory Before Any Upgrade)

```bash
cd /path/to/frappe-bench

# Enable maintenance mode so no writes occur during backup
bench --site <site> set-maintenance-mode on

# Pause scheduler & drain/inspect active RQ workers
bench --site <site> disable-scheduler

# Create database + public/private files + site_config backup
bench --site <site> backup --with-files

# Record exact backup paths & SHA-256 checksums off-host
ls -lh sites/<site>/private/backups/
sha256sum sites/<site>/private/backups/<timestamp>-* > /secure-offhost/cam-v15-backup.sha256

# Copy backup artifacts to off-host storage and confirm restoreability on staging
# Also record current git commits for every installed app:
bench version --format json > /secure-offhost/bench-versions-before-v16.json
```

---

## 4. Upgrade Steps (In-Place or Side-by-Side Bench — Side-by-Side Recommended)

Because Frappe v16 moves from **Python 3.10–3.11 -> Python 3.14**, **Node 18 -> Node 24**, and **MariaDB 10.6 -> MariaDB 11.8**, a **new Python 3.14 Bench** (or fresh container image) restored from the v15 backup is strongly preferred over mutating an existing virtualenv in place.

```bash
# 1. Initialize new Bench pinned to Frappe v16.62.2 with Python 3.14
bench init frappe-bench-v16 \
  --frappe-branch v16.62.2 \
  --python "$(command -v python3.14)"
cd frappe-bench-v16

# 2. Fetch migrated camera_archive_management (and optional v16 siraj_research)
bench get-app camera_archive_management <repo-url> --branch <v16-branch-or-tag>

# Optional: install shapely extra for accelerated point-in-polygon resolution
./env/bin/pip install 'shapely>=2,<3'

# 3. Restore v15 site backup & site_config.json (plus private/siraj_tile_cache if excluded)
bench new-site <site> --db-root-password <root_pw> --admin-password <admin_pw>
bench --site <site> restore /path/to/<timestamp>-database.sql.gz \
  --with-public-files /path/to/<timestamp>-files.tar \
  --with-private-files /path/to/<timestamp>-private-files.tar
# Re-apply encryption_key and custom camera_archive_* keys from original site_config.json!

# 4. Run database migrations & app patches
#    Executes Frappe v16 patches, syncs 14 DocType schemas (sort_field -> creation,
#    deduplicated CAM Geo Settings DocPerm), then after_migrate hooks:
#      - seed_core_reference_data (additive only)
#      - sync_number_cards (imports 5 standard Number Cards)
bench --site <site> migrate

# 5. Build frontend assets & clear caches
bench build --app frappe
bench build --app camera_archive_management
bench --site <site> clear-cache
bench --site <site> clear-website-cache

# 6. Restart workers, web, socketio, and re-enable scheduler
sudo supervisorctl restart all   # or your systemd/container orchestrator
bench --site <site> enable-scheduler
bench --site <site> set-maintenance-mode off
```

> **CRITICAL:** Verify `encryption_key` from the original `site_config.json` is preserved before booting or running `migrate`, otherwise encrypted `Camera` permlevel-1 `Password` fields (`password`, `secondary_secret` in `__Auth`) will fail to decrypt!

---

## 5. Reverse Proxy / Nginx Notes

- Ensure Nginx forwards `/desk` routes (replacing `/app`) and passes `X-Content-Type-Options: nosniff`.
- Tile endpoint `/api/method/camera_archive_management.api.tiles.tile` returns `Cache-Control: private, max-age=3600` (must **not** be cached in a shared CDN/proxy cache because it requires authenticated `Camera` read permission).
- If regenerating Nginx config: `bench setup nginx && sudo nginx -t && sudo systemctl reload nginx`.

---

## 6. Optional Curated v16 `Sidebar`

Frappe `v16.62.2` retired `Workspace Sidebar` and replaced it with `Sidebar` (`frappe/desk/doctype/sidebar/`), automatically computing a module sidebar from the existing `Camera Archive Management` Workspace, DocTypes, Reports, and Page. No manual fixture is required for upgrade. If you later wish to customize sidebar grouping/icons, export a `Sidebar` JSON to `camera_archive_management/camera_archive_management/sidebar/` from a running v16.62.2 developer site.

**Desk rail (`Dock`) and logo:** The app appears in the v16 apps screen / header app switcher via `add_to_apps_screen` (logo `/assets/camera_archive_management/images/camera_archive_logo.svg`). No `Dock` record is shipped, so the app is not pinned to the left desk rail by default. To pin it for all users, open **Manage Dock** on a v16 developer site, add the app, then use **Export to App** (this writes `camera_archive_management/dock/camera_archive_management/camera_archive_management.json`) and commit that file. `app_logo_url` is intentionally **not** declared: on a single-app bench it would replace the site-wide desk/navbar logo.

**Translations:** Server messages and report column headers are now wrapped in `_()` and have Arabic rows in `translations/ar.csv`. After `bench migrate`, run `bench --site <site> clear-cache` so users with `language = ar` get the new strings.

---

## 7. Post-Deployment Verification & Smoke Tests

```bash
# Confirm versions
bench version

# Verify no pending patches
bench --site <site> list-apps

# Run smoke queries via bench console (non-destructive)
bench --site <site> console <<'PY'
import frappe
print("Cameras:", frappe.db.count("Camera"))
print("Motion Events:", frappe.db.count("Motion Event"))
print("Vehicles:", frappe.db.count("CAM Vehicle"))
print("Number Cards:", frappe.get_all("Number Card", filters={"module": "Camera Archive Management"}, pluck="name"))
print("Encrypted Camera cred test (count in __Auth):", frappe.db.count("__Auth", {"doctype": "Camera"}))
print("App in apps screen:", [a["name"] for a in frappe.get_hooks("add_to_apps_screen")])
PY

# Verify scheduled jobs & RQ workers are healthy
bench --site <site> doctor
```

Complete all browser checks listed in **`V16_TEST_REPORT.md` §6**, and monitor:
- `logs/web.error.log` / `logs/worker.error.log` / `logs/scheduler.log` for 24–48 hours.
- Any `DeprecationWarning` referencing `camera_archive_management`.
- Tile cache response headers (`X-CAM-Tile-Cache: HIT|MISS|STALE`) and absence of `X-CAM-Tile-Write: FAILED`.
- `Vehicle Movement Timeline` report response times after N+1 query batching.
- MariaDB slow query log for any queries previously relying on the automatic `modified` index on the 14 DocTypes (`sort_field` is now `creation`).

### 7.1 Automated evidence bundle

`.github/scripts/collect_v16_results.sh` gathers versions, optional migrate/build/test logs (JUnit XML when `unittest-xml-reporting` is installed), read-only DB integrity checks (patch log, row counts for all 13 app DocTypes, sort-field/DocPerm/Number Card contracts, Geo Boundary centroid coverage, `File` rows missing on disk, recent Error Log titles), pre-commit, server log tails, an optional Playwright browser smoke (en + ar) and, with `--gh`, PR checks plus the CI `browser-smoke` artifact. It writes `SUMMARY.md` and a `.tar.gz`. Output passes through a redaction filter; review the archive before sharing it.

```bash
# Read-only collection
apps/camera_archive_management/.github/scripts/collect_v16_results.sh --bench . --site <staging_site> --gh

# Full staging run (migrates, builds, runs tests, browser smoke)
export SMOKE_PASSWORD='<Administrator password>'
apps/camera_archive_management/.github/scripts/collect_v16_results.sh --bench . --site <staging_site> \
  --migrate --build --run-tests --smoke http://127.0.0.1:8000 --gh
```

The same browser smoke runs in CI (`upgrade` job) against a v15 → v16 migrated demo site.
