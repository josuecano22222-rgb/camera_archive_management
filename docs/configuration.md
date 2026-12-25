# Configuration reference

Where settings live:

| Place | What it controls | Who changes it |
|---|---|---|
| **CAM Geo Settings** (single DocType) | Spatial lookup, online geocoding, map tiles, motion-event defaults, nearby-camera alerts | CAM Geo Administrator, System Manager |
| **Roles** (Role, User) | Who can read or change which records | System Manager |
| `sites/<site>/site_config.json` | Per-site switches that must not be editable from the desk | Server operator (`bench set-config`) |
| **Siraj Geo Settings** (from the optional Siraj-Research app) | Which raster tile layers exist and whether the server may fetch them | Siraj administrator |
| **System Settings → Enable Onboarding** | Whether the setup checklist is shown | System Manager |
| Desk customisation (sidebar editor, Manage Dock, workspace edit) | Navigation for a site or a single user | Workspace Manager / each user |

---

## 1. Defaults that matter

With a fresh installation this app does **not** contact any external service (Frappe itself looks for updates, see [security.md §3](security.md#3-network-egress)):

- online geocoding is off (`enable_online_geocoder = 0`, provider *Disabled*).
- online tile fetching and shared tile-cache writes are off.
- no synthetic records exist (the demo needs `camera_archive_allow_demo_data`).
- the only geographic data is the bundled Natural Earth 1:110m country outline set (public domain). It becomes the active dataset only when the site has none.

## 2. Roles and permissions

The app installs five roles (as fixtures). Assign the narrowest role that fits the job; System Manager keeps full access.

| Role | Typical person | In short |
|---|---|---|
| **CAM Viewer** | Supervisor, auditor | Read-only access to cameras, events, vehicles and geography. Sees the map and reports. |
| **CAM Operator** | Control-room operator | Creates and edits cameras, vehicles and events; can submit events. Cannot delete. |
| **CAM Analyst** | Analyst | Reads records and geography for reports. Builds and exports incident cases. |
| **CAM Archive Manager** | Registry owner | Full control of cameras, areas, types, vehicles and events, including delete. |
| **CAM Geo Administrator** | GIS administrator | Full control of datasets, admin areas, boundaries and gazetteer; edits CAM Geo Settings. Reads cameras, events and vehicles for the map and reports, and can run the bulk location lookup. |

Permission matrix (level 0; R = read, W = write, C = create, D = delete, S = submit). It is generated from the DocType definitions. `Standard` for Country means Frappe's own Country permissions apply; CAM does not override them:

| DocType | Viewer | Operator | Analyst | Archive Manager | Geo Administrator | System Manager |
|---|---|---|---|---|---|---|
| Camera | R | RWC | R | RWCD | R | RWCD |
| Camera Account | R | RWC | R | RWCD | — | RWCD |
| Camera Category | R | RWC | R | RWCD | R | RWCD |
| Camera Area | R | RWC | R | RWCD | R | RWCD |
| Camera Type | R | RWC | R | RWCD | R | RWCD |
| CAM Governorate / CAM City / CAM Street | R | R | R | RWCD | RWCD | RWCD |
| Country (Frappe standard) | Standard | Standard | Standard | Standard | Standard | Standard |
| Motion Event (submittable) | R | RWCS | R | RWCD | R | RWCDS |
| CAM Vehicle | R | RWC | R | RWCD | R | RWCD |
| Vehicle Type | R | RWC | R | RWCD | R | RWCD |
| Camera Incident Case | — | — | RWC | RWCD | — | RWCD |
| CAM Map View | RWCD | RWCD | RWCD | RWCD | RWCD | RWCD |
| CAM Export Log | — | — | — | R | — | R |
| Geo Dataset | R | R | R | R | RWCD | RWCD |
| Geo Admin Area | R | — | R | — | RWCD | RWCD |
| Geo Boundary | R | — | R | — | RWCD | RWCD |
| Geo Gazetteer Place | R | — | R | — | RWCD | RWCD |
| CAM Geo Settings | — | — | — | — | RW | RWCD |

Rules worth knowing:

- **Camera credential values** (username, password, secondary secret) are ordinary Data fields restricted to System Managers at permission level 1. Standard permission-aware REST, Desk, reports and exports honor the restriction; map data and portable Camera bundles omit credential values. The migration decrypts legacy Password values using the existing `encryption_key`, verifies the plaintext columns, then removes the old `__Auth` values. Preserve the key for that migration and for other Frappe-encrypted data; rehearse against a restorable staging backup before production.
- The **map, tiles and Natural Earth endpoints** require a signed-in user with **Camera read**. The apps-screen tile appears for anyone who can read Camera, Motion Event, CAM Vehicle or Geo Dataset.
- A **legal hold** on a case can only be placed or lifted by an Archive Manager or System Manager, with a reason. Nobody can delete the held case, its cameras, events and files, merge them into other records, cancel its events or rewrite its draft events, until the hold is lifted.
- **Exports leave a trace.** Camera bundles, camera lists, case bundles, case reports and map pictures are written to **CAM Export Log**, which nobody can change.
- The **reports** are granted to Viewer, Analyst, Archive Manager, Geo Administrator and System Manager, and only show rows the user may read.
- The **sidebar** hides any item the user cannot open; for example, a CAM Viewer does not see CAM Geo Settings.
- **User Permissions** limit people to a part of the archive. One on a Camera Area or Geo Admin Area includes the areas below it, unless *Hide Descendants* is on. Motion events follow their camera: whoever may not read a camera, may not read its events. A role that reads Motion Event but not Camera is not limited this way. A camera without an area stays visible to everyone, unless **System Settings → Apply Strict User Permissions** is on.
- A site that changed the permissions of a DocType in the **Role Permission Manager** keeps its own version. App updates do not add new grants there; compare with the table above after an upgrade.
- Child tables (Camera Nearby Camera, Motion Event Nearby Camera, Geo Boundary Geometry) inherit the parent's permissions.

Don't widen DocType permissions to "make a link work". Assign the role instead.

### Camera attachments

Camera File rows are private and organized using Frappe's logical folder hierarchy: `Home/Camera Archive Management/<Camera ID>-<hash>`. Physical files remain in Frappe's standard flat public/private storage roots; renaming a Camera changes the logical folder but not the stored bytes. Gallery removal is non-destructive and retains the File row until an authorized user deletes it. Use `camera_archive_management.api.camera_bundle` export/import to package or re-import a Camera together with its files; bundle exports omit every permission-level-1 field.

## 3. CAM Geo Settings

Open it from the sidebar (**CAM Geo Settings**, at the bottom) or `/desk/cam-geo-settings`.

### 3.1 Local lookup

| Field | Default | Meaning |
|---|---|---|
| Active Dataset | Natural Earth countries, when nothing else is active | Geo Dataset used for coordinate → area/boundary resolution. |
| Default Search Radius (m) | 5000 | How far the gazetteer lookup searches around a point. |
| Ambiguity Threshold (m) | 250 | Stored but **not applied in 2.0.0** (known issue). A lookup is flagged *ambiguous* when two or more boundaries at the finest matching level contain the point; the gazetteer always picks the nearest place within the search radius. |
| Last Dataset Import | — | Set by the importer. |

### 3.2 Online geocoding (opt-in)

| Field | Default | Meaning |
|---|---|---|
| Enable Online Geocoder | off | Master switch for online location search and reverse geocoding by an external provider. |
| Online Provider | Disabled | `Nominatim (OpenStreetMap)`. Respect its usage policy. |
| Online User Agent | — | **Required** for Nominatim: a contact identifier (e.g. `cam-archive/2.0 (ops@example.com)`). |
| Online Rate Limit Per Min | 30 | Server-wide request cap, with an additional one-request-per-second guard across workers. |
| Online Cache Days | 30 | Cache TTL for both search and reverse results; clamped to 1–365 days. |
| Allow Online Setup | off | Lets setup tasks use the provider. |

Online provider access is off by default. The Camera form searches local active-dataset places and areas first; it calls Nominatim only when there are no local results and the provider is explicitly enabled. Reverse geocoding requires the caller to request it (`allow_external=1`, POST only). Online search sends the typed query; reverse geocoding sends coordinates. Approve both disclosures in a privacy review first.

### 3.3 Map tiles

| Field | Default | Meaning |
|---|---|---|
| Enable Online Tile Fetch | off | Allow the server to fetch missing raster tiles from the provider. |
| Allow Shared Tile Cache Writes | off | Persist fetched tiles to `private/siraj_tile_cache`. Also requires online fetch. |
| Tile Connect / Read Timeout (s) | 2 / 3 | Provider timeouts; after a failure a circuit breaker stops requests to that provider for 20 seconds. |

### 3.4 Motion events

| Field | Default | Meaning |
|---|---|---|
| Default Motion Importance | Medium | Used when the event's camera has no importance. |
| Enable Nearby Camera Alerts | on | On save/submit, show active cameras within the radius and cameras linked as *Nearby Cameras*. |
| Nearby Camera Radius (m) | 500 | Radius for the alert and for the nearby-camera snapshot stored on the event. |

| Late Entry Warning (hours) | 72 | Warns when someone logs an event that happened longer ago. 0 turns it off. The event is saved either way. |

### 3.5 Local basemap

The map works without any image: *Blank grid* draws coordinates in the browser. To show your own map images without internet, put them in `sites/<site>/private/cam_tiles/` and choose them here.

| Field | Default | Meaning |
|---|---|---|
| Local Tile Source | Disabled | `Tile folder` reads `{z}/{x}/{y}.png` files (also jpg and webp). `MBTiles file` reads one `.mbtiles` file with raster images. |
| Name in private/cam_tiles | — | Name of that folder or file, for example `osm` or `world.mbtiles`. A full path is accepted and trimmed to the name. A name may use letters, digits, dots, dashes and underscores only, so a folder called `my tiles` is refused and the message says why; rename it in `private/cam_tiles` (for example `my_tiles`). When the name is not there, the message lists what is. |
| Attribution | — | Shown on the map. Keep what the license of the images asks for. |
| Minimum / Maximum Zoom | 0 / 18 | Zoom levels that exist in the source. Above the maximum the images are enlarged. |

### 3.6 Data quality

| Field | Default | Meaning |
|---|---|---|
| Verification Valid For (days) | 365 | A field of view that was verified longer ago counts as unverified. 0 means that it never expires. |

## 4. `site_config.json` keys

| Key | Type | Default | Effect |
|---|---|---|---|
| `camera_archive_allow_demo_data` | bool | absent (false) | Allows `setup.demo_data.create_demo_scenario` to run on this site. Leave it absent in production. |
| `camera_archive_allow_online_tile_fetch` | bool | absent | **Deny-only** emergency switch. `false` blocks online tile fetching regardless of CAM Geo Settings. `true` cannot enable it; only the CAM setting can. |
| `encryption_key` | string | created by Frappe | Preserve across restores and upgrades. The credential migration needs the original key to decrypt legacy Camera Password values; Frappe also relies on it for other encrypted settings and fields. It is not used to encrypt the new plain-text Camera Data columns. |

```bash
bench --site <site> set-config camera_archive_allow_online_tile_fetch false --parse
bench --site <site> set-config -- encryption_key '<key>'     # "--" because keys may start with "-"
```

## 5. Siraj-Research tile companion (optional)

Siraj-Research owns the shared raster tile cache (`private/siraj_tile_cache`) and the provider catalogue. Camera Archive Management reads four attributes of `siraj_research…tile_cache`: `LAYERS`, `_ENABLE_FLAG`, `_settings` and `_resolve_url`.

```mermaid
flowchart TD
  A[Browser: /api/method/…tiles.tile] --> B{Signed in with Camera read?}
  B -- no --> X[403]
  B -- yes --> C{Siraj installed and contract OK?}
  C -- no --> D[Serve from shared cache only]
  C -- yes --> E{Layer enabled in Siraj Geo Settings?}
  E -- no --> Y[403 layer_disabled]
  E -- yes --> F{Tile in cache?}
  F -- yes --> G[Serve cached tile]
  F -- no --> H{CAM online fetch on, Siraj allow fetch on,<br/>site_config not denying?}
  H -- no --> Z[404 tile_missing<br/>map shows its placeholder tile]
  H -- yes --> I[Fetch from provider; write cache only if<br/>Allow Shared Tile Cache Writes]
```

- **Absent or broken companion.** If Siraj is not installed, fails to import, or lacks part of the contract, the app treats it as absent. It logs this (throttled) and serves cached tiles only; nothing errors in the desk.
- **Check it** with `bench --site <site> execute camera_archive_management.api.tiles.companion_status`. It reports installation and contract state and the layer names, never settings values.
- **Tested with** Siraj-Research `v2.9.6` (CI matrix leg `version-16 + siraj_research`).

Tile caching and offline storage are covered in depth in [camera_archive_management/docs/map-tile-cache.md](../camera_archive_management/docs/map-tile-cache.md) and [offline-storage.md](../camera_archive_management/docs/offline-storage.md).

## 6. Limits built into the API

| Limit | Value | Where |
|---|---|---|
| List-view map markers (Camera, Motion Event, Geo Boundary) | 5000 per request; the response says `truncated` and the UI shows an alert | `api.map.get_custom_map_coords` |
| Archive map cameras / movements | 500 / 2000 per request. The newest movements are kept; the response says `truncated` for each and the map shows a note | `api.map.map_payload` |
| Bundled country outlines | 200 | `api.map.get_core_country_boundaries` |
| Bulk camera resolution | 1–250 cameras per job, no duplicates | `api.spatial.queue_camera_resolution` |
| Custom choropleth values | 300 ISO codes | `api.natural_earth.get_country_choropleth` |
| Fields of view on the map | 500 per request; the map says when some are left out | `api.fov.map_views` |
| CSV import | 2000 rows and 5 MB per file | `api.camera_table`, `api.events` |
| Case | 500 exhibits; 200 MB of files in a bundle | `api.cases.export_case` |
| Saved map views | 50 per user | `api.map_views.save_view` |
| Tile requests | 1200 / minute / user | `api.tiles.tile` (rate limited) |
| Tile config requests | 60 / minute / user | `api.tiles.config` |

## 7. Desk navigation

- **Module sidebar.** Shipped by the app (layout in [user-guide.md §2](user-guide.md#2-navigating-the-desk)). The desk's **Manage Camera Archive Management Sidebar** dialog edits it in a layer, either *Just for me* or *For everyone*. Each layer is stored as a *Custom Sidebar* record that survives app updates. **Reset to Standard** drops all layers and returns to the shipped layout.
- **Dock (desk rail).** The app adds one entry, *Camera Archive*. Users and administrators rearrange or hide it in **Manage Dock**.
- **Onboarding panel.** The setup checklist is a card pinned to the bottom-right corner of the workspace, shipped as `public/js/camera_onboarding_panel.js` + `public/css/camera_onboarding_panel.css`. It reads the `Camera Archive Management Setup` Module Onboarding, honours **Enable Onboarding** and the onboarding's role list, and can carry another Module Onboarding: `frappe.cam_onboarding.start({onboarding: "…", routes: ["…"]})`. See [onboarding/README.md § The floating panel](../camera_archive_management/docs/onboarding/README.md#the-floating-panel).
- **Workspace.** `Camera Archive Management` is a public, role-scoped workspace: 19 shortcuts (live count badges on core DocType lists), 6 number cards, 5 charts and 2 quick lists (recent motion events and cameras needing attention). Customise it in the desk like any Frappe workspace; standard updates ship as JSON and are applied on `migrate`.
- **Logo.** The apps screen uses `/assets/camera_archive_management/images/camera_archive_logo.svg`. The app intentionally does **not** set `app_logo_url`, which would replace the site-wide navbar logo.

## 8. Language and right-to-left

All user-facing strings ship in English and Arabic (`camera_archive_management/translations/ar.csv`). A user's language is set in **My Settings → Language**. With Arabic, the desk switches to right-to-left, including the map panels. Country and capital names on the map come from Natural Earth's `NAME_AR`.

## 9. Background work and schedule

| Job | Queue | Trigger |
|---|---|---|
| Geo Dataset import | `long` | Saving a dataset with status *Queued*, or `api.spatial.queue_geo_dataset_import` |
| Bulk camera location resolution | `long` | `api.spatial.queue_camera_resolution` |
| Re-enqueue stuck dataset imports (≤ 100 per run) | `long` | Daily scheduler (`tasks.reconcile.requeue_pending_work`) |
| Refresh of a stale cached tile | `short` | Serving a stale cached tile (60 s cool-down per tile; skipped while the provider circuit breaker is open) |

Jobs carry deterministic job IDs and `deduplicate=True`, so repeated clicks don't pile up work. The site's scheduler must be enabled (`bench --site <site> enable-scheduler`) for the daily job.
