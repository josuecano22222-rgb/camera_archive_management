# Operations runbook

For people who keep a production site healthy. All commands are run from the bench directory (`cd ~/frappe-bench`) as the bench user, with `SITE=<your-site>`.

---

## 1. Health at a glance

| Check | Command | Healthy |
|---|---|---|
| Processes | `sudo supervisorctl status` (or `systemctl list-units 'frappe-bench*'`) | web, `default`/`short`/`long` workers, schedule, redis all `RUNNING` |
| Workers and queues | `bench doctor` | Workers online, no long backlog |
| Pending jobs | `bench --site $SITE show-pending-jobs` | Few or none; no growing `long` queue |
| Scheduler | `bench --site $SITE scheduler status` | enabled (not paused) |
| Patches | `bench --site $SITE ready-for-migration` | ready |
| App versions | `bench version` | `camera_archive_management 2.x.y`, `frappe 16.x` |
| Tile companion | `bench --site $SITE execute camera_archive_management.api.tiles.companion_status` | `installed`, `contract_ok`, `settings_ok` true when Siraj is meant to be present; `layers` lists layer names |
| Data quality | Report **Geo Location Quality** | No growth in cameras without coordinates or with ambiguous lookups |

## 2. Processes, queues and logs

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| N[nginx]
  N --> W[gunicorn<br/>web workers]
  N --> S[socket.io]
  W --> DB[(MariaDB or PostgreSQL)]
  W --> RC[(redis cache)]
  W -->|enqueue| RQ[(redis queue)]
  RQ --> L[long worker<br/>dataset import · bulk resolution]
  RQ --> SH[short worker<br/>stale tile refresh]
  SC[scheduler] -->|daily| RQ
  W --> FS[[sites/&lt;site&gt;/private<br/>files · siraj_tile_cache]]
```

| Work | Queue | Notes |
|---|---|---|
| Geo Dataset import | `long` | One job per dataset (`job_id` = dataset), deduplicated. Up to 25 MiB / 5000 features. |
| Bulk camera location resolution | `long` | 1–250 cameras per job. A camera that cannot be saved does not stop the others; the Error Log names it. |
| Daily reconciliation (`requeue_pending_work`) | `long` | Re-queues up to 100 datasets stuck in *Queued*. |
| Stale tile refresh | `short` | 60 s cool-down per tile; skipped while the provider circuit breaker is open. |

**Logs** (Frappe writes each named logger to `logs/<name>.log` in the bench and in `sites/$SITE/logs/`; in production errors only, under `bench start` warnings as well):

| Log file | Content |
|---|---|
| `camera_archive_management.geo.log` | Import failures, resolver warnings, geocoder throttling |
| `camera_archive_management.tiles.log` | Companion contract problems, provider errors and breaker state (throttled) |
| `camera_archive_management.credentials.log` | Credential merge patch summary (no secret values) |
| `worker.error.log`, `web.error.log`, `scheduler.error.log` | Process-level failures |

Failed background jobs also appear in **RQ Job** and **Error Log** in the desk.

## 3. Backups and restore

### 3.1 What makes a complete backup

| Part | How | Why |
|---|---|---|
| Database | `bench --site $SITE backup` | All records |
| Public and private files | `--with-files` | Camera photos, vehicle images, GeoJSON sources |
| `sites/$SITE/site_config.json` | Copy it. The backup writes a copy beside the database file (`…-site_config_backup.json`), but `bench restore` does not apply it | Its `encryption_key` is needed during upgrade to decrypt legacy Camera Password values and remains necessary for other Frappe-encrypted values. It is not used for the new plain-text Camera Data columns. Protect the key and backups; Camera credential values in a database backup are plain text. The deny-only tile switch and demo flag also live here. |
| Local basemap (optional) | Copy `sites/$SITE/private/cam_tiles` yourself; `--with-files` packs only the `files` folders | Your own map images, see [configuration.md §3.5](configuration.md#35-local-basemap) |
| Shared tile cache (optional) | `sites/$SITE/private/siraj_tile_cache` is not in the backup; copy it yourself to keep it | Can be refetched if online fetch is allowed; owned by Siraj |

```bash
bench --site $SITE backup --with-files --compress
ls -1t sites/$SITE/private/backups | head -4
cp sites/$SITE/site_config.json ~/secure-store/$SITE.site_config.$(date +%F).json   # protect like a password

# Only with a local basemap. Leave the folder alone while this runs.
test -d sites/$SITE/private/cam_tiles &&
  tar -C sites/$SITE/private -czf ~/secure-store/$SITE.cam_tiles.$(date +%F).tgz cam_tiles
