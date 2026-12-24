# Security and privacy

Camera Archive Management stores where cameras are, what they saw and, optionally, how to log in to them. Treat a production site as sensitive. This page states what the app protects and how, and what remains the operator's job.

---

## 1. What is sensitive

| Asset | Where | Protection in the app |
|---|---|---|
| Camera credentials (username, password, secondary secret) | Camera → *Access Credentials* | Stored as ordinary Data values in the Camera database row, with all credential fields at permission level 1 and access granted only to System Managers. Frappe permission-aware Desk/REST/list/export paths omit those fields for other users; map and portable Camera bundle payloads omit credential values for everyone. Logs and reports must never serialize the values. Legacy encrypted values are decrypted with the existing site key during migration, verified, then removed from `__Auth`; the key itself is never changed. Camera and legacy Camera Credential Version diffs omit credential/profile fields, and migration scrubs those fields from existing Version records before deleting encrypted sources. |
| Camera locations and photos | Camera, private files | Role-based read; photos served through Frappe's authenticated file access |
| Movement history (who/what passed where, when) | Motion Event, CAM Vehicle | Role-based read; submitted events are immutable (cancel/amend leaves an audit trail); Track Changes on every DocType |
| Boundary datasets | Geo Dataset sources | Must be **private** Files |
| Offline browser copies | IndexedDB on the user's device | Opt-in only; per site and user; size-bounded; *Clear offline data* |

## 2. Access control

