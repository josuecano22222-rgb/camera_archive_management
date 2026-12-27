# Configuration reference

Where settings live:

| Place | What it controls | Who changes it |
|---|---|---|
| **CAM Geo Settings** (single DocType) | Motion-event defaults and nearby-camera alerts; historical geography/tile settings are read-only | CAM Geo Administrator, System Manager |
| **Roles** (Role, User) | Who can read or change which records | System Manager |
| `sites/<site>/site_config.json` | Per-site switches that must not be editable from the desk | Server operator (`bench set-config`) |
| **Siraj Geo Settings** (required Siraj-Research `v2.14.0`) | Geographic datasets, gazetteer, online geocoding, basemap layers and provider/cache policy | Siraj administrator |
| **System Settings → Enable Onboarding** | Whether the setup checklist is shown | System Manager |
| Desk customisation (sidebar editor, Manage Dock, workspace edit) | Navigation for a site or a single user | Workspace Manager / each user |

---

## 1. Defaults that matter

Camera itself makes **no outbound requests** (Frappe itself looks for updates, see [security.md §3](security.md#3-network-egress)):

- Siraj controls online geocoding and tile fetching; review its Geo Settings before exposing the site to external services. Siraj's default raster setting permits fetching; select `local` or turn off `allow_tile_fetch` if no egress is approved.
- no synthetic records exist (the demo needs `camera_archive_allow_demo_data`).
- Siraj supplies Natural Earth (public domain) and the geographic reference data; Camera does not import or own a geographic dataset.

## 2. Roles and permissions

The app installs five roles (as fixtures). Assign the narrowest role that fits the job; System Manager keeps full access.

| Role | Typical person | In short |
|---|---|---|
| **CAM Viewer** | Supervisor, auditor | Read-only access to cameras, events, vehicles and geography. Sees the map and reports. |
| **CAM Operator** | Control-room operator | Creates and edits cameras, vehicles and events; can submit events. Cannot delete. |
| **CAM Analyst** | Analyst | Reads records and geography for reports. Builds and exports incident cases. |
| **CAM Archive Manager** | Registry owner | Full control of cameras, areas, types, vehicles and events, including delete. |
| **CAM Geo Administrator** | GIS administrator | Manages Camera locality records and CAM Geo Settings; geographic imports and boundary/gazetteer administration belong to Siraj. Reads cameras, events and vehicles for the map and reports, and can run the bulk location lookup. |

Permission matrix (level 0; R = read, W = write, C = create, D = delete, S = submit). It is generated from the DocType definitions. `Standard` for Country means Frappe's own Country permissions apply; CAM does not override them:

| DocType | Viewer | Operator | Analyst | Archive Manager | Geo Administrator | System Manager |
|---|---|---|---|---|---|---|
| Camera | R | RWC | R | RWCD | R | RWCD |
| Camera Account | R | RWC | R | RWCD | — | RWCD |
| Camera Category | R | RWC | R | RWCD | R | RWCD |
| Camera Type | R | RWC | R | RWCD | R | RWCD |
| CAM Governorate / CAM City / CAM Street | R | R | R | RWCD | RWCD | RWCD |
| Country (Frappe standard) | Standard | Standard | Standard | Standard | Standard | Standard |
| Motion Event (submittable) | R | RWCS | R | RWCD | R | RWCDS |
| CAM Vehicle | R | RWC | R | RWCD | R | RWCD |
| Vehicle Type | R | RWC | R | RWCD | R | RWCD |
| Camera Incident Case | — | — | RWC | RWCD | — | RWCD |
| CAM Map View | RWCD | RWCD | RWCD | RWCD | RWCD | RWCD |
| CAM Export Log | — | — | — | R | — | R |
| Geo Dataset (legacy read-only) | R | R | R | R | R | R |
| Geo Admin Area (legacy read-only) | R | — | R | — | R | R |
| Geo Boundary (legacy read-only) | R | — | R | — | R | R |
| Geo Gazetteer Place (legacy read-only) | R | — | R | — | R | R |
| CAM Geo Settings | — | — | — | — | RW | RWCD |

Rules worth knowing:

- **Camera credential values** (username, password, secondary secret) are ordinary Data fields restricted to System Managers at permission level 1. Standard permission-aware REST, Desk, reports and exports honor the restriction; map data and portable Camera bundles omit credential values. The migration decrypts legacy Password values using the existing `encryption_key`, verifies the plaintext columns, then removes the old `__Auth` values. Preserve the key for that migration and for other Frappe-encrypted data; rehearse against a restorable staging backup before production.
- The **map, tiles and Natural Earth endpoints** require a signed-in user with **Camera read**. The apps-screen tile appears for anyone who can read Camera, Motion Event, CAM Vehicle or Geo Dataset.
- A **legal hold** on a case can only be placed or lifted by an Archive Manager or System Manager, with a reason. Nobody can delete the held case, its cameras, events and files, merge them into other records, cancel its events or rewrite its draft events, until the hold is lifted.
- **Exports leave a trace.** Camera bundles, camera lists, case bundles, case reports and map pictures are written to **CAM Export Log**, which nobody can change.
- The **reports** are granted to Viewer, Analyst, Archive Manager, Geo Administrator and System Manager, and only show rows the user may read.
- The **sidebar** hides any item the user cannot open; for example, a CAM Viewer does not see CAM Geo Settings.
- **User Permissions** limit people to a part of the archive. A permission on CAM City limits cameras and motion events to that city; use the Country → CAM Governorate → CAM City → CAM Street hierarchy. Existing Camera Area permissions are migrated only when safely mapped. A camera without a city stays visible to everyone unless **System Settings → Apply Strict User Permissions** is on.
- A site that changed the permissions of a DocType in the **Role Permission Manager** keeps its own version. App updates do not add new grants there; compare with the table above after an upgrade.
- Child tables (Camera Nearby Camera, Motion Event Nearby Camera, Geo Boundary Geometry) inherit the parent's permissions.

Don't widen DocType permissions to "make a link work". Assign the role instead.

### Camera attachments

Camera File rows are private and organized using Frappe's logical folder hierarchy: `Home/Camera Archive Management/<Camera ID>-<hash>`. Physical files remain in Frappe's standard flat public/private storage roots; renaming a Camera changes the logical folder but not the stored bytes. Gallery removal is non-destructive and retains the File row until an authorized user deletes it. Use `camera_archive_management.api.camera_bundle` export/import to package or re-import a Camera together with its files; bundle exports omit every permission-level-1 field.

## 3. CAM Geo Settings

Open it from the sidebar (**CAM Geo Settings**, at the bottom) or `/desk/cam-geo-settings`.

### 3.1 Local lookup

Siraj's **Geo Settings** controls the active Boundary Dataset, gazetteer dataset and reverse lookup. Old Camera fields are retained read-only; they do not control new lookups. Camera exposes the Siraj hierarchy and depth/provenance fields and preserves the Camera-specific linked Country → CAM Governorate → CAM City → CAM Street hierarchy.

### 3.2 Online geocoding (opt-in)

Configure the reverse geocoder, contact, fallback policy and caching in Siraj Geo Settings. Camera's text search only looks up local Siraj reference data and Natural Earth; it never sends typed text to an external geocoder. Reverse lookup additionally requires the caller to request it (`allow_external=1`, POST only). Review the provider's policy before enabling it.

### 3.3 Map tiles

Siraj Geo Settings owns layer enablement, default layer, provider fetching and cache controls. The Camera form and map use its catalog and provider state; historical Camera tile fields are not used.

### 3.4 Motion events

| Field | Default | Meaning |
|---|---|---|
| Default Motion Importance | Medium | Used when the event's camera has no importance. |
| Enable Nearby Camera Alerts | on | On save/submit, show active cameras within the radius and cameras linked as *Nearby Cameras*. |
| Nearby Camera Radius (m) | 500 | Radius for the alert and for the nearby-camera snapshot stored on the event. |

| Late Entry Warning (hours) | 72 | Warns when someone logs an event that happened longer ago. 0 turns it off. The event is saved either way. |

### 3.5 Local basemap

Siraj's `local` layer draws boundaries held on the Bench without a provider. Siraj also supports administrator-installed map packs. Camera's former `private/cam_tiles` folder and CAM settings are not read; the *Blank grid* remains available as a browser-only fallback.

### 3.6 Data quality

| Field | Default | Meaning |
|---|---|---|
| Verification Valid For (days) | 365 | A field of view that was verified longer ago counts as unverified. 0 means that it never expires. |

## 4. `site_config.json` keys

| Key | Type | Default | Effect |
|---|---|---|---|
| `camera_archive_allow_demo_data` | bool | absent (false) | Allows `setup.demo_data.create_demo_scenario` to run on this site. Leave it absent in production. |
| `camera_archive_allow_online_tile_fetch` | bool | absent | Legacy; no longer used. Configure provider policy in Siraj Geo Settings. |
| `encryption_key` | string | created by Frappe | Preserve across restores and upgrades. The credential migration needs the original key to decrypt legacy Camera Password values; Frappe also relies on it for other encrypted settings and fields. It is not used to encrypt the new plain-text Camera Data columns. |

```bash
bench --site <site> set-config -- encryption_key '<key>'     # "--" because keys may start with "-"
```

<a id="5-siraj-research-tile-companion-optional"></a>

## 5. Siraj-Research tile companion (required)

Siraj-Research `v2.14.0` is required. It owns the provider catalog, settings, connectivity, caches, packs and the `local` layer. Camera checks Camera read and forwards tile, active-layer and provider requests to Siraj without exposing provider URLs or keys.

The browser requests only the Bench. Siraj serves packs, cached tiles or an enabled provider, and may return an enlarged tile or locally drawn boundary map as a substitute. Siraj's `local` layer never requests an external provider. The Camera map also offers a browser-only *Blank grid* when no raster image is wanted.

- **Absent or outdated dependency.** Install/pin Siraj `v2.14.0` (or a newer compatible version); Camera does not silently restore archive-owned geography or caching.
- **Check it** with `bench --site <site> execute camera_archive_management.api.tiles.companion_status`. It reports version, installation and contract state, and layer names, never settings values.
- **CI** installs Siraj `v2.14.0` on MariaDB and PostgreSQL.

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
| Bulk camera location resolution | `long` | `api.spatial.queue_camera_resolution` |
| Geographic imports and tile refresh | Siraj | Managed by Siraj's jobs and provider controls |

Jobs carry deterministic job IDs and `deduplicate=True`, so repeated clicks don't pile up work. The site's scheduler must be enabled (`bench --site <site> enable-scheduler`) for the daily job.