```

The archive holds only what lies in the folder: when `cam_tiles` or a file in it is a symbolic link to another disk, back up that disk as well.

Scheduled backups: `bench init` (unless `--no-backups`) or `bench setup backups` installs a cron entry that runs `bench --site all backup` every six hours, logging to `logs/backup.log`; it backs up the database only, not files (see [installation.md §12.4](installation.md#124-backups)). Copying the files **off the host** is your job: rsync, object storage or your backup system. Include the saved `site_config.json`.

### 3.2 Restore drill (do it on staging every release)

```bash
B=sites/$SITE/private/backups/<timestamp>
bench --site staging.local restore "$B-database.sql.gz" \
      --with-public-files  "$B-files.tar" \
      --with-private-files "$B-private-files.tar"
bench --site staging.local set-config -- encryption_key "$(jq -r '.encryption_key // empty' ~/secure-store/$SITE.site_config.<date>.json)"
# Only with a local basemap: its folder is in none of the files above.
tar -C sites/staging.local/private -xzf ~/secure-store/$SITE.cam_tiles.<date>.tgz
bench --site staging.local migrate
# MariaDB
bench --site staging.local mariadb -e "SELECT COUNT(*) AS cameras_with_password FROM tabCamera WHERE IFNULL(password, '') <> '';"
# PostgreSQL
bench --site staging.local postgres -c "SELECT COUNT(*) AS cameras_with_password FROM \"tabCamera\" WHERE COALESCE(password, '') <> '';"
```

`bench restore` needs the `file` command of the operating system (package `file`).

Then compare the two sites:

```bash
diff -r sites/$SITE/private/files sites/staging.local/private/files && echo "files are the same"
diff -r sites/$SITE/private/cam_tiles sites/staging.local/private/cam_tiles && echo "basemap is the same"
```

CI does this drill on MariaDB 11.8 and on PostgreSQL, each restored to the same kind of database. `.github/scripts/recovery_check.py` compares every column of every app table, the bytes of the attached files and the map images, and then works with the restored site: it exports a case and checks its checksums, tries to cancel a held event, reads a map image and edits a view. A backup of MariaDB cannot be restored on PostgreSQL, or the reverse.

Open the archive map on the restored site and choose *Local basemap*. The choice is missing while the folder is, although the settings came back with the database; the rest of the map works without it.

`migrate` needs the original `encryption_key` to recover legacy encrypted Camera Password/secondary-secret values from `__Auth` into the permission-level-1 plain-text Data columns. The patch verifies each decrypted value before deleting its old encrypted row; it stops on missing, undecryptable, orphaned, or conflicting values. Do not remove or replace the site key: Frappe needs it for other encrypted values, and it is required to complete this Camera migration. The final SQL prints only a count, never a secret; compare that count with your staging credential inventory. After migration, protect database backups as plaintext-secret material.

### 3.3 Retention and size

Camera photos usually dominate the size of `private/files`; plan disk for photos and the tile cache. Dataset GeoJSON sources are kept as private files so imports can be re-run. Camera attachments use private Frappe Files in logical folders `Home/Camera Archive Management/<Camera ID>-<hash>`; physical storage remains in Frappe's flat files roots. Database-and-files backups preserve the complete attachment set. Standard DocType exports do not package file bytes; use the Camera bundle API when a portable Camera-plus-attachments archive is required. Bundles omit all restricted credentials.

## 4. Routine maintenance

| Task | When | How |
|---|---|---|
| Apply app updates | Each release | [upgrading.md §4](upgrading.md#4-updating-within-2x) |
| Review stuck imports | Weekly | Geo Dataset list filtered by *Import Status = Failed / Queued* |
| Check location quality | Weekly | Report **Geo Location Quality** |
| Rotate camera credentials | Your policy | Camera → *Access Credentials* → set *Last Rotated At*. All credential fields are plain-text Data restricted to System Managers. Keep secrets out of notes, logs, and ordinary reports; treat database backups as sensitive. Portable Camera bundles intentionally omit credentials. |
| Restore drill | Each release / quarterly | §3.2 |
| Remove demo data from non-test sites | If ever loaded | `bench --site $SITE execute camera_archive_management.setup.demo_data.delete_demo_scenario`, then remove `camera_archive_allow_demo_data` |

## 5. Performance and scaling

- **Faster geometry.** Install `shapely` (`bench pip install "shapely>=2,<3"`, the app's `geo` extra) to speed up point-in-polygon tests on large, detailed boundary sets. Without it, the built-in pure-Python test gives the same answers (holes and edges included), just slower. Candidates are pre-filtered by bounding box either way.
- **Long queue.** Large imports run on the `long` worker. If imports and other apps' long jobs compete, add a worker: in `common_site_config.json` set `"background_workers": 2` (or define a dedicated queue), then `bench setup supervisor && sudo supervisorctl reread && sudo supervisorctl update`.
- **Tiles.** Requests are rate-limited (1200/min/user) and served from the shared cache. Provider fetches use short timeouts (2 s / 3 s) and a circuit breaker, so a slow provider degrades to cached or placeholder tiles instead of tying up web workers.
- **Map payloads** are bounded (500 cameras, 2000 movements, 5000 list-map markers) so a busy archive cannot produce unbounded responses. Narrow the filters to see more detail.
- **Indexes.** The app has indexes for the time, camera and vehicle of motion events, for the account, area and status of cameras, and for area trees and codes. On a very large archive, measure slow queries first (`bench --site $SITE db-console` → `EXPLAIN`) and add an index with a site-level patch or a Customize Form *Index* checkbox.
- **Many cameras that report at once.** Requests that add events, cameras or vehicles wait for each other, so none is refused. A client that *changes* the same record as another one can get HTTP 500 with `QueryDeadlockError` or `SerializationFailure`. Nothing is saved then, and it should send the request again.

## 6. Diagnostics bundle

The app ships a collector that produces a **sanitized** archive you can attach to an issue:

```bash
cd ~/frappe-bench
bash apps/camera_archive_management/.github/scripts/collect_diagnostics.sh --bench . --site $SITE
# → ./camera_archive_diagnostics.tar.gz and .sha256
```

It is read-only by default. Optional flags (use a staging site for anything that writes):

| Flag | Effect |
|---|---|
| `--build` | `bench build --app camera_archive_management` |
| `--migrate` | `bench --site SITE migrate` (changes the database) |
| `--run-tests` | Full app test suite (creates test records; staging only) |
| `--lint` | `pre-commit run --all-files` in the app checkout |
| `--security` | semgrep with Frappe rules and pip-audit, if installed |
| `--smoke URL` | Playwright Chromium smoke test in English and Arabic; needs `SMOKE_PASSWORD` in the environment |
| `--out-dir DIR` | Where to write the archive |

**Never collected:** `site_config.json` / `common_site_config.json` values, passwords, API keys, tokens, cookies, database dumps, uploaded files and document contents. Logs are redacted: credentials, the literal secret values from both config files, e-mail addresses and IP addresses are removed. Still open the archive and review it before sharing.

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| App tile missing on the apps screen | User lacks read on Camera, Motion Event, CAM Vehicle and Geo Dataset | Assign a CAM role ([configuration.md §2](configuration.md#2-roles-and-permissions)) |
| Sidebar items missing for a user | Expected: items are filtered by permission | Check the role; Administrator sees all |
| Sidebar looks different from the shipped layout after update | A *Just for me* or *For everyone* Custom Sidebar layer overrides it | **Manage … Sidebar** → **Reset to Standard**, or keep your customisation |
| Map shows country outlines but no street tiles | Siraj not installed, layer disabled, or online fetch off with an empty cache | `companion_status`; enable the layer in Siraj Geo Settings; see [configuration.md §5](configuration.md#5-siraj-research-tile-companion-optional) |
| Tiles return 403 | Not signed in, or no Camera read | Sign in / assign role |
| Tiles never fetch even though CAM setting is on | `camera_archive_allow_online_tile_fetch: false` in site_config, Siraj's own "allow fetch" off, or breaker open after provider errors | Check all three; see `camera_archive_management.tiles.log` |
| Geo Dataset stuck in *Queued* | Long worker down or scheduler paused | `bench doctor`; start workers; the daily job re-queues it |
| Import *Failed* with a feature index | Invalid GeoJSON at that feature (missing `level`, duplicate code, unknown `parent_code`, non-polygon) | Fix the file and set status to *Queued* again; nothing partial was stored |
| Camera has no Geo Boundary after save | No active dataset covers that point, or coordinates swapped (lat/lon) | Check *Lookup Source* / confidence; correct coordinates; import finer data |
| "Online geocoding" never used | Off by default; also needs the provider and a contact-bearing User Agent. Location search calls online only when local matches are empty; reverse lookup additionally needs an explicit `allow_external=1` POST. | [configuration.md §3.2](configuration.md#32-online-geocoding-opt-in) |
| Camera passwords blank after moving a site | `encryption_key` differs from the original | Restore the original key (§3.2) |
| `bench migrate` refuses to start (redis_cache) | v16 requires `redis_cache` in `common_site_config.json` | `bench setup redis` or `bench set-config -g redis_cache redis://127.0.0.1:13000` |
| "What's new" dialog not shown on first login | Frappe only shows change logs for versions newer than the user's last seen version | Expected; shown on later updates |
| Arabic text shown left-to-right | Language set on the user, not the browser | My Settings → Language |

If the table doesn't cover it, collect the bundle (§6) and open an issue.

## 8. Incident checklist

1. **Contain.** Put the site in maintenance if data is at risk: `bench --site $SITE set-maintenance-mode on`.
2. **Preserve.** Take a fresh backup before changing anything (§3.1).
3. **Diagnose.** Collect the bundle (§6); read the `camera_archive_management.*.log` files and the Error Log.
4. **Decide.** Fix forward with a targeted patch, or roll back ([upgrading.md §8](upgrading.md#8-rolling-back), [V16 rollback guide](migration/v16/V16_ROLLBACK_GUIDE.md)).
5. **Verify.** Run the checks in §1, then `set-maintenance-mode off`.
