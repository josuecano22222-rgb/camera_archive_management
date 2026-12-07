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
key=$(jq -r '.encryption_key // empty' /path/to/original/site_config.json)
[ -n "$key" ] && bench --site <site> set-config -- encryption_key "$key"   # `--`: keys may start with "-"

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
>
> Copy the key only if it exists. Frappe v15 creates `encryption_key` lazily, on the first encryption, so a site that never stored an encrypted value has none. Do not copy an empty value: for example `jq -r .encryption_key` prints `null`, and `bench set-config encryption_key null` leaves the site unable to encrypt anything ("Encryption key is in invalid format!"; found by the CI upgrade job). Use `jq -r '.encryption_key // empty'` and skip the step when the result is empty. Put `--` before the key name (`bench --site <site> set-config -- encryption_key "$key"`): a Fernet key is URL-safe base64 and can start with `-`, which the CLI otherwise rejects as an unknown option (`No such option: -8`, also found by CI). CI checks that a Camera password encrypted on v15 decrypts on v16 after migrate.

---

## 5. Reverse Proxy / Nginx Notes

- Ensure Nginx forwards `/desk` routes (replacing `/app`) and passes `X-Content-Type-Options: nosniff`.
- Tile endpoint `/api/method/camera_archive_management.api.tiles.tile` returns `Cache-Control: private, max-age=3600` (must **not** be cached in a shared CDN/proxy cache because it requires authenticated `Camera` read permission).
- If regenerating Nginx config: `bench setup nginx && sudo nginx -t && sudo systemctl reload nginx`.

---

## 6. v16 `Sidebar` (shipped)

Frappe v16 replaced `Workspace Sidebar` with `Sidebar` (`frappe/desk/doctype/sidebar/`). Without a shipped one it computes a sidebar: the workspace, then the first 15 non-table DocTypes in creation order with a "N more not shown" row, then reports — no groups. The app therefore ships its own, standard sidebar at `camera_archive_management/camera_archive_management/sidebar/camera_archive_management/camera_archive_management.json` (module-rooted, the ERPNext/HRMS `version-16` layout). `bench migrate` / `install-app` import it.

| Position | Items |
|---|---|
| Top | Home (workspace), Camera Archive Map, Camera, Motion Event, CAM Vehicle |
| **Map & Geographic Data** (open) | Geo Boundary, Geo Admin Area, Geo Gazetteer Place, Geo Dataset |
| **Reports** (starts closed) | Camera Coverage, Vehicle Movement Timeline, Geo Location Quality |
| **Setup** (starts closed) | Camera Area, Camera Type, Vehicle Type |
| Bottom | CAM Geo Settings |

