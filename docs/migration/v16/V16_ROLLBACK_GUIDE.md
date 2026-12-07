# Frappe v16 Rollback Guide

- **Application:** `camera_archive_management` (`1.1.0`)
- **Pre-Upgrade Baseline:** Frappe Framework v15 (`version-15`), base commit `fca9add00fec4d9708e22ab889f6b288366813e1`
- **Upgraded Target:** Frappe Framework **`v16.62.2`** (`version-16`), branch `arena/f866aff8-camera-archive-management`

> **Important:** Frappe v15 -> v16 database migrations are **not downward-reversible** via `bench migrate`. Rolling back a live site after `bench migrate` requires restoring the **pre-upgrade v15 backup** onto the **v15 Bench** (Python 3.10/3.11 + Node 18 + compatible MariaDB).

---

## 1. Rollback Decision Triggers

Initiate rollback immediately during the maintenance window if any of the following occur:
- `bench --site <site> migrate` fails mid-way with unrecoverable schema or patch errors.
- Encrypted `Camera` permlevel-1 credentials (`__Auth`) fail to decrypt (check `encryption_key` first before rolling back).
- Permission boundary regressions (`Guest` or non-`System Manager` can see permlevel-1 `Camera` credentials, or `CAM Viewer` loses read access).
- Critical endpoints (`map_payload`, `get_custom_map_coords`, `get_country_choropleth`, `tiles.tile`) return HTTP 500 errors.
- Data integrity mismatch (record counts for `Camera`, `Motion Event`, `CAM Vehicle`, `Geo Boundary`, `File`, or `__Auth` diverge unexpectedly from pre-upgrade snapshot).

---

## 2. Code-Only Rollback (Before `bench migrate` or on Git Repository)

If `bench migrate` has **not** been executed on a production database:

```bash
# Revert the v16 migration branch in git (non-destructive)
git checkout main   # commit fca9add00fec4d9708e22ab889f6b288366813e1
# Or revert specific migration commits on a release branch:
git revert <commit-sha>
```

---

## 3. Full Environment & Database Rollback (Side-by-Side Bench — Fastest)

If you deployed using the recommended **side-by-side** v16 Bench (preserving the untouched v15 Bench):

```bash
# 1. Stop v16 services immediately
sudo supervisorctl stop all   # or stop v16 containers

# 2. Switch reverse proxy / symlink back to the original v15 Bench
#    (e.g., restore previous Nginx config pointing to v15 ports/socket)
sudo nginx -t && sudo systemctl reload nginx

# 3. Verify v15 database was untouched (if shared MariaDB instance was used, restore backup below)
cd /path/to/frappe-bench-v15

# 4. Only if the v15 DB was modified by v16 migrate:
bench --site <site> set-maintenance-mode on
bench --site <site> restore /secure-offhost/<timestamp>-database.sql.gz \
  --with-public-files /secure-offhost/<timestamp>-files.tar \
  --with-private-files /secure-offhost/<timestamp>-private-files.tar
# Confirm original site_config.json (including encryption_key) is intact!

# 5. Rebuild v15 assets, clear caches, restart v15 services
bench --site <site> clear-cache
bench --site <site> clear-website-cache
sudo supervisorctl start all
bench --site <site> enable-scheduler
bench --site <site> set-maintenance-mode off
```

> **MariaDB Version Note:** If the MariaDB server itself was upgraded from 10.6 -> 11.8 in place, logical SQL dumps (`<timestamp>-database.sql.gz`) restore cleanly onto a fresh MariaDB 10.6 instance; raw physical data directories (`datadir`) **cannot** be downgraded directly from 11.8 to 10.6. Keep a verified `.sql.gz` dump (and confirm its SHA-256 checksum against `/secure-offhost/cam-v15-backup.sha256`).

---

## 4. Partial In-App Fix vs. Full Rollback

If only a **frontend `MapView` display issue** occurs after upgrading to v16.62.2 (while core data, APIs, forms, and `/desk/camera-archive-map` work normally):
- Users can continue working via `/desk/camera-archive-map` (custom interactive Leaflet page, unaffected by native `MapView`) and standard List/Image/Report views while a targeted JS hotfix is deployed via `bench build --app camera_archive_management`.

---

## 5. Post-Rollback Validation

1. Verify `bench version` reports the exact pre-upgrade commits from `bench-versions-before-v16.json`.
2. Confirm `/app/camera-archive-management` opens cleanly and displays expected Number Card totals.
3. Verify record counts for `Camera`, `Motion Event`, `CAM Vehicle`, `File`, and `__Auth` match pre-upgrade records.
4. Confirm a `System Manager` can open and read an existing `Camera` credential (proves `encryption_key` & `__Auth` intact).
5. Confirm `CAM Viewer` cannot read permlevel-1 `Camera` credentials.
6. Confirm `bench --site <site> doctor` reports active scheduler & healthy workers.
7. Preserve v16 migration logs (`logs/*.log` and terminal transcript) for root-cause analysis before re-attempting upgrade.
