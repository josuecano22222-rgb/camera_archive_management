# User guide

This guide is for people who use Camera Archive Management every day: operators, analysts, registry owners and GIS administrators. Administrators should also read [configuration.md](configuration.md). An Arabic step-by-step onboarding is in [`docs/ar/onboarding/`](../camera_archive_management/docs/ar/onboarding/README.md), with the English version in [`docs/onboarding/`](../camera_archive_management/docs/onboarding/README.md).

> What you can see and do depends on your role. If a menu entry described here is missing, ask your administrator for the role listed in [configuration.md §2](configuration.md#2-roles-and-permissions).

---

## 1. Concepts in one picture

```mermaid
erDiagram
  CAMERA_AREA ||--o{ CAMERA_AREA : "parent of"
  CAMERA_AREA ||--o{ CAMERA : contains
  CAMERA_TYPE ||--o{ CAMERA : classifies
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

- A **Camera** sits in a **Camera Area** (a tree: city → district → site) and has a **Camera Type**.
- A **Motion Event** is one detection, an *Entry* or *Exit*, by one camera, optionally tied to a **CAM Vehicle**. When it is saved, the event keeps a *snapshot* of the camera's name, type, area, address and location. Later edits to the camera do not rewrite history.
- **Geo Datasets** hold boundaries, admin areas and gazetteer places. They let the system tell you *where* a coordinate is.

## 2. Navigating the desk

Open the app from the apps screen (**Camera Archive Management** tile), from the **Camera Archive** entry in the desk's dock, or directly at `/desk/camera-archive-management`.

The module sidebar:

| Position | Entries |
|---|---|
| Top | **Home** (workspace), **Map**, **Camera**, **Motion Event**, **CAM Vehicle** |
| Map & Geographic Data | Geo Dataset, Geo Boundary, Geo Admin Area, Geo Gazetteer Place |
| Reports (collapsed) | Camera Coverage, Vehicle Movement Timeline, Geo Location Quality |
| Setup (collapsed) | Camera Area, Camera Type, Vehicle Type |
| Bottom | CAM Geo Settings |

The **Home** workspace shows the onboarding checklist, number cards (active cameras, events today, …), charts (events per day, events by type, cameras by status, …) and shortcuts.

Useful keyboard habits in Frappe: `Ctrl+K` / `Cmd+K` opens the awesome bar ("new camera", "motion event list"); `Ctrl+S` saves; `Ctrl+B` creates a new record of the current type.

## 3. Cameras

**Create:** Camera → *+ Add Camera*. Required: **Camera Name** and **Status** (Active, Inactive, Maintenance). Recommended: Camera Type, Area, Importance (Low → Critical) and a location.

**Location** has three equivalent inputs:

1. click on the map in the **Location** field;
2. type **Latitude** and **Longitude** in decimal degrees (WGS 84, e.g. `52.3731`, `4.8922`);
3. paste a GeoJSON point.

The fields stay in sync and are validated (range, order, finite numbers). Saving does **not** geocode: by design, nothing rewrites a camera's geographic links behind the user's back. Links are filled in one of two ways:

- by **bulk resolution** (below). It sets **Geo Boundary**, **Geo Admin Area**, **Lookup Source**, **Lookup Confidence**, **Lookup Ambiguous** and **Lookup Resolved At**. Ambiguous matches never overwrite links, and existing links are kept unless `overwrite` is requested;
- by hand: pick Geo Boundary / Geo Admin Area yourself, for example after checking `api.spatial.resolve_coordinates` ([api-reference.md](api-reference.md#spatial)).

**Nearby Cameras** (table) are cameras that should be checked together with this one, e.g. both ends of a tunnel. They are included in motion-event alerts.

**Images:** *Main Image* plus a gallery. Images are shown on the map popup and in the gallery viewer.

**Access Credentials** tab (System Manager only): label, username, password, secondary secret, rotation date and notes. Passwords are encrypted at rest and never appear in lists, reports, exports or the map.

**Bulk-resolve locations** (for example after importing a new dataset): there is no desk button for this in 2.0.0. A CAM Geo Administrator or System Manager queues it through the API (`POST`, 1–250 cameras per call, optional `dataset` and `overwrite`); it runs on the `long` queue:

```bash
bench --site <site> execute camera_archive_management.api.spatial.queue_camera_resolution \
  --kwargs '{"camera_names": ["CAM-0001", "CAM-0002"]}'
```

The *Open camera image map* button in the Camera list jumps to the archive map focused on cameras.

## 4. Motion events

**Record:** Motion Event → *+ Add*. Required: **Camera**, **Motion Type** (Entry / Exit) and **Detected At**. Optional: **CAM Vehicle**, Importance (defaults from the camera, then from settings), Notes.

Lifecycle: *Draft* → **Submit** (locks the record; Operators can submit) → *Cancel* → *Amend* (creates `MOT-xxxxx-1` linked by *Amended From*). Use amendment, not deletion, to correct a submitted event; the audit trail stays intact.

On save you see a **nearby-camera alert**: active cameras within the configured radius (default 500 m) plus the camera's listed nearby cameras. The list is stored on the event so investigators see what was nearby *then*.

## 5. Vehicles

CAM Vehicle holds a name (required), plate/number, Vehicle Type, image, status and notes. Open a vehicle and use **Vehicle Movement Timeline** (report) to see its events in order across cameras, or play the movement track on the map.

## 6. Geographic data

The app ships with the **Natural Earth 1:110m countries** dataset (public domain). It is enough to say which country a camera is in. For city- or district-level answers, import your own boundaries.

**Import a GeoJSON dataset** (CAM Geo Administrator):

1. Geo Dataset → *+ Add*. Fill in **Dataset Id** (stable, e.g. `nl-municipalities-2026`), **Label**, **Source**, **License Id** and **Attribution**. All are required, because licence tracking is mandatory.
2. Attach the file as a **private** attachment in **Source File**.
3. Set **Import Status** to **Queued** and save. A background job on the `long` queue imports it; **Import Progress**, **Feature Count** and **Import Error** update as it runs.
4. Make it the **Active Dataset** in CAM Geo Settings and bulk-resolve cameras (§3).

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

**Point-in-polygon** is exact with or without the optional `shapely` library (`geo` extra); shapely only makes it faster on large, detailed datasets.

**Confidence** on a lookup: `0.95` inside exactly one boundary at the finest level; `0.6` inside a boundary but with competing candidates (marked *ambiguous*); `0.55` nearest gazetteer place only; `0` no local match.

**Online reverse geocoding** (Nominatim) is off by default and requires explicit administrator opt-in; see [configuration.md §3.2](configuration.md#32-online-geocoding-opt-in).

## 7. The Camera Archive Map

`/desk/camera-archive-map` (sidebar → **Map**) is the operational picture:

- **Cameras** coloured by status. Popups show photo, type, area, address and coordinates (click to copy), plus recent events.
- **Movement tracks** for vehicles, with a **timeline** you can *Play* / *Pause* to replay movements in order.
- **Filters:** date range (*Last 24 hours*, *Last 30 days* or custom), camera status, area, vehicle. *Apply filters*, then *Fit results*.
- **Basemap:** Standard / Aerial / Hybrid when tile layers are enabled; otherwise bundled country outlines are drawn without any network access.
- **Geography layers:** Natural Earth countries, capitals and a country choropleth (cameras per country or custom values).
- **Tools:** *Locate me* (browser geolocation; asks permission), *Measure distance*, **Area** measurement, *Clear tools*.
- **Insights panel:** daily movement rhythm, movement type breakdown, recent motion events.
- **Offline (opt-in, off by default):** tick **Save map snapshot, details and images offline** to keep recent filtered maps, opened popups and viewed images in this browser (IndexedDB, per site and user, size-bounded). When the server can't be reached, a matching snapshot is shown with an **OFFLINE CACHED SNAPSHOT** / **SAVED SNAPSHOT (not live)** banner and never passes as live data. Use it only on trusted managed devices; **Clear offline data** removes it. Details in [offline-storage.md](../camera_archive_management/docs/offline-storage.md).

The Camera, Motion Event and Geo Boundary list views also have a **Map** view (view switcher → *Map*) that plots up to 5000 records matching the current filters.

## 8. Reports

| Report | Answers | Typical filter |
|---|---|---|
| **Camera Coverage** | Which areas have how many cameras, by status and importance, and where coverage is thin | Area, status |
| **Vehicle Movement Timeline** | Where a vehicle went, in order, with the camera and area for each event | Vehicle, date range |
| **Geo Location Quality** | Which cameras lack coordinates, have low confidence or ambiguous lookups | Dataset, confidence |

All reports respect permissions and can be exported (CSV/Excel) by users with export rights. Credential fields are never included.

## 9. Demo data

On a test site with `camera_archive_allow_demo_data` enabled, an administrator can load a synthetic scenario. It contains 12 cameras, 4 areas, 8 vehicles and 72 events, all tagged **SYNTHETIC DEMO DATA** (`CAM-MAP-V1-DEMO`), and the map shows a **DEMO INCLUDED** badge. Removing the demo deletes exactly those records and leaves everything else alone. See [installation.md §11](installation.md).

## 10. Arabic and right-to-left

Switch **My Settings → Language → العربية**. Labels, the map, popups and reports are translated, and the layout mirrors. Country names on the map use their Arabic names.
