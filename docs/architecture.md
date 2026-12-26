# Architecture

Camera Archive Management is a standard Frappe v16 app: Python controllers and whitelisted methods on the server, desk JavaScript on the client, MariaDB or PostgreSQL for records, Redis/RQ for background work. Two design rules shape most of the code:

1. **Offline first.** Camera workflows work without external providers. Leaflet is bundled; Siraj supplies Natural Earth, country outlines, reference data and its no-provider `local` raster layer. External reverse geocoding and tile fetching are governed by Siraj.
2. **Least surprise for data.** Nothing rewrites records behind the user's back. Saving doesn't geocode, demo data needs an explicit flag, ambiguous lookups never overwrite links, and patches fail closed on ambiguous data.

---

## 1. System context

```mermaid
flowchart TB
  subgraph Browser
    D[Frappe desk<br/>forms · lists · reports]
    M[Camera Archive Map<br/>Leaflet + Natural Earth]
    IDB[(IndexedDB<br/>opt-in offline snapshot)]
    M <--> IDB
  end
  subgraph Server["Frappe v16 bench"]
    API[Whitelisted API<br/>accounts · map · natural_earth · spatial · tiles]
    CTRL[DocType controllers<br/>26 app DocTypes]
    JOBS[RQ jobs<br/>bulk resolve]
    SCHED[Scheduler<br/>camera reconciliation]
    GEO[geo/ package<br/>Siraj bridge · resolver · tile facade]
    BUNDLE[[Siraj Natural Earth<br/>catalog and geometry]]
  end
  DB[(MariaDB or<br/>PostgreSQL)]
  R[(Redis cache + queue)]
  FILES[[private files<br/>photos · GeoJSON · siraj_tile_cache]]
  SIRAJ{{Siraj-Research v2.14.0<br/>required geography and tiles}}
  OSM[(Tile provider<br/>opt-in)]
  NOM[(Nominatim<br/>opt-in)]

  D --> CTRL
  M --> API
  API --> GEO
  API --> CTRL
  GEO --> BUNDLE
  CTRL --> DB
  API --> DB
  JOBS --> DB
  CTRL -->|enqueue| R
  R --> JOBS
  SCHED --> R
  API --> FILES
  API -. active_layer, provider, tile, search, resolve .-> SIRAJ
  SIRAJ -. only if enabled .-> OSM
  SIRAJ -. only if enabled + POST .-> NOM
```

## 2. Data model

| Group | DocTypes | Notes |
|---|---|---|
| Registry | **Camera**, Camera Account, Camera Category, Camera Type, Camera Nearby Camera (child) | Camera holds location (Geoloc + lat/lon), linked locality, lookup metadata, gallery, and System Manager–restricted credentials |
| Locality | Frappe **Country**, CAM Governorate → CAM City → CAM Street | Collision-aware human-readable document IDs; parent context is appended only when place names collide |
| Activity | **Motion Event** (submittable), Motion Event Nearby Camera (child) | Snapshots camera name/type/area/address/location at save time |
| Vehicles | **CAM Vehicle**, Vehicle Type | |
| Geography | Siraj Boundary Dataset, Admin Boundary, Gazetteer Place; legacy Camera records retained read-only | Siraj owns boundaries, gazetteers and Natural Earth; Camera keeps historical references |
| Coverage | Camera Blind Sector, Camera FOV Preset, Camera Coverage Target (children) | `fov_geometry` on Camera is the GeoJSON that every analysis reads. `geo/fov.py` builds it on the server; `public/js/camera_fov.js` draws the same shape in the editor, and a test compares both |
| Investigation | Camera Incident Case, Case Event Link (child), CAM Map View, CAM Export Log | A legal hold is checked in `utils/permissions.py` when a record is deleted or cancelled |
| Settings | CAM Geo Settings (single) | |

All app DocTypes have *Track Changes* on, except CAM Map View and the CAM Export Log, which cannot be changed. Naming: `CAM-.####` (Camera), `MOT-.#####` (Motion Event), `CAM-VEH-.####` (CAM Vehicle), human-readable locality names with parent context added only on collision, and field-based names for areas and datasets.

## 3. Request paths

### 3.1 Archive map

