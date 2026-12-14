# Security and privacy

Camera Archive Management stores where cameras are, what they saw and, optionally, how to log in to them. Treat a production site as sensitive. This page states what the app protects and how, and what remains the operator's job.

---

## 1. What is sensitive

| Asset | Where | Protection in the app |
|---|---|---|
| Camera credentials (username, password, secondary secret) | Camera → *Access Credentials* | Since v2.2.0 these are ordinary Data fields stored **in plain text** at permlevel 0. Every user with Camera read access can read them; users with Camera export permission can export them. Map payloads omit them, but ordinary REST/list/report access follows Camera permissions. Database access, backups, and exports therefore expose these values. |
| Camera locations and photos | Camera, private files | Role-based read; photos served through Frappe's authenticated file access |
| Movement history (who/what passed where, when) | Motion Event, CAM Vehicle | Role-based read; submitted events are immutable (cancel/amend leaves an audit trail); Track Changes on every DocType |
| Boundary datasets | Geo Dataset sources | Must be **private** Files |
| Offline browser copies | IndexedDB on the user's device | Opt-in only; per site and user; size-bounded; *Clear offline data* |

## 2. Access control

Role matrix: [configuration.md §2](configuration.md#2-roles-and-permissions). On top of Frappe's DocType permissions:

- Every whitelisted method rejects **Guest** and checks a specific permission (Camera read for map, tiles and Natural Earth; Geo Dataset read for lookups; CAM Geo Settings write for bulk resolution; Geo Dataset write for imports).
- Lists and maps use permission-aware queries (`frappe.get_list`), so users only see records they may read, including counts in choropleths.
- State-changing methods accept **POST only**. External geocoding additionally needs POST *and* `allow_external=1` *and* the setting.
- The sidebar, dock and apps-screen tile hide what the user cannot open. That is convenience, not a security boundary; the server checks are.

## 3. Network egress

A default installation makes **no outbound requests**.

| Egress | Enabled by | Safeguards |
|---|---|---|
| Location search and reverse geocoding (Nominatim) | CAM Geo Settings: Enable Online Geocoder + provider + contact-bearing User Agent. Location search also requires a signed-in Camera reader; reverse lookup additionally requires POST + `allow_external=1`. | Rate limit (30/min default and one request/second across workers), cache duration from Online Cache Days (30-day default, bounded to 1–365 days). Search sends the typed query; reverse lookup sends coordinates. |
| Raster tile fetch | CAM *Enable Online Tile Fetch* + Siraj *allow fetch* + not denied by `camera_archive_allow_online_tile_fetch: false` | 2 s / 3 s timeouts, circuit breaker, per-tile lock, layer allow-list from Siraj, zoom ≤ 19 |

**Privacy note:** online location search discloses the typed place query and reverse geocoding discloses the selected coordinates to a third party; tile fetching discloses the areas users look at, through the server's IP. Run a privacy assessment before enabling any of these features.

## 4. Input handling and resource limits

- Coordinates are validated (finite, in range, ordered) before use. GeoJSON is parsed with `Decimal` and validated feature by feature.
- Tile coordinates, layer and variant names are allow-listed. Cache paths are built from validated parts, opened with `O_NOFOLLOW` and written atomically (`os.replace`). The lock directory refuses symlinks.
- Collections are capped: map payloads, list maps, choropleth inputs, bulk jobs, dataset size and features ([configuration.md §6](configuration.md#6-limits-built-into-the-api)). Tile endpoints are rate-limited per user.
- Vendored front-end libraries are pinned and listed with licences in `camera_archive_management/public/vendor/NOTICE.md`.

## 5. Operational hardening checklist

- [ ] HTTPS only (`bench setup lets-encrypt` or your proxy), HSTS at the proxy.
- [ ] `developer_mode`, `allow_tests` and `camera_archive_allow_demo_data` **absent** in production `site_config.json`.
- [ ] Protect database backups, exports, and site files as secret-bearing material: v2.2.0 stores Camera credentials in plain-text columns.
- [ ] Back up the Frappe `encryption_key` separately from database backups for other encrypted fields, and protect both ([operations.md §3](operations.md#3-backups-and-restore)). It no longer encrypts the migrated Camera credential columns.
- [ ] Give users the narrowest CAM role; every Camera reader can read credential values, so keep Camera read/export assigned only to authorized recipients and keep System Manager to administrators.
- [ ] Use API keys per integration user, never the Administrator's; rotate them.
- [ ] Keep the online geocoder and tile fetch off unless approved; set `camera_archive_allow_online_tile_fetch: false` as an emergency brake when needed.
- [ ] Enable offline browser storage only on managed devices.
- [ ] Apply Frappe and app updates promptly ([upgrading.md §4](upgrading.md#4-updating-within-2x)).
- [ ] Review the diagnostics bundle before sharing it, even though it is redacted ([operations.md §6](operations.md#6-diagnostics-bundle)).

## 6. Assurance

Each change runs through:

- **Semgrep** with Frappe's ruleset;
- **pip-audit**;
- Ruff, ESLint and Prettier;
- **permission tests** (`api/test_permissions.py`, per-role read/write/deny checks across endpoints);
- a guest-denial check on the live upgraded site;
- a fail-closed **secret scan** in the diagnostics collector.

## 7. Reporting a vulnerability

Please report suspected vulnerabilities privately, see [SECURITY.md](../SECURITY.md). Don't open a public issue with exploit details.
