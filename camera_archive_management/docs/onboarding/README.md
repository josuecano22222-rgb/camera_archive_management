# Camera Archive Management — guided onboarding

**العربية:** [دليل التهيئة باللغة العربية](../ar/onboarding/README.md)

This guide follows the native Frappe **Module Onboarding → Onboarding Step** framework, as implemented in the public Siraj-Research app. The in-app checklist is called **Camera Archive Management Setup** and is embedded in the Camera Archive Management workspace. It walks from geographic and classification reference data to a camera, a vehicle, and a verified movement observation. The JSON records live under `camera_archive_management/camera_archive_management/module_onboarding/` and `onboarding_step/`; the workspace embeds the named onboarding block and tests verify every step target.

## Show the checklist

Frappe v16 hides onboarding when the global **Enable Onboarding** setting is off. A System Manager should open **System Settings**, enable **Enable Onboarding**, and save. This app deliberately does not toggle that global setting during installation: doing so could also expose onboarding flows belonging to other apps. Reload Desk and open `/desk/camera-archive-management`.

The checklist is shown to System Manager, CAM Operator, CAM Archive Manager, and CAM Geo Administrator. Read-only CAM Viewer and CAM Analyst roles still use the workspace, live cards, charts, and reports; the create-heavy setup checklist is not shown to them. Some steps are marked optional because permissions are intentionally split across geo and operations roles. The onboarding checklist does not grant permissions. Ask a System Manager to assign the minimum needed CAM roles before starting:

| Role | Typical work |
|---|---|
| CAM Viewer | Read workspace, map, reports, and records |
| CAM Operator | Maintain camera/vehicle/event operational records |
| CAM Analyst | Review authorized reports and movement data |
| CAM Archive Manager | Maintain the camera registry and movement records |
| CAM Geo Administrator | Maintain geographic datasets, areas, and boundaries |
| System Manager | Site-wide configuration and restricted credential profile metadata |

Camera username/password/secondary-secret values are plain-text Data fields available to users with Camera read access; users with Camera export permission can export them. The optional credential step should only be used when branch users are authorized to receive these values. Keep account access and export permissions narrow, and protect exported files and backups. Map payloads remain redacted.

## Recommended sequence

1. **Workspace and access** — identify the responsible operator, analyst, archive manager, and geo administrator.
2. **Geographic settings and source** — decide whether local/offline data is required; review the active dataset, tile policy, online geocoder, and source licensing. The Motion Events tab holds the default event importance and nearby-camera alert radius.
3. **Geographic reference data** — register a dataset, build administrative areas, then import/verify boundary geometry. The install includes generalized Natural Earth country outlines only; these are not legal boundaries or detailed local coverage.
4. **Operational taxonomies and localities** — create the Country → CAM Governorate → CAM City → CAM Street chain for deployed locations, then Camera Areas, Camera Types, and Vehicle Types. The locality links are distinct from Geo Admin Area jurisdiction records. The app seeds missing core camera/vehicle classifications additively and preserves local changes.
5. **Inventory** — register the camera with precise coordinates and provenance; select its Country/Governorate/City/Street from the linked catalogs. Credential values are plain text visible to Camera readers and exportable by users with Camera export permission, so authorize recipients and protect files. Add vehicle identities only when supported and authorized.
6. **Observation** — record a movement event with accurate time/direction; link it to a vehicle only when supported by the observation.
7. **Quality loop** — inspect the map, Camera Coverage, Vehicle Movement Timeline, and Geo Location Quality reports. Fix issues in the source records and re-run the relevant report.

Detailed notes: [01 — Geographic reference data](01-reference-data.md), [02 — Camera registry](02-camera-registry.md), [03 — Movements](03-movements.md), and [04 — Operations and privacy](04-operations.md).

## How to read the live dashboard

The workspace includes five live Number Cards: total/active cameras, camera areas, recorded movements, and registered vehicles. The charts cover camera status, daily movements, Entry/Exit direction, vehicle type, and cameras by area.

These are triage indicators, not evidence by themselves. A zero can mean no records, insufficient permission, or an incomplete import; charts aggregate records visible to the current user. Always drill into the source list/report, verify date/time zones and source coverage, and account for role permissions before making operational conclusions.

## Safe update and verification commands

Updates track the `main` branch (release tags `v2.x.y`). The full procedure, including dirty working trees, the pre-release branch and rollback, is in [docs/upgrading.md](../../../docs/upgrading.md). In short, from the bench directory with a clean app tree and a fresh backup:

```bash
cd ~/frappe-bench
SITE=<your-site>
APP=apps/camera_archive_management
REMOTE=$(git -C "$APP" remote | head -1)      # bench get-app names it "upstream"
bench --site "$SITE" backup --with-files
git -C "$APP" status --short                  # must be empty; otherwise see upgrading.md §6
git -C "$APP" fetch "$REMOTE" main --tags
git -C "$APP" switch main 2>/dev/null || git -C "$APP" switch -c main --track "$REMOTE/main"
git -C "$APP" merge --ff-only "$REMOTE/main"
bench --site "$SITE" migrate
bench build --app camera_archive_management
bench --site "$SITE" clear-cache
```

For a fresh site, install instead (never repeat `install-app` on an installed site):

```bash
bench get-app --branch main https://github.com/josuecano22222-rgb/camera_archive_management
bench --site "$SITE" install-app camera_archive_management
```

To check the packaged JSON and static workspace references without a live site, run from the repository root:

```bash
python -m unittest camera_archive_management.camera_archive_management.test_workspace -v
python -m compileall -q camera_archive_management
```

A static test is not a substitute for clicking the onboarding flow in a running Frappe site with the actual Desk roles, site data, and browser. Confirm `Enable Onboarding`, role visibility, create/save actions, chart results, and report routes in the target site after migration.
