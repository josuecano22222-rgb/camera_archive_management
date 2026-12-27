# User guide

This guide is for people who use Camera Archive Management every day: operators, analysts, registry owners and GIS administrators. Administrators should also read [configuration.md](configuration.md). An Arabic step-by-step onboarding is in [`docs/ar/onboarding/`](../camera_archive_management/docs/ar/onboarding/README.md), with the English version in [`docs/onboarding/`](../camera_archive_management/docs/onboarding/README.md).

> What you can see and do depends on your role. If a menu entry described here is missing, ask your administrator for the role listed in [configuration.md §2](configuration.md#2-roles-and-permissions).

---

## 1. Concepts in one picture

```mermaid
erDiagram
  CAMERA_AREA ||--o{ CAMERA_AREA : "parent of"
  CAMERA_ACCOUNT ||--o{ CAMERA : owns
  CAMERA_CATEGORY ||--o{ CAMERA : classifies
  CAMERA_AREA ||--o{ CAMERA : contains
  CAMERA_TYPE ||--o{ CAMERA : classifies
  COUNTRY ||--o{ CAM_GOVERNORATE : contains
  CAM_GOVERNORATE ||--o{ CAM_CITY : contains
  CAM_CITY ||--o{ CAM_STREET : contains
  CAM_STREET ||--o{ CAMERA : "camera location"
  CAMERA ||--o{ CAMERA_NEARBY_CAMERA : "lists nearby"
  CAMERA ||--o{ MOTION_EVENT : records
  CAM_VEHICLE ||--o{ MOTION_EVENT : "appears in"
  VEHICLE_TYPE ||--o{ CAM_VEHICLE : classifies
  GEO_DATASET ||--o{ GEO_BOUNDARY : contains
  GEO_DATASET ||--o{ GEO_ADMIN_AREA : contains
  GEO_DATASET ||--o{ GEO_GAZETTEER_PLACE : contains
  GEO_BOUNDARY ||--o{ CAMERA : "located in"
  GEO_ADMIN_AREA ||--o{ CAMERA : "located in"
```

- A **Camera** can belong to a **Camera Account**, has a **Camera Category** and **Camera Type**, and selects its locality from **Country → CAM Governorate → CAM City → CAM Street**. Human-readable place names are used as IDs unless a same-name place requires parent context to distinguish it.
- A **Camera Account** groups independently managed cameras; editing or removing one Camera does not modify its siblings.
- A **Motion Event** is one detection, an *Entry* or *Exit*, by one camera, optionally tied to a **CAM Vehicle**. When it is saved, the event keeps a *snapshot* of the camera's name, type, area, address and location. Later edits to the camera do not rewrite history.
- **Geo Datasets** hold boundaries, admin areas and gazetteer places. They let the system tell you *where* a coordinate is.

## 2. Navigating the desk

Open the app from the apps screen (**Camera Archive Management** tile), from the **Camera Archive** entry in the desk's dock, or directly at `/desk/camera-archive-management`.

The desk dock opens six focused sidebars: **Camera Archive**, **Camera Archive Map**, **Geographic Camera**, **Reports**, **Settings**, and **Reference Catalogs**. The main **Camera Archive** sidebar has Home, then Camera, Camera Account, Motion Event, and CAM Vehicle. Geographic Camera groups Country → CAM Governorate → CAM City → CAM Street with boundary and dataset tools; Settings groups reference-data setup. The **Reference Catalogs** shortcut gives direct links to all six requested catalogs: Camera Category, Camera Account, Country, CAM Governorate, CAM City, and CAM Street. The Reports sidebar groups the available reports by domain. Each item is filtered by the signed-in user's permissions.

The **Home** workspace shows the setup checklist as a card in the bottom-right corner (it can be collapsed, dismissed, or put away for a day), number cards (active cameras, events today, …), charts (events per day, events by type, cameras by status, …) and shortcuts. See [onboarding/README.md](../camera_archive_management/docs/onboarding/README.md#the-floating-panel).

**Guided tours.** The checklist's *Register a camera* and *Record a vehicle movement event* buttons open the form with a short tour of the fields that matter most; the map page has its own tour of the filters, the basemap, the badge that says where the tiles came from, the tools, the saved snapshot and the counts. Tours are dismissed with *Skip* and do not return once finished. A System Manager replays one with **Show Tour** on the tour record, and resets the map tour for everyone with **Reset**. See [onboarding/README.md](../camera_archive_management/docs/onboarding/README.md#guided-tours).

Useful keyboard habits in Frappe: `Ctrl+K` / `Cmd+K` opens the awesome bar ("new camera", "motion event list"); `Ctrl+S` saves; `Ctrl+B` creates a new record of the current type.

## 3. Cameras

**Create:** Camera → *+ Add Camera*. Required: **Camera Name** and **Status** (Active, Inactive, Maintenance). Recommended: Camera Type, Area, Importance (Low → Critical) and a location.

**Location** has three equivalent inputs:

1. click on the map in the **Location** field;
2. type **Latitude** and **Longitude** in decimal degrees (WGS 84, e.g. `52.3731`, `4.8922`);
3. paste a GeoJSON point.

The fields stay in sync and are validated (range, order, finite numbers). The map's place search checks the active local gazetteer first; online Nominatim search and reverse lookup are opt-in and disclose the query or coordinates. Saving does **not** geocode: by design, nothing rewrites a camera's geographic links behind the user's back. Choose the linked locality hierarchy **Country → CAM Governorate → CAM City → CAM Street**; dependent choices are filtered and the parent values are synchronized automatically. Camera links now point to these catalog records rather than free-text place strings. Links to geographic boundary/admin records are filled in one of two ways:

- by **bulk resolution** (below). It sets **Geo Boundary**, **Geo Admin Area**, **Lookup Source**, **Lookup Confidence**, **Lookup Ambiguous** and **Lookup Resolved At**. An ambiguous match never picks a boundary. Cameras that already have links are skipped unless `overwrite` is requested; then the links follow the camera's position, and disappear where nothing matches;
- by hand: pick Geo Boundary / Geo Admin Area yourself, for example after checking `api.spatial.resolve_coordinates` ([api-reference.md](api-reference.md#spatial)).

**Camera Account** groups cameras that belong to the same organization or owner. **Camera Category** classifies each device. Open an account to see its linked cameras, filter them by category, location, status, priority or type, and view them on the account map. Each camera remains a separate record; changing or deleting one device does not replace the account or its siblings.

**Nearby Cameras** (table) are cameras that should be checked together with this one, e.g. both ends of a tunnel. They are included in motion-event alerts.

**Images:** *Main Image* plus a gallery. Images are shown on the map popup and in the gallery viewer.

**Access Credentials** tab: username, password and secondary-secret values are plain-text Data fields restricted to System Managers at permission level 1. Frappe permission-aware reads and exports omit them for other users; map payloads and portable Camera bundles omit credential values for everyone. Never place secrets in notes, reports or logs, and protect database backups as plaintext-secret material. Preserve the site's original `encryption_key` during upgrades so legacy encrypted values can be recovered.

**Bulk-resolve locations** (for example after importing a new dataset): there is currently no desk button for this. A CAM Geo Administrator or System Manager queues it through the API (`POST`, 1–250 cameras per call, optional `dataset` and `overwrite`); it runs on the `long` queue:

```bash
bench --site <site> execute camera_archive_management.api.spatial.queue_camera_resolution \
  --kwargs '{"camera_names": ["CAM-0001", "CAM-0002"]}'
```

**New camera with map** (Camera list, or *New camera* on the map) asks for the same facts in five steps: identity, location, coverage, details and photos, review. The last step warns about a serial number, name or position that is already in use, and saves nothing before you choose *Create camera*. *Similar camera* on a camera starts the steps with its type, account, area and view filled in.

**Position from elsewhere:** paste `31.9539, 35.9106`, `31°57'14"N 35°54'38"E` or a map link that contains coordinates into *Paste coordinates or a map link*. The app reads the text; it never opens the link.

**Field of view** (tab *Coverage & Notes*):

1. Tick *Show field of view* and choose a wedge, all around (360°) or a drawn polygon.
2. Drag the orange handle to turn the camera, the square handles for the width and the round one for the range, or type the numbers. *Along a street* takes the direction from two points. *Lens calculator* derives width and range from the sensor and focal length.
3. List directions that something blocks under **Blind Sectors**, and directions the camera can be turned to under **View Presets**. A preset is a note; the app never controls a camera.
4. Set **Last Verified On** after somebody compared the view with the real picture. Views that nobody verified have a dashed line on the map.

The view is a flat estimate: walls, trees, hills and light are not known. **Data Completeness** shows how many useful facts are filled in.

**Import from CSV** (Camera list → menu): download the template, choose the file, check the columns and the result of each row, then import. Existing cameras are never changed. **Identity card** prints a card with a QR code. **Add notes** on a photo draws arrows, boxes and text on a copy; the original stays as it is.

The *Open camera image map* button in the Camera list jumps to the archive map focused on cameras.

## 4. Motion events

**Record:** Motion Event → *+ Add*. Required: **Camera**, **Motion Type** (Entry / Exit) and **Detected At**. Optional: **CAM Vehicle**, Importance (defaults from the camera, then from settings), Notes.

Lifecycle: *Draft* → **Submit** (locks the record; Operators can submit) → *Cancel* → *Amend* (creates `MOT-xxxxx-1` linked by *Amended From*). Use amendment, not deletion, to correct a submitted event; the audit trail stays intact.

On save you see a **nearby-camera alert**: active cameras within the configured radius (default 500 m) plus the camera's listed nearby cameras. The list is stored on the event so investigators see what was nearby *then*.

The form also takes who or what was seen (**Subject Description**, **Person Count**, **Vehicle Color**), how certain that is (**Confidence**), an **Evidence File** and a **Reference No.** An event that happened more than 72 hours ago gives a warning, because that is often a typing mistake.

**Several events at once:** *Log sequence* in the list takes one row for each camera that a vehicle or person passed. *Import events from CSV* reads a file, with the same check as for cameras. *Duplicate* and *Opposite event* on a saved event start the next one with the same details.

**Tracks:** events with the same **Track ID** are one movement. *Group as one track* in the list sets it, also on submitted events; nothing else on them changes. *Where next?* on an event lists the cameras to check next, with the reasons: distance, direction of travel, direction of the camera and time. It is a suggestion, not evidence.

### Incident cases

**Camera Incident Case** collects events and cameras as numbered exhibits with a timeline. Analysts and Archive Managers use it.

- *Export → Bundle with checksums (ZIP)* holds the records, photos and evidence files, and a manifest with the SHA-256 checksum of each file.
- *Export → Report to print or save as PDF* prints through the browser.
- **Legal Hold** keeps the case, its records and files from being deleted, and its draft events from being rewritten. **Archived** makes a closed case read-only.
- Each export is written to **CAM Export Log** with its checksum.

## 5. Vehicles

CAM Vehicle holds a name (required), plate/number, Vehicle Type, image, status and notes. Open a vehicle and use **Vehicle Movement Timeline** (report) to see its events in order across cameras, or play the movement track on the map.

## 6. Geographic data

The app ships with the **Natural Earth 1:110m countries** dataset (public domain). It is enough to say which country a camera is in. For city- or district-level answers, import your own boundaries.

**Import a GeoJSON dataset** (CAM Geo Administrator):

1. Geo Dataset → *+ Add*. Fill in **Dataset Id** (stable, e.g. `nl-municipalities-2026`), **Label**, **Source**, **License Id** and **Attribution**. All are required, because licence tracking is mandatory.
2. Attach the file as a **private** attachment in **Source File**.
3. Set **Import Status** to **Queued** and save. A background job on the `long` queue imports it. When it ends, the status is **Complete**, with the **Feature Count**, or **Failed**, with the reason in **Import Error**.
4. Make it the **Active Dataset** in CAM Geo Settings and bulk-resolve cameras (§3).

**Import a new version of the file:** replace **Source File** and set **Import Status** to **Queued** again. Boundaries are matched by their code:

- a known code gets the new shape, label and level, and cameras keep their link to it;
- a new code is added;
- a boundary that is not in the file stays, because cameras may refer to it;
- a boundary with the **Source Kind** *Manual*, *Verified* or *Disputed* is not changed, because a person has taken responsibility for it.

The timeline of the dataset says how many boundaries were added and changed, and names those that were left alone. Afterwards, bulk-resolve the cameras with `overwrite`.

File requirements:

- a GeoJSON `FeatureCollection`, UTF-8, at most **25 MiB** and **5000 features**;
- each feature: `Polygon` or `MultiPolygon` geometry and an integer `properties.level` (0 = country, larger = finer);
- a unique code in `properties.boundary_code`, `properties.code` or the feature `id`;
- a label in `properties.label` or `properties.name`;
- optional `properties.parent_code` (hierarchy) and `properties.admin_area_code`.

```json
{"type": "FeatureCollection", "features": [
  {"type": "Feature", "id": "NL-NH",
   "properties": {"code": "NL-NH", "name": "Noord-Holland", "level": 1, "parent_code": "NL"},
   "geometry": {"type": "Polygon", "coordinates": [[[4.5, 52.2], [5.3, 52.2], [5.3, 53.2], [4.5, 53.2], [4.5, 52.2]]]}}
]}
```

An import is all-or-nothing: any invalid feature fails the whole file with a precise message (feature index and reason), and nothing partial is kept. If a job dies, the daily reconciliation re-queues datasets stuck in *Queued*.

**Point-in-polygon** is exact; Camera installs `shapely>=2,<3` to accelerate large, detailed datasets and retains a pure-Python fallback for geometry operations.

**Confidence** on a lookup: `0.95` inside exactly one boundary at the finest level; `0.6` inside a boundary but with competing candidates (marked *ambiguous*); `0.55` nearest gazetteer place only; `0` no local match.

**Online reverse geocoding** (Nominatim) is off by default and requires explicit administrator opt-in; see [configuration.md §3.2](configuration.md#32-online-geocoding-opt-in).

## 7. The Camera Archive Map

`/desk/camera-archive-map` (sidebar → **Map**) is the operational picture:

- **Cameras** coloured by status. Popups show photo, type, area, address and coordinates (click to copy), plus recent events.
- **Movement tracks** for vehicles, with a **timeline** you can *Play* / *Pause* to replay movements in order.
- **Filters:** date range (*Last 24 hours*, *Last 30 days* or custom), camera status, area, vehicle. *Apply filters*, then *Fit results*.
- **Basemap:** Standard / Aerial / Hybrid when Siraj enables them; Siraj's *Local map* draws boundaries on the Bench, or choose the browser-only *Blank grid* ([configuration.md §3.5](configuration.md#35-local-basemap)). Siraj's local map still needs a reachable Bench; only the grid is drawn without a server connection.
- **Geography layers:** Natural Earth countries, capitals and a country choropleth (cameras per country or custom values).
- **Tools:** *Locate me* (browser geolocation; asks permission), *Measure distance*, **Area** measurement, *Clear tools*.
- **Coverage:** *Fields of view* draws what each camera sees, *Overlap* colours places by the number of cameras that see them. Click a view or camera to see its details and *Edit view* right there; nothing is stored until you choose *Save*.
- **Who sees a point?** ranks the cameras that see the place you click, with the reasons, and names cameras close by that miss it.
- **Area coverage** measures how much of an area or boundary the active cameras see, and marks the rest in red. An area needs an outline: draw it on its form, or link a Geo Boundary.
- **Plan a camera** tries out a camera that does not exist. *Test in an area* shows the effect; *Convert to camera* opens the steps for a new camera.
- **Find events** searches by period, area, track and words, and draws the result.
- **Saved views** keep filters, layers and position for you. **Export or print** makes a picture with legend, filters, time, scale and north arrow, or a table of the cameras.
- **Insights panel:** daily movement rhythm, movement type breakdown, recent motion events.
- **Offline (opt-in, off by default):** tick **Save map snapshot, details and images offline** to keep recent filtered maps, opened popups and viewed images in this browser (IndexedDB, per site and user, size-bounded). When the server can't be reached, a matching snapshot is shown with an **OFFLINE CACHED SNAPSHOT** / **SAVED SNAPSHOT (not live)** banner and never passes as live data. Use it only on trusted managed devices; **Clear offline data** removes it. Details in [offline-storage.md](../camera_archive_management/docs/offline-storage.md).

The Camera, Motion Event and Geo Boundary list views also have a **Map** view (view switcher → *Map*) that plots up to 5000 records matching the current filters.

## 8. Reports

| Report | Answers |
|---|---|
| **Camera Coverage** | How many cameras each area, type, status or lookup source has, and how many of them have coordinates |
| **Camera Fleet Summary** | Active, inactive and maintained cameras by area, type or status |
| **Camera Master List** | The register of cameras, with your own columns and filters |
| **Coverage Gap Report** | What the active cameras miss: the share of each area, and its coverage targets such as gates and roads |
| **Camera Data Quality** | Which cameras lack coordinates, a field of view, a verification, a photo or an area, or share a serial number |
| **Geo Location Quality** | Which cameras lack coordinates or an admin area, or have an ambiguous lookup |
| **Camera Activity Report** | Entries, exits and last event of each camera, also of cameras without any |
| **Vehicle Activity Report** | The same for each vehicle |
| **Area Security Overview** | Cameras and movements of each area |
| **Vehicle Movement Timeline** | Where a vehicle went, in order, with the camera and area for each event |
| **Unidentified Movement Report** | Movements without a vehicle |
| **Motion Event Log** | All events of a period, with place and importance |
| **Motion Events Register** | The register of events, with your own columns and filters |

Cancelled events are not counted. The six movement reports run in the background: press **Generate New Report**, and refresh when it is ready.

All reports respect permissions and can be exported (CSV/Excel) by users with export rights. Credential fields are never included.

## 9. Demo data

On a test site with `camera_archive_allow_demo_data` enabled, an administrator can load a synthetic scenario. It contains 12 cameras, 4 areas, 8 vehicles and 72 events, all tagged **SYNTHETIC DEMO DATA** (`CAM-MAP-V1-DEMO`), and the map shows a **DEMO INCLUDED** badge. Removing the demo deletes exactly those records and leaves everything else alone. See [installation.md §11](installation.md).

## 10. Arabic and right-to-left

Switch **My Settings → Language → العربية**. Labels, the map, popups and reports are translated, and the layout mirrors. Country names on the map use their Arabic names.
