# Upgrading and updating

| You are on | Go to |
|---|---|
| App **1.x** on **Frappe v15** | [§2 Upgrade a v15 site to 3.x](#2-upgrade-a-frappe-v15-site-1x-to-3x) |
| The pre-release branch `arena/f866aff8-camera-archive-management` (v16 test installs before 2.0.0) | [§3 Move to `main`](#3-move-from-the-pre-release-branch-to-main) |
| **2.x/3.x** on `main` | [§4 Routine update](#4-updating-within-2x) |
| A clone that `bench get-app` made without `--branch`, or any clone on the wrong branch | [§5 Switch a clone to `main`](#5-switching-an-existing-clone-to-main) |
| Uncommitted or local changes in `apps/camera_archive_management` | [§6 Local modifications](#6-local-modifications) |

**Ground rules for every procedure below**

- Run `bench` from the bench directory (`~/frappe-bench`), and `git` either inside `apps/camera_archive_management` or with `git -C`.
- `bench get-app` names the remote **`upstream`**. The commands look it up with `git remote | head -1` instead of assuming `origin`.
- Updates are fast-forward only (`git merge --ff-only`). Nothing here uses `git reset --hard`, `git clean` or force operations, so local work is never discarded silently.
- Take a backup first: `bench --site <site> backup --with-files`, plus a copy of `sites/<site>/site_config.json`. Preserve the original `encryption_key`: the migration needs it to decrypt legacy Camera Password values before storing them in restricted plain-text Data fields; Frappe also uses the key for other encrypted values. Do not change or remove it.

```bash
cd ~/frappe-bench
APP=apps/camera_archive_management
REMOTE=$(git -C "$APP" remote | head -1)
SITE=<site>
```

---

## 1. Version lines

| App release | Frappe | Python | Node | Branch / tag |
|---|---|---|---|---|
| **3.0.0** | v16 (16.62.2 baseline) | 3.14 | 24+ | `main`, tag `v3.0.0`; Siraj `v2.14.0` required |
| 2.3.0 | v16 (16.62.2, 16.67.1, 16.68.0 tested) | 3.14 | 24+ | tag `v2.3.0` |
| 2.2.0 | v16 (16.62.2, 16.63.1 tested) | 3.14 | 24+ | tag `v2.2.0` |
| 2.1.0 / 2.0.0 | v16 | 3.14 | 24+ | prior v16 releases |
| 1.1.0 | v15 | 3.10–3.12 | 18/20 | tag `v1.1.0` (last v15 release) |
| 1.0.0 | v15 | 3.10–3.12 | 18/20 | tag `v1.0.0` |

2.0.0 is a **major** release because it requires a Frappe v16 bench: the framework, Python and Node all move. The app's data model is unchanged apart from the additive changes listed in [CHANGELOG.md](../CHANGELOG.md#200--2026-12-04).

## 2. Upgrade a Frappe v15 site (1.x) to 3.x

<a id="2-upgrade-a-frappe-v15-site-1x-to-2x"></a>

A framework major upgrade is best done **side by side**: build a new v16 bench, restore a backup into it, and keep the v15 bench untouched as your rollback. This is the path the CI `upgrade` job runs on every change, with demo data, a migrated credential, workers, scheduler, REST and browser checks.

> **Credential and attachment migration:** the current migration decrypts legacy Camera Password/secondary-secret values with the original site `encryption_key`, verifies and stores them as plain-text Data fields at permlevel 1, then removes the old `__Auth` records. The key is never changed and remains necessary for other Frappe encrypted data. Missing, undecryptable, orphaned, or conflicting credentials stop migration before their source is discarded. A repeatable attachment patch assigns Camera Files to private Frappe File records and logical per-Camera folders; it does not create nested disk paths. Preserve the original key, rehearse on a staging clone, and keep a restorable database + files backup. A code-only rollback is unsafe after migration: restore the full pre-upgrade backup. See [Security](security.md).

> On **1.0.0**? 1.1.0 contains destructive, fail-closed patches (archive retirement, credential merge). They also run when you jump straight to 2.0.0. Read [releases/v1.1.0-release-runbook.md](releases/v1.1.0-release-runbook.md) before you start.

Check for duplicate codes as well, with the command in [§4.4](#44-from-220-or-older-check-for-duplicate-codes-first). The migration stops when it finds any.

### 2.1 On the v15 bench

```bash
cd ~/frappe-bench-v15
bench --site $SITE set-maintenance-mode on
bench --site $SITE scheduler pause
bench --site $SITE backup --with-files
cp sites/$SITE/site_config.json ~/site_config.$SITE.json      # keep encryption_key
bench version > ~/versions-before-upgrade.txt
```

### 2.2 Build the v16 bench

Follow [installation.md](installation.md) §3–§7.1 (Python 3.14, Node 24, `bench init --frappe-branch version-16`), then:

```bash
cd ~/frappe-bench
bench get-app --branch v2.14.0 https://github.com/josuecano22222-rgb/Siraj-Research.git
bench get-app --branch v3.0.0 https://github.com/josuecano22222-rgb/camera_archive_management.git
bench setup requirements
```

Every other app on the v15 site also needs a v16-compatible release on the new bench.

### 2.3 Restore and migrate

```bash
cd ~/frappe-bench
bench new-site $SITE --db-root-password '<db-root>' --admin-password '<temporary>'
bench --site $SITE restore ~/frappe-bench-v15/sites/$SITE/private/backups/<timestamp>-database.sql.gz \
  --with-public-files  ~/frappe-bench-v15/sites/$SITE/private/backups/<timestamp>-files.tar \
  --with-private-files ~/frappe-bench-v15/sites/$SITE/private/backups/<timestamp>-private-files.tar \
  --db-root-password '<db-root>'
# restore the original encryption key (keys can start with "-", hence the "--")
bench --site $SITE set-config -- encryption_key "$(jq -r '.encryption_key // empty' ~/site_config.$SITE.json)"
# A restored v15 database lacks v16 core DocTypes (e.g. Sidebar) that Siraj imports.
# Sync only Frappe core before installing Siraj; do not skip Camera's migration guard.
bench --site $SITE execute camera_archive_management.setup.framework.sync_frappe_core
bench --site $SITE install-app siraj_research
bench --site $SITE migrate
bench build --app camera_archive_management
bench --site $SITE clear-cache
```

`migrate` runs Frappe's v16 patches, syncs the app's DocTypes and then the app's patches. On a v15 → v16 upgrade, the patches include `backfill_geo_boundary_centroids`, which gives every Geo Boundary an interior label point, plus the credential recovery and Camera File organization patches. The latter uses Frappe's native File folders and private File lifecycle. A photo whose File or file on disk is missing does not stop the upgrade: the patch leaves it as it is and writes an **Error Log** titled "Camera attachment could not be organized". `rename_camera_attachment_folders` replaces the folder names of v2.2.0, which showed the camera's IP address or email, by the Camera ID; file URLs do not change. The `after_migrate` hooks seed missing reference data and Number Cards, and Frappe imports the new **module sidebar** and **dock** entry.

Copy any other custom `site_config.json` keys you rely on from the saved file. Siraj `v2.14.0` now controls tile and geocoder settings; legacy Camera settings are retained read-only.

### 2.4 Bring it online and verify

```bash
bench --site $SITE scheduler resume
bench --site $SITE set-maintenance-mode off
sudo "$(command -v bench)" setup production "$USER" --yes     # production only
```

Then run [§7 post-update checks](#7-post-update-checks). The full technical record of the v16 migration (compatibility analysis, test evidence, known issues) is in [migration/v16/](migration/v16/V16_DEPLOYMENT_GUIDE.md).

## 3. Move from the pre-release branch to `main`

Before 2.0.0, v16 installs tracked `arena/f866aff8-camera-archive-management`. That branch is merged into `main` and every one of its commits is in 2.0.0, so the move is a fast-forward:

```bash
cd ~/frappe-bench
bench --site $SITE backup --with-files
git -C "$APP" status --short                               # must be empty; otherwise §6 first
git -C "$APP" remote set-branches --add "$REMOTE" main     # harmless if already tracked
git -C "$APP" fetch "$REMOTE" main --tags
git -C "$APP" switch main 2>/dev/null || git -C "$APP" switch -c main --track "$REMOTE/main"
git -C "$APP" merge --ff-only "$REMOTE/main"
git -C "$APP" describe --tags                              # v2.0.0 (or later)
bench setup requirements --python
bench --site $SITE migrate
bench build --app camera_archive_management
bench --site $SITE clear-cache
bench restart
```

The old local branch can stay. Delete it once you are satisfied: `git -C "$APP" branch -d arena/f866aff8-camera-archive-management`.

## 4. Updating within 2.x

**For the 3.0.0 upgrade, use the [current release runbook and commands](releases/v3.0.0-release-runbook.md) or [Desk release notes](../camera_archive_management/change_log/v3/v3_0_0.md).** Siraj `v2.14.0` is required; Camera Area is retired and old access is migrated only when safely mapped. Rehearse on a copy and preserve the original Frappe `encryption_key`. The commands below describe the historical 2.x update path; do not apply them to 3.0 without first installing/pinning Siraj.

**Before moving from 2.1.x or 2.2.0 to 2.3.0, read [the v2.3.0 runbook](releases/v2.3.0-release-runbook.md).** Credential recovery requires the original Frappe encryption key and leaves Camera credential values in restricted plain-text database columns. The runbook should cover the data migration, backup/key handling, staging rehearsal, attachment organization, and full-restore rollback. The routine commands below do not replace that preflight.

### 4.1 Tracking `main` (recommended)

```bash
cd ~/frappe-bench
bench --site $SITE backup --with-files
bench --site $SITE set-maintenance-mode on
bench --site $SITE scheduler pause
git -C "$APP" status --short                               # empty? otherwise §6 first
git -C "$APP" fetch "$REMOTE" main --tags
git -C "$APP" log --oneline HEAD.."$REMOTE/main"           # what is coming
git -C "$APP" merge --ff-only "$REMOTE/main"
bench setup requirements --python
bench --site $SITE migrate
bench build --app camera_archive_management
bench --site $SITE clear-cache
bench restart                                              # production: restarts supervisor/systemd processes
bench --site $SITE scheduler resume
bench --site $SITE set-maintenance-mode off
```

After the update, users see the release's *What's new* dialog the next time they open the desk.

### 4.2 Pinned to a tag

```bash
git -C "$APP" fetch "$REMOTE" --tags
git -C "$APP" tag -l 'v2.*' --sort=-v:refname | head -3
git -C "$APP" switch --detach v2.2.0                       # or another published v2.x tag
# then: bench setup requirements --python, migrate, build, clear-cache, restart (as in 4.1)
```

### 4.3 Several sites on one bench

Code is shared and the database is per site. Update the code once, then migrate every site that has the app:

```bash
for s in $(ls -d sites/*/ | xargs -n1 basename); do
  [ -f "sites/$s/site_config.json" ] || continue
  bench --site "$s" list-apps 2>/dev/null | grep -q camera_archive_management && bench --site "$s" migrate
done
```

### 4.4 From 2.2.0 or older: check for duplicate codes first

The next migration adds unique keys that sites installed with 2.x never got. It **stops** when two records of one dataset have the same code. The forms refuse such records, so they are rare, but look before the maintenance window. On PostgreSQL skip this query: the migration itself lists up to ten double codes, also those that differ only in case or accents, and changes no record before that.

```bash
bench --site $SITE mariadb <<'SQL'
SELECT 'Geo Admin Area' AS doctype, dataset, code, GROUP_CONCAT(name) AS records
  FROM `tabGeo Admin Area` GROUP BY dataset, code HAVING COUNT(*) > 1
UNION ALL
SELECT 'Geo Boundary', dataset, boundary_code, GROUP_CONCAT(name)
  FROM `tabGeo Boundary` GROUP BY dataset, boundary_code HAVING COUNT(*) > 1
UNION ALL
SELECT 'Geo Gazetteer Place', dataset, place_code, GROUP_CONCAT(name)
  FROM `tabGeo Gazetteer Place` GROUP BY dataset, place_code HAVING COUNT(*) > 1;
SQL
```

No output means that you can update. Otherwise open the listed records in the desk, keep one of each group and delete the others; Frappe names the records that still link to them. If a migration has already stopped, do the same and run it again: it continues where it stopped.

The same migration also changes the following. Cameras, events and photos stay as they are, also the URLs of private photos.

| Patch or step | Effect |
|---|---|
| Indexes | On the time, camera and vehicle of Motion Event, on the account, area and status of Camera, and on the parent of both kinds of area. The whole migration took 8 seconds with 300,000 events on a small test machine |
| `rename_camera_attachment_folders` | Photo folders are named by Camera ID instead of IP address or email |
| `rebuild_area_trees` | Camera Areas and Geo Admin Areas get their position in the tree, so that a User Permission on an area includes the areas below it |
| `replace_untouched_workspace` | A workspace layout from 1.x is replaced, unless somebody has edited it |

Then look for these titles in the **Error Log**. They name records that a person has to correct, and do not stop the migration:

- *Camera Area: areas without a valid parent* (or *Geo Admin Area: …*): set or clear the parent of the listed areas.
- *Camera attachment could not be organized*: the photo or its File record is missing. Restore the file from a backup or remove the photo from the camera.

Tell the users what changes for them: see *Upgrade notes* in the [changelog](../CHANGELOG.md).

## 5. Switching an existing clone to `main`

`bench get-app` makes a shallow clone that tracks only the branch it cloned. To move such a clone to `main`:

```bash
cd ~/frappe-bench
git -C "$APP" status --short                               # must be empty; otherwise §6
git -C "$APP" remote set-branches --add "$REMOTE" main
git -C "$APP" fetch "$REMOTE" main --tags
git -C "$APP" switch main 2>/dev/null || git -C "$APP" switch -c main --track "$REMOTE/main"
git -C "$APP" merge --ff-only "$REMOTE/main"
bench setup requirements --python
bench --site $SITE list-apps | grep -q camera_archive_management \
  || bench --site $SITE install-app camera_archive_management
bench --site $SITE migrate
bench build --app camera_archive_management && bench --site $SITE clear-cache && bench restart
```

If `merge --ff-only` refuses, your local `main` has commits that are not upstream. Handle them as in §6.

## 6. Local modifications

Keep a copy of the changes, set them aside, update, then re-apply:

```bash
cd ~/frappe-bench/apps/camera_archive_management
REMOTE=$(git remote | head -1)
git status --short
git diff > ~/camera_archive_local_$(date -u +%Y%m%dT%H%M%SZ).patch        # safety copy
git stash push --include-untracked -m "local changes before update"
git fetch "$REMOTE" main --tags
git merge --ff-only "$REMOTE/main"
#   local *commits* instead of uncommitted changes? use: git rebase "$REMOTE/main"
git stash pop                    # resolve conflicts if any, then: git stash drop
```

Then continue with `bench setup requirements --python`, `migrate`, `build`, `clear-cache`, `restart` from the bench directory.

Better still, don't edit the app in place. Use a **Custom Field**, **Property Setter**, **Client Script**, the desk's sidebar editor (stored as a `Custom Sidebar`) or a small custom app. Site-level customisations survive app updates.

## 7. Post-update checks

```bash
cd ~/frappe-bench
bench version | grep -E "^(frappe|camera_archive_management) "
bench --site $SITE list-apps
bench doctor                                                   # Workers online >= 1
bench --site $SITE execute camera_archive_management.api.tiles.companion_status
bench --site $SITE mariadb -e "SELECT SUM(IFNULL(centroid_lat,'')<>''), COUNT(*) FROM \`tabGeo Boundary\`"   # equal numbers
bench --site $SITE postgres -c "SELECT COUNT(NULLIF(centroid_lat,'')), COUNT(*) FROM \"tabGeo Boundary\""      # the same on PostgreSQL
```

Open `/desk/camera-archive-management`, the Camera, Motion Event and Geo Boundary map views (`/desk/camera/view/map`, `/desk/motion-event/view/map`, `/desk/geo-boundary/view/map`) and `/desk/camera-archive-map`. If anything is wrong, collect the diagnostics bundle ([operations.md §6](operations.md#6-diagnostics-bundle)).

## 8. Rolling back

- **Code only** (no migrate yet): `git -C "$APP" switch --detach <previous tag or commit>`, then `bench build --app camera_archive_management && bench restart`.
- **After migrate from 2.2.0**: the changes in §4.4 only add to the database, and version 2.2.0 works with them. Switching the code back as above and running `bench --site $SITE migrate` is enough; no data is lost. Restore a backup only if the data itself is damaged. Patches run only once, so when you update again later, repeat the two that depend on what was entered in the meantime:

  ```bash
  bench --site $SITE run-patch --force camera_archive_management.patches.v1_0.rename_camera_attachment_folders
  bench --site $SITE run-patch --force camera_archive_management.patches.v1_0.rebuild_area_trees
  ```

- **After any other migrate on v16**: restore the backup taken before the update (`bench --site $SITE restore …` with both file archives) and switch the code back as above.
- **v15 → v16 upgrade**: switch traffic back to the untouched v15 bench. Details: [migration/v16/V16_ROLLBACK_GUIDE.md](migration/v16/V16_ROLLBACK_GUIDE.md).