Role matrix: [configuration.md §2](configuration.md#2-roles-and-permissions). On top of Frappe's DocType permissions:

- Every whitelisted method rejects **Guest** and checks a specific permission (Camera read for map, tiles and Natural Earth; Geo Dataset read for lookups; CAM Geo Settings write for bulk resolution; Geo Dataset write for imports).
- Lists, maps and reports use permission-aware queries, so users only see records they may read, including counts in choropleths.
- A User Permission on an area includes the areas below it, and also hides the motion events of all other cameras ([configuration.md §2](configuration.md#2-roles-and-permissions)).
- A motion event lists the cameras near it, as information for whoever handles the event. People limited to an area therefore see the ID, area, status, distance and direction of a nearby camera outside it when they open the event, but not its address, network details or photos. The map leaves such cameras out.
- Importing a Camera bundle follows the same limits as the form.
- State-changing methods accept **POST only**. External geocoding additionally needs POST *and* `allow_external=1` *and* the setting.
- The sidebar, dock and apps-screen tile hide what the user cannot open. That is convenience, not a security boundary; the server checks are.

### Cases, holds and the export log

- A legal hold on a Camera Incident Case refuses deleting its cameras, events and files, merging them into other records, cancelling its events, and changing what a held draft event says, for every role. A held camera can still be maintained, for example moved; its history shows each change, and events keep the position they were recorded with. Someone with database or shell access can still remove them.
- CAM Export Log cannot be edited or deleted in the app. It holds user, time, what was exported and the checksum. It is not a protection against a database administrator.
- The SHA-256 checksums in a case bundle show whether a file changed after the export. They are not a signature: keep the checksum of the bundle from the log apart from the bundle.
- Exports and map answers never hold camera credentials or stream addresses.

### Camera attachment handling

Camera uploads use native Frappe `File` records linked to the Camera and stored with `is_private=1`. The app organizes them in the logical File folders `Home/Camera Archive Management/<Camera ID>-<hash>`; it does not invent nested disk paths. Frappe's standard writer keeps physical blobs in its flat `public/files` or `private/files` roots and controls private downloads. Camera write permission is required for native uploads; the bundle API checks Camera read/write or create access and each source File's read permission. The attachment migration copies public legacy Files into private Files, verifies content, updates Camera references, and only then removes the Camera-owned public File row.

Removing an image from the gallery only removes the Camera reference; it intentionally retains the File for recovery/reassignment. Deleting a linked File through Frappe removes stale gallery/Attach references. Every Desk user can list folder names, so they contain the Camera ID and never the IP address or email. Renaming a Camera re-homes its File records to the new logical folder without changing file bytes. Camera deletion uses Frappe's native attachment lifecycle. Standard Frappe exports do not include file bytes; use the Camera bundle endpoints to package/re-import Files. Bundles omit all restricted fields, reject malformed paths/checksum mismatches and re-create attachments as private Files.

## 3. Network egress

This app makes **no outbound requests** in a default installation, and neither do its maps in the browser. Frappe's own list maps and location fields would ask OpenStreetMap, Esri and Stadia for images, which tells them the area on screen; for the record types of this app, `camera_offline_maps.js` replaces that with the local basemap or a coordinate grid. Each map says which it shows.

| Egress | Enabled by | Safeguards |
|---|---|---|
| Location search and reverse geocoding (Nominatim) | CAM Geo Settings: Enable Online Geocoder + provider + contact-bearing User Agent. Location search also requires a signed-in Camera reader; reverse lookup additionally requires POST + `allow_external=1`. | Rate limit (30/min default and one request/second across workers), cache duration from Online Cache Days (30-day default, bounded to 1–365 days). Search sends the typed query; reverse lookup sends coordinates. |
| Raster tile fetch | CAM *Enable Online Tile Fetch* + Siraj *allow fetch* + not denied by `camera_archive_allow_online_tile_fetch: false` | 2 s / 3 s timeouts, circuit breaker, per-tile lock, layer allow-list from Siraj, zoom ≤ 19 |

Three things of the browser and of Frappe itself are outside the control of this app. None of them sends camera data:

- *Locate me* on a map asks the browser for the position of the device, only after a click. Some browsers use a location service of their maker for that.
- Frappe asks `api.github.com` once a day for new versions of the installed apps. Turn it off with *System Settings → Disable System Update Notification*.
- Frappe can send usage data to `pulse.m.frappe.cloud`, but only when the site configuration has a `pulse_api_key` and *Allow Sending Usage Data for Improving Applications* is on. Leave the key out.

**Privacy note:** online location search discloses the typed place query and reverse geocoding discloses the selected coordinates to a third party; tile fetching discloses the areas users look at, through the server's IP. Run a privacy assessment before enabling any of these features.

## 4. Input handling and resource limits

- Coordinates are validated (finite, in range, ordered) before use. GeoJSON is parsed with `Decimal` and validated feature by feature.
- Tile coordinates, layer and variant names are allow-listed. Cache paths are built from validated parts, opened with `O_NOFOLLOW` and written atomically (`os.replace`). The lock directory refuses symlinks.
- Collections are capped: map payloads, list maps, choropleth inputs, bulk jobs, dataset size and features ([configuration.md §6](configuration.md#6-limits-built-into-the-api)). Tile endpoints are rate-limited per user.
- Vendored front-end libraries are pinned and listed with licences in `camera_archive_management/public/vendor/NOTICE.md`.

## 5. Operational hardening checklist

- [ ] HTTPS only (`bench setup lets-encrypt` or your proxy), HSTS at the proxy.
- [ ] `developer_mode`, `allow_tests` and `camera_archive_allow_demo_data` **absent** in production `site_config.json`.
- [ ] Protect database backups, exports, and site files as sensitive material. Camera username, password and secondary-secret values are stored as plain Data in the database and restricted to System Managers by field-level permission. Protect database backups and exports as sensitive material; portable Camera bundles deliberately omit all restricted credential fields.
- [ ] Preserve the Frappe `encryption_key` separately from database backups. It is required during upgrade to recover legacy encrypted Camera values and remains necessary for other Frappe-encrypted values; never replace or remove it as part of this app migration ([operations.md §3](operations.md#3-backups-and-restore)).
- [ ] Give users the narrowest CAM role and keep System Manager access to administrators. Camera read/export alone does not expose permission-level-1 credentials; the app's Camera bundle exporter excludes credential fields even for an authorized export.
- [ ] Use API keys per integration user, never the Administrator's; rotate them.
- [ ] Keep the online geocoder and tile fetch off unless approved; set `camera_archive_allow_online_tile_fetch: false` as an emergency brake when needed.
- [ ] Enable offline browser storage only on managed devices.
- [ ] Apply Frappe and app updates promptly ([upgrading.md §4](upgrading.md#4-updating-within-2x)).
- [ ] Review the diagnostics bundle before sharing it, even though it is redacted ([operations.md §6](operations.md#6-diagnostics-bundle)).

## 6. Assurance

Each change runs through:

- **Semgrep** with Frappe's ruleset;
- **pip-audit** for Shapely and **npm audit** for the bundled Leaflet, also every week. Frappe and its dependencies are not part of this check: keep the bench up to date;
- Ruff, ESLint and Prettier;
- **permission tests** (`api/test_permissions.py`, per-role read/write/deny checks across endpoints);
- a guest-denial check on the live upgraded site;
- a fail-closed **secret scan** in the diagnostics collector.

## 7. Reporting a vulnerability

Please report suspected vulnerabilities privately, see [SECURITY.md](../SECURITY.md). Don't open a public issue with exploit details.
