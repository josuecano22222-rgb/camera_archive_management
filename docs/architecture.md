# Architecture

Camera Archive Management is a standard Frappe v16 app: Python controllers and whitelisted methods on the server, desk JavaScript on the client, MariaDB or PostgreSQL for records, Redis/RQ for background work. Two design rules shape most of the code:

1. **Offline first.** Everything works with no outbound network. Country outlines, Natural Earth layers and Leaflet are bundled. Online geocoding and tile fetching are opt-in, time-boxed and circuit-broken.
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
    JOBS[RQ jobs<br/>import · bulk resolve · tile refresh]
    SCHED[Scheduler<br/>daily reconcile]
    GEO[geo/ package<br/>geometry · resolver · tile_cache]
    BUNDLE[[data/natural_earth<br/>SHA-256 pinned]]
  end
  DB[(MariaDB or<br/>PostgreSQL)]
  R[(Redis cache + queue)]
  FILES[[private files<br/>photos · GeoJSON · siraj_tile_cache]]
  SIRAJ{{Siraj-Research app<br/>optional companion}}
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
  API -. contract: LAYERS, _ENABLE_FLAG, _settings, _resolve_url .-> SIRAJ
  GEO -. only if enabled .-> OSM
  GEO -. only if enabled + POST .-> NOM
```

## 2. Data model

| Group | DocTypes | Notes |
|---|---|---|
| Registry | **Camera**, Camera Account, Camera Category, Camera Area (tree), Camera Type, Camera Nearby Camera (child) | Camera holds location (Geoloc + lat/lon), linked locality, lookup metadata, gallery, and System Manager–restricted credentials |
| Locality | Frappe **Country**, CAM Governorate → CAM City → CAM Street | Collision-aware human-readable document IDs; parent context is appended only when place names collide |
| Activity | **Motion Event** (submittable), Motion Event Nearby Camera (child) | Snapshots camera name/type/area/address/location at save time |
| Vehicles | **CAM Vehicle**, Vehicle Type | |
| Geography | Geo Dataset, Geo Boundary, Geo Boundary Geometry (child), Geo Admin Area (tree), Geo Gazetteer Place | Boundaries store bounding box and centroid for fast candidate filtering |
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

`api.tiles.tile` validates `layer/variant/z/x/y` and authorises the user (Camera read). It then serves from Siraj's shared cache (`private/siraj_tile_cache`) with an atomic, path-validated read. On a miss it fetches only when CAM, Siraj and site_config all allow it. Provider calls have 2 s / 3 s timeouts, a per-host circuit breaker and a per-tile lock, so concurrent misses cause one upstream request. Stale tiles are served immediately and refreshed on the `short` queue. Decision flow: [configuration.md §5](configuration.md#5-siraj-research-tile-companion-optional).

### 3.3 Geographic lookup

```mermaid
flowchart LR
  P[lat, lon] --> V[validate_pair]
  V --> BB[SQL: boundaries whose bbox contains the point<br/>antimeridian-aware, ≤ 5000]
  BB --> PIP[exact point-in-polygon<br/>shapely if installed, else pure Python]
  PIP --> L[finest level wins<br/>same-level overlap → ambiguous]
  L --> H[parent chain + admin hierarchy]
  P --> G[gazetteer: nearest place within radius<br/>haversine]
  H & G --> R[result: provenance + confidence]
  R -. no local match and allow_external and POST .-> N[Nominatim, rate-limited, cached]
```

### 3.4 Dataset import

Saving a Geo Dataset with status *Queued* triggers `doc_events → jobs.dispatch` and an RQ job (`long` queue, deterministic `job_id`, `deduplicate=True`). The job:

1. reads the **private** File;
2. enforces 25 MiB / 5000 features;
3. parses with `Decimal`;
4. validates every feature (code, label, integer level, parent and admin-area references, polygon geometry);
5. upserts boundaries with bbox and centroid inside a savepoint.

Any error rolls back to the savepoint and records *Failed* with the message. The daily reconciliation re-queues datasets stuck in *Queued* (≤ 100 per run).

## 4. Desk integration (Frappe v16)

| Surface | Implementation |
|---|---|
| Apps screen | `add_to_apps_screen` in `hooks.py`, gated by `api.map.has_app_permission` |
| Module sidebar | Six standard `Sidebar` JSON files under `<module>/sidebar/`, synced by migrate, filtered per user, labels translated |
| Dock | Standard `Dock` record under `dock/` (one entry) |
| Workspace | Public workspace with onboarding, number cards, charts, shortcuts, quick lists |
| List map views | `get_coords_method` plus small adapters for v16's rewritten `MapView` (Camera, Motion Event, Geo Boundary) |
| Change log | `change_log/v2/v2_x_y.md`, shown as *What's new* after updates |

## 5. Security boundaries

- **Authentication:** every API rejects Guest. **Authorisation:** per-DocType permission checks on top of Frappe's, per record through `get_list`.
- **Credentials:** username, password, and secondary-secret are ordinary Data fields at permlevel 1, with read/write access granted only to System Managers. Desk, permission-aware REST/list/export, report and dashboard paths enforce the field restriction; map and portable bundle payloads omit secrets. Legacy Password values are decrypted with the unchanged site `encryption_key`, verified in the Data columns, then removed from `__Auth`. Keep the key for migration and other Frappe-encrypted values; database backups now contain plaintext Camera credentials.
- **Camera attachments:** uploads are native private Frappe `File` records linked to Camera and placed in logical folders under `Home/Camera Archive Management/<Camera ID>-<hash>`. Physical files remain in Frappe's flat public/private roots. The migration copies public legacy files through Frappe's File lifecycle, verifies content before replacement, and preserves stable file bytes. Native File delete updates Camera references; gallery removal intentionally retains the File. Portable Camera bundles package attached bytes but exclude restricted fields.
- **Files:** dataset sources must be registered *private* Files. Tile cache paths are validated against traversal, and reads are atomic.
- **Network egress:** off by default. Each path needs an explicit setting, and some need an explicit request flag as well.
- **Input bounds:** every collection input and output is capped (see [configuration.md §6](configuration.md#6-limits-built-into-the-api)).

More in [security.md](security.md).

## 6. Migration history

The v15 → v16 migration (Frappe `v16.62.2`), its compatibility analysis, the patches and the live upgrade evidence are recorded in [migration/v16/](migration/v16/V16_COMPATIBILITY_REPORT.md). Patches live in `patches/v1_0/`; future ones go in `patches/v2_x/`.
