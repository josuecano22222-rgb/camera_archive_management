# Phase 5: Frappe integration and production hardening

**العربية:** [توثيق التحصين للإنتاج باللغة العربية](ar/phase-5-hardening.md)

## Current verification boundary

Repository tests verify deterministic Camera facade, controller, API and migration behavior. They cannot establish a live production site's Siraj source, provider terms, Supervisor/Nginx/Redis health or the contents and ownership of `private/siraj_tile_cache`. Do not mark those as verified until the site operator collects evidence.

Run integrated tests and migration rehearsals on a disposable staging site cloned from production, protecting credentials and personal data. Never run destructive or schema-changing tests on production. Verify a backup and restoration before migration.

## Automated test manifest

- `camera_archive_management/api/test_tiles.py`: authenticated facade, XYZ bounds, layers, provider state and Siraj response preservation.
- `camera_archive_management/api/test_map.py`: Camera read permission, filters and coordinate behavior; Siraj Place access is separate.
- `camera_archive_management/api/test_permissions.py`: Camera credential read/write and map-payload redaction.
- `camera_archive_management/geo/test_tile_cache.py`: strict XYZ/layer validation and delegation without an archive cache or upstream.
- `camera_archive_management/test_offline_maps.py`: Siraj wrapper order, native Leaflet coexistence and Camera tile-provider fallback.
- `camera_archive_management/test_camera_form_map.py`: Camera picker, exact zero coordinates and editor lifecycle.
- `camera_archive_management/camera_archive_management/doctype/cam_geo_settings/test_cam_geo_settings.py`: historical flags remain read-only; Motion Event defaults and nearby-camera radius limits survive migration.
- `camera_archive_management/patches/v1_0/test_migration_guards.py`: idempotent migration, collision handling, credential migration and archive DocType retirement.

Review row counts and migration output before and after. Confirm Camera credentials were migrated, legacy `__Auth` rows were removed, retired archive records are gone, Motion Event defaults survived, and Siraj `Geo Settings` metadata and Singles were unchanged. Repeat the migration on staging and confirm that it is idempotent.

## Live site evidence required

1. **Provider policy:** record Siraj's installed version, catalog, attribution, zoom limits and provider terms/rate limits. Siraj alone controls provider fetching and cache policy; Camera's historical flags are read-only and have no effect.
2. **Settings:** capture Siraj's provider-fetch flag and enabled layers, not Camera's historical flags. Use the `local` layer when external fetching is not approved.
3. **Shared cache:** inspect Siraj's `private/siraj_tile_cache` and map-pack ownership without modifying files. Camera does not read or write a legacy `private/cam_tiles` folder.
4. **HTTP behavior:** in an authenticated Camera-reader Desk session, exercise `standard/base` at `z=9,x=305,y=208` and `z=10,x=607,y=418`. A valid Camera method must not return 417 due to a missing deployed endpoint. Siraj may return an actual tile, enlarged tile, drawn local substitute or an HTTP error; Camera preserves its status and adds private cache headers. Invalid XYZ must fail validation without calling Siraj. Verify the local layer separately.
5. **Coexistence and UI:** inspect Camera and Siraj maps and the Camera form/editor. Check attribution, tile URLs on the Desk host, coordinate order/zero values, route filters, camera pins, vehicle icons/tracks, and the provider/local/grid fallback. Verify Siraj's own Draw and tile endpoints remain intact.
6. **Operations:** verify backup/restore, migration and asset build, web/worker/scheduler processes, Supervisor/Nginx/Redis health, logs, filesystem ownership and disabled production `developer_mode`.

## Go/no-go gate

**No-go** if terms or attribution are unresolved, Siraj's catalog or version does not satisfy the integration, valid requests return 417, cache paths are unsafe, permissions are ambiguous, migration changes unrelated rows, tests fail, services are unhealthy or backup restoration fails.

**Go to controlled enablement** only after staging tests and a repeated migration pass, policy and cache review, UI coexistence, and backup/service/log/hardening sign-off. Enable provider fetching only in Siraj Geo Settings under the approved policy and verify a known tile before broader use.