- Child tables (Camera Nearby Camera, Motion Event Nearby Camera, Geo Boundary Geometry) are left out: they have no list view of their own.
- Each user only sees the items their roles allow (Frappe's own per-item check); e.g. a CAM Viewer does not get Camera Type or CAM Geo Settings. Labels are translated (Arabic in `translations/ar.csv`).
- The rows use the `type` / `link_type` columns, which 16.62.2 imports and 16.63+ converts to `item_type` on import, so one file serves both.
- To change it **for one site**, use the desk's sidebar editor (it stores a `Custom Sidebar`, which survives app updates). Editing the standard sidebar itself needs developer mode and is overwritten by the app's file on the next migrate.
- Tests: `test_sidebar.py` (offline, 10), `test_sidebar_sync.py` (bench, 5), and the browser smoke (boot payload = shipped file; drawn in en and ar).

**Desk rail (`Dock`) and logo:** The app ships a standard v16 `Dock` at `camera_archive_management/dock/camera_archive_management/camera_archive_management.json` with a single `Sidebar` entry for the `Camera Archive Management` module (icon `geo-pin-soft`). Frappe imports it on `install-app` and `bench migrate` (`frappe/model/sync.py` `APP_ROOTED_DOCTYPES`); the format matches the ERPNext/HRMS `version-16` docks, and `test_dock.py` checks it through the framework's own resolver (`get_app_entry_set`). Sites can still rearrange or hide it per site or per user in **Manage Dock**. The app also appears on the apps screen via `add_to_apps_screen` (logo `/assets/camera_archive_management/images/camera_archive_logo.svg`). `app_logo_url` is intentionally **not** declared: on a single-app bench it would replace the site-wide desk/navbar logo.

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

---

## 8. Installing or Updating on a Bench

> **Superseded for day-to-day use** by [docs/installation.md](../../installation.md) (from-scratch install) and [docs/upgrading.md](../../upgrading.md) (updates, branch switches, rollback). This section is kept as part of the migration record and updated to the released state.

These steps never discard local work: no `git reset --hard`, no `git clean`. Since release **2.0.0** (PR #3 merged), the v16 code is on **`main`** (tag `v2.0.0`). The last v15 release is tag `v1.1.0`. A bench that cloned the pre-release branch `arena/f866aff8-camera-archive-management` should move to `main` ([upgrading.md §3](../../upgrading.md#3-move-from-the-pre-release-branch-to-main)).

Run every `bench` command from the bench directory (`~/frappe-bench`), not from inside `apps/…`. `bench get-app` names the remote `upstream`, not `origin`, so the commands below look the name up instead of assuming it.

```bash
BRANCH=main                     # or pin a release: use the tag v2.0.0 with `git switch --detach v2.0.0`
APP=~/frappe-bench/apps/camera_archive_management
```

### 8.1 First install on a site

```bash
cd ~/frappe-bench
bench --site <site> backup --with-files
bench get-app --branch "$BRANCH" https://github.com/josuecano22222-rgb/camera_archive_management.git
bench --site <site> install-app camera_archive_management
bench --site <site> migrate          # runs after_migrate: reference data + Number Cards
bench build --app camera_archive_management && bench --site <site> clear-cache && bench restart
```

### 8.2 The app is already in `apps/` but on another branch (for example the pre-release branch)

`bench get-app` makes a shallow clone that only tracks the branch it cloned, so `main` has to be added to the remote first.

```bash
cd "$APP"
REMOTE=$(git remote | head -1)                     # "upstream" after bench get-app
git status --short                                 # must be empty; otherwise use 8.4 first
git remote set-branches --add "$REMOTE" "$BRANCH"
git fetch "$REMOTE" "$BRANCH"
git switch -c "$BRANCH" --track "$REMOTE/$BRANCH"  # if the branch already exists: git switch "$BRANCH"
git log -1 --oneline
cd ~/frappe-bench
bench setup requirements --python
bench --site <site> list-apps | grep -q camera_archive_management \
  || bench --site <site> install-app camera_archive_management
bench --site <site> migrate
bench build --app camera_archive_management && bench --site <site> clear-cache && bench restart
```

### 8.3 Updating an installed app

```bash
cd ~/frappe-bench
bench --site <site> backup --with-files
bench --site <site> set-maintenance-mode on
bench --site <site> scheduler pause
REMOTE=$(git -C "$APP" remote | head -1)
git -C "$APP" status --short                       # empty? otherwise 8.4 first
git -C "$APP" fetch "$REMOTE" "$BRANCH"
git -C "$APP" merge --ff-only "$REMOTE/$BRANCH"
bench setup requirements --python
bench --site <site> migrate                        # incl. backfill_geo_boundary_centroids
bench build --app camera_archive_management
bench --site <site> clear-cache
bench restart                                      # or supervisorctl / systemd
bench --site <site> scheduler resume
bench --site <site> set-maintenance-mode off
```

### 8.4 Local modifications in the app directory, or a developer clone

```bash
cd "$APP"                                          # or your own clone
REMOTE=$(git remote | head -1)
git diff > ~/camera_archive_local_changes_$(date -u +%Y%m%dT%H%M%SZ).patch   # keep a copy
git stash push --include-untracked -m "local changes before update"
git fetch "$REMOTE" "$BRANCH" && git merge --ff-only "$REMOTE/$BRANCH"
# local commits instead of uncommitted changes? use: git rebase "$REMOTE/$BRANCH"
git stash pop                                      # resolve conflicts if any, then `git stash drop`
```

### 8.5 Post-install / post-update checks

```bash
cd ~/frappe-bench
bench version | grep -E "frappe|camera_archive_management"    # expect frappe 16.x and camera_archive_management 2.x
bench --site <site> list-apps                                  # camera_archive_management must be listed
bench doctor --site <site>                                     # "Workers online" >= 1
bench --site <site> execute camera_archive_management.api.tiles.companion_status   # Siraj contract, names only
bench --site <site> mariadb -e "SELECT SUM(IFNULL(centroid_lat,'')<>''), COUNT(*) FROM \`tabGeo Boundary\`"   # equal
```

Then open `/desk/camera-archive-management`, the Camera / Motion Event / Geo Boundary map views and `/desk/camera-archive-map`. If anything fails, roll back with [`V16_ROLLBACK_GUIDE.md`](V16_ROLLBACK_GUIDE.md) and send the diagnostics bundle from §9.

---

## 9. Diagnostics Bundle (`camera_archive_diagnostics.tar.gz`)

`.github/scripts/collect_diagnostics.sh` writes `camera_archive_diagnostics.tar.gz` and `camera_archive_diagnostics.tar.gz.sha256` to the current directory. It is read-only unless you pass `--build`, `--migrate` or `--run-tests` (use `--run-tests` on staging only, because it creates test records).

```bash
cd ~/frappe-bench
# Read-only: environment, app checkouts, DB aggregates, runtime, assets, sanitized logs
bash apps/camera_archive_management/.github/scripts/collect_diagnostics.sh --bench . --site <site>

# Staging, full: also build, run the test suite, pre-commit, semgrep/pip-audit and the browser smoke
export SMOKE_PASSWORD='<Administrator password of the staging site>'
bash apps/camera_archive_management/.github/scripts/collect_diagnostics.sh --bench . --site <staging_site> \
  --build --run-tests --lint --security --smoke http://127.0.0.1:8000

# Verify integrity before sending
sha256sum -c camera_archive_diagnostics.tar.gz.sha256
tar -tzf camera_archive_diagnostics.tar.gz | head
```

Contents: `SUMMARY.md` (every step with its exit code), `README.md`, `01-environment.txt` (OS, bench, Frappe/ERPNext/app versions, Python, Node, MariaDB, Redis, site-config **key names only**), `02-app.txt` (branch, commit, ahead/behind and dirty-file count of every app), `04-database.txt` (patch log, row counts, centroid coverage, duplicate DocPerms, workspace/cards/charts/dock, Error Log titles, failed scheduled jobs), `05-runtime.txt` (scheduler status, `bench doctor`, pending jobs, processes, ports, ping, Siraj companion status), `06-assets.txt`, optional `03-*`/`07-*` logs, `08-log-tails.txt`, and `MANIFEST.sha256`.

Never included: the values in `site_config.json` / `common_site_config.json`, passwords, API keys, tokens, cookies, database dumps, uploaded files or document contents. Output is redacted for credential patterns, the literal secret values of both config files, credentialed URLs, private keys, e-mail addresses and IP addresses, and the bundle is scanned for any surviving secret value before it is packed. Review the files before you share them.