```mermaid
sequenceDiagram
  participant B as Browser (map page)
  participant A as api.map.map_payload
  participant DB as Database
  participant C as Offline store
  B->>A: GET filters (camera/vehicle/event/area/time)
  A->>A: session ≠ Guest and Camera read?
  A->>DB: frappe.get_list (permission-filtered, capped 500 / 2000)
  DB-->>A: rows
  A-->>B: cameras, movements, limits, tile_layers
  B->>C: if offline option is on: save snapshot (size-bounded)
  Note over B,C: offline → render the snapshot with a "SAVED SNAPSHOT (not live)" banner
```

### 3.2 Tiles

`api.tiles.tile` validates `layer/variant/z/x/y`, authorises the user (Camera read), and delegates to Siraj. Siraj owns packs, cache, provider requests, backoff and substitutes, including its explicit `local` boundary map. The Camera facade exposes only Siraj's selected catalog and per-layer provider state. Decision flow: [configuration.md §5](configuration.md#5-siraj-research-tile-companion-required).

### 3.3 Geographic lookup

```mermaid
flowchart LR
  P[lat, lon] --> V[validate_pair]
  V --> S[Siraj geo_resolve: active dataset and gazetteer]
  S --> L[polygon containment, hierarchy and depth]
  S --> G[nearest place and provenance]
  L & G --> R[Camera-compatible aliases and confidence]
  R -. allow_external and POST, when Siraj allows .-> N[Siraj configured reverse geocoder]
```

### 3.4 Dataset import

Geographic imports are performed through Siraj's **Boundary Dataset** UI. Camera's migration copies historical Geo Dataset/Boundary/Gazetteer records into Siraj when possible without overwriting existing Siraj data, and retains legacy Camera references. The old Camera import endpoint is rejected; Siraj owns its import jobs and reconciliation.

## 4. Desk integration (Frappe v16)

| Surface | Implementation |
|---|---|
| Apps screen | `add_to_apps_screen` in `hooks.py`, gated by `api.map.has_app_permission` |
| Module sidebar | Six standard `Sidebar` JSON files under `<module>/sidebar/`, synced by migrate, filtered per user, labels translated |
| Dock | Standard `Dock` record under `dock/` (one entry) |
| Workspace | Public workspace with onboarding, number cards, charts, shortcuts, quick lists |
| List map views | `get_coords_method` plus small adapters for v16's rewritten `MapView` (Camera, Motion Event, Geo Boundary) |
| Change log | `change_log/v3/v3_0_0.md` and prior releases, shown as *What's new* after updates |

## 5. Security boundaries

- **Authentication:** every API rejects Guest. **Authorisation:** per-DocType permission checks on top of Frappe's, per record through `get_list`.
- **Credentials:** username, password, and secondary-secret are ordinary Data fields at permlevel 1, with read/write access granted only to System Managers. Desk, permission-aware REST/list/export, report and dashboard paths enforce the field restriction; map and portable bundle payloads omit secrets. Legacy Password values are decrypted with the unchanged site `encryption_key`, verified in the Data columns, then removed from `__Auth`. Keep the key for migration and other Frappe-encrypted values; database backups now contain plaintext Camera credentials.
- **Camera attachments:** uploads are native private Frappe `File` records linked to Camera and placed in logical folders under `Home/Camera Archive Management/<Camera ID>-<hash>`. Physical files remain in Frappe's flat public/private roots. The migration copies public legacy files through Frappe's File lifecycle, verifies content before replacement, and preserves stable file bytes. Native File delete updates Camera references; gallery removal intentionally retains the File. Portable Camera bundles package attached bytes but exclude restricted fields.
- **Files:** Camera attachments use native private Files. Geographic imports and tile cache paths are managed by Siraj.
- **Network egress:** off by default. Each path needs an explicit setting, and some need an explicit request flag as well.
- **Input bounds:** every collection input and output is capped (see [configuration.md §6](configuration.md#6-limits-built-into-the-api)).

More in [security.md](security.md).

## 6. Migration history

The v15 → v16 migration (Frappe `v16.62.2`), its compatibility analysis, the patches and the live upgrade evidence are recorded in [migration/v16/](migration/v16/V16_COMPATIBILITY_REPORT.md). Patches live in `patches/v1_0/`; future ones go in `patches/v2_x/`.
