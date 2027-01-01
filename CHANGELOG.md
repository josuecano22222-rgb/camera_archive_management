# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Several ports in the Camera Port field.** The Camera *Port Number* field now accepts one or more ports entered at once, separated by commas, spaces, or new lines. Every entry is checked (a whole number between 1 and 65535, no repeats, at most 32 ports), the saved value is normalized to a de-duplicated ascending list, and the map payload carries both the stored text and the parsed port list. Existing single-port records are normalized automatically by a migration.

### Fixed

- **A local basemap path pasted in full is read as the name it points at.** `private/cam_tiles/osm`, a path from the shell, a trailing slash — all name the same folder, and the settings form now saves them instead of refusing with "without a path". Each refusal says what is actually wrong: an empty field, a path where a name belongs, characters a name cannot hold (`my tiles`, `privé` — the message names the rule and an example), or a name that is not there, which now lists the folders and files that are. Until now all of them read the same sentence, which is why the message could not be acted on.

## [3.0.0] – 2026-12-26

### Breaking changes

- **Siraj Research `v2.14.0` is required.** Install it on the Bench and on each site before upgrading Camera Archive. Siraj owns geographic datasets, boundaries, gazetteers, Natural Earth data, geocoding, map providers, tile fetching and caches. Camera Archive no longer owns a geographic importer or tile cache.
- **Camera Area is retired.** The Camera form and maps use the existing Country → CAM Governorate → CAM City → CAM Street hierarchy. Existing area records, targets and permissions are archived privately; mapped City permissions and Camera records are preserved. Migration stops if an old permission cannot be mapped safely.

### Changed

- Hide redundant Camera fields, keep camera-specific field-of-view editing and photos, and use a single shared map picker with exact coordinate and reverse-lookup handling.
- Camera-only users can read Siraj geographic reference data through a narrow Camera-authorized facade; Siraj research records and administration are not exposed.
- Preserve legacy geographic records read-only and migrate their boundaries and gazetteer data to Siraj where possible. Existing Camera references are never overwritten; new geographic lookups use Siraj.
- Map basemaps honor Siraj’s configured layer, zoom limits and hybrid labels. Camera map popups and reports use City where applicable.
- Complete English and Arabic presentation for setup, camera and vehicle reference types, fixed map values and provenance, and Natural Earth labels and thematic metrics. Custom record names and descriptions remain unchanged.

### Upgrade

- Back up every site and its files, retain the original Frappe `encryption_key`, install Siraj `v2.14.0` on the Bench and site, then migrate Camera Archive. Rebuild assets and restart workers/web processes. Test on a copy first and resolve any migration error before retrying.

## [2.3.0] – 2026-12-23

### Added

- **Field of view of cameras.** A wedge, a full circle or a drawn polygon, with blind sectors and presets, edited on a map in the Camera form, in the new camera wizard and on the archive map. The old free text stays as *Field of View Notes*; where it held direction, width and range, the migration draws a view from it.
- **Coverage analysis:** views and their overlap on the map, *Who sees a point?* with reasons, coverage of an area with gaps in red, coverage targets, trying out a camera that does not exist, and the reports *Coverage Gap Report* and *Camera Data Quality*.
- **Faster entry:** camera wizard with warnings about duplicates, coordinates from pasted text, lens calculator, similar camera, CSV import of cameras and motion events with a check of each row, event sequences, and notes on a copy of a photo.
- **Investigation:** tracks, suggestions for the next camera, event search, comparison of cameras, *Camera Incident Case* with timeline, legal hold, print report and a ZIP bundle with SHA-256 checksums.
- **Legal hold on evidence.** While a case is on hold, its events cannot be cancelled and their files cannot be deleted, detached, moved or given other content. Held records cannot be merged into others, and what a held draft event says cannot be changed.
- A case report or bundle is refused when the user may not read one of its exhibits. The message names them, so an incomplete bundle never looks complete.
- **CAM Export Log** records each export of cameras, cases and map pictures.
- **Map without internet:** images from a folder or MBTiles file on the server, or a coordinate grid. Also saved views, camera groups, name labels, and pictures with legend, scale and north arrow.
- `.github/scripts/recovery_check.py` compares a restored site with the original, column by column and file by file, and then works with it. CI runs it on both databases.
- Identity card with QR code, and export of cameras as CSV, JSON or GeoJSON.
- Backup and restore steps for the local basemap folder, which `bench backup --with-files` leaves out. See [docs/operations.md §3](docs/operations.md#3-backups-and-restore).
- `.github/scripts/live_workflow_check.py` follows one camera on a running site, from the import of a boundary to a cancelled event.
- **PostgreSQL 15 to 18** as a second database, with the same functions and results as MariaDB. Frappe itself still calls its PostgreSQL support experimental. See [docs/databases.md](docs/databases.md).
- **A floating setup checklist** in the bottom-right corner of the workspace, with the onboarding's title, subtitle, progress bar and step count, the next step highlighted with **Start Step**, and controls to collapse, dismiss, skip all or hide it for a day. It reads the standard Module Onboarding records, honours **Enable Onboarding** and the role list, starts a step's guided tour from the step, and stays inside the site. The workspace no longer repeats the checklist inline; the component itself is reusable for another module (`frappe.cam_onboarding.start({onboarding, routes})`). See [docs/onboarding/README.md § The floating panel](camera_archive_management/docs/onboarding/README.md#the-floating-panel).
- **Guided tours** in the setup checklist. *Register a camera* and *Record a motion event* open with a Form Tour of the fields that decide whether the record can be trusted, and the archive map has a UI tour of its filters, basemap, tile-source badge, tools and counts. The checklist's *Review geographic settings* step now checks the saved active dataset instead of only opening the settings page, so it finishes by itself on a site that already has one, and the two pure-navigation steps no longer gate the checklist. The tours are standard records, start only from the checklist (the map tour once per user), and link to nothing.

### Changed

- Corrected Camera credential access: credential Data columns now use permission level 1, readable and writable only by System Managers. Permission-aware interfaces, maps, reports, Version history, and portable bundles omit restricted values for other users; bundles omit them for everyone.
- Recover legacy encrypted Camera secrets with the original Frappe `encryption_key`, fail closed on missing/decryption/conflict cases, verify before removing legacy `__Auth` entries, and redact existing Camera and retired Camera Credential Version diffs.
- Centralized Camera File organization using Frappe's native private File handling and logical per-Camera folders; portable Camera bundles now validate and transfer private attachments without embedding credentials.
- **Permissions:** CAM Geo Administrator, CAM Analyst and CAM Viewer can read every record type that their pages and reports show. The bulk location lookup needs read permission on the cameras, no longer write.
- **User Permissions** on a Camera Area or Geo Admin Area include the areas below it, and hide the motion events of all other cameras as well. Until now only the cameras themselves were hidden.
- **Dataset import** can be repeated with a new version of the file. It updates known boundaries by code, adds new ones, and leaves alone what a person has made or checked. The timeline of the dataset names what was left alone.
- **Photo folders** are named by Camera ID. Every Desk user can list folder names, and until now they showed the camera's IP address or email.
- An amended motion event keeps the camera details of the original event, unless its camera was changed.
- The rate limit for map tiles counts per user, as documented (Frappe 16.54 or newer).
- Vehicle Activity, Camera Activity and Area Security Overview count inside the database and cover every event of the period, no longer only the first 20,000.
- Database indexes for the time, camera and vehicle of motion events and for the account, area and status of cameras.

### Fixed

**Privacy and access**

- The list maps of cameras, motion events, boundaries, admin areas and places asked OpenStreetMap for images, and Esri and Stadia after a click in the layer menu. That told them which area was on screen. These maps and the location field now use the local basemap or a coordinate grid, and every map says which.
- An Analyst could change the exhibits of a held case through the REST address of the rows.
- The File list named files of events and cases outside the areas a user is limited to. Opening them was refused already.
- A Camera bundle could be downloaded without the *export* permission, which Operators do not have.

**Map and reports**

- The date filter of the map compared UTC with the time of the site. On a site three hours east of UTC, the movements of the latest three hours were missing.
- Above 2,000 events the map silently showed only the oldest ones, and above 500 cameras it left out the rest. It now shows the latest events and says when something is left out.
- Cancelled events were counted on the map, in the country overlay, in five reports and on the *Recorded Movements* card.
- The daily chart of the map used the days of the browser instead of those of the site.
- Camera Coverage counted cameras whose coordinates had been cleared as cameras with coordinates.
- After a failed tile request, every new request started the 20-second pause again, so a map in use could stay without tiles.
- Country names in the tooltip of the map are shown as text and no longer read as HTML.

**Photos and data**

- Cameras with an identical photo lost it on the map or could not be saved.
- Public uploads to a Camera were refused.
- Deleting any photo of a gallery made the first photo the main one.
- A camera that could not be saved undid the results of up to 250 others in a bulk location lookup, and `overwrite` kept an old boundary where nothing matched.
- Saving a camera or deleting any file on the site queried the folder of every camera.

**Simultaneous work**

- With MariaDB 11.6 or newer, about half of the events that several cameras sent at the same moment were refused with an error. These requests now wait for each other.
- Uploading a camera bundle while another one arrived could end as *Failed* on PostgreSQL. Bundles now take their number like events and vehicles, and a disturbed import is repeated.
- Two people adding the same new name in two spellings at the same moment could both be saved on PostgreSQL, where MariaDB refuses the second (23 of 25 pairs in a race). The checks now wait for each other, and the second name is refused as on MariaDB.
- The request hook sent its statement in maintenance mode too, where a read-only transaction cannot take it, and PostgreSQL then refused the rest of that request. It now sends nothing there.

**Installation and upgrade**

- An upgrade from 1.x stopped when cameras had two spellings of one place, such as "Zürich" and "Zurich".
- Asking for the cameras of an account in a place that does not exist listed all cameras without a place.
- Renaming a record to another spelling of a used name ended in a raw database error.
- Sites installed with 2.x did not have the unique keys for area, boundary and place codes.
- Sites upgraded from 1.x showed no charts on the workspace.
- A missing photo, or an edited source or license of the bundled country dataset, stopped `bench migrate`.
- Browsers could keep an old version of two of the app's files for a year.

### Upgrade notes

- **Read the runbook first.** Version 2.3.0 is additive — new DocTypes and standard records, no deletion of data — but it changes who can read Camera credentials and it labels the field of view of cameras. Work through [the v2.3.0 release runbook](docs/releases/v2.3.0-release-runbook.md) on a copy of the site before production.
- **`bench migrate` is required.** It creates the new tables, imports the three standard Form Tours and the 16-step Module Onboarding, and gives every camera a field of view where the old notes described one. Without it the setup checklist stays empty.
- **Check for duplicate codes before the update.** The migration stops if it finds any: [upgrading.md §4.4](docs/upgrading.md#44-from-220-or-older-check-for-duplicate-codes-first).
- **Tell people that figures can change.** Movements are lower where events were cancelled, higher where a report had stopped at 20,000 events, and complete for the latest hours.
- **Check who sees what if you use User Permissions.** People limited to an area now also see the areas below it and no longer see events of cameras elsewhere. A camera without an area stays visible to them unless *Apply Strict User Permissions* is on.
- Areas that have others below them can no longer be deleted.
- Sites that changed permissions in the Role Permission Manager keep their own version and do not get the new grants. Compare it with [configuration.md §2](docs/configuration.md#2-roles-and-permissions).

## [2.2.0] – 2026-12-14

### Added

- **Camera Accounts and Categories** as first-class records, with an account overview that groups independent cameras and filters/maps them by attributes.
- **Linked locality catalogs:** standard Country plus CAM Governorate → CAM City → CAM Street. Camera locality selection is dependent/validated; IDs use human-readable place names and add parent context only on collision.
- **Reference Catalogs navigation:** a Dock launcher to the sidebar with direct links to Camera Category, Camera Account, Country, CAM Governorate, CAM City and CAM Street; these links are also present in the relevant domain sidebars.
- **Camera location search:** a local-first gazetteer/admin-area picker and an opt-in Nominatim search fallback, alongside the existing map and coordinate inputs.

### Changed

- **Camera credential access model:** username, password and secondary-secret are now plain-text Data fields at permission level 0. They are readable by every user with Camera read access and exportable by users with Camera export permission. The separate profile metadata remains restricted. This is a deliberate security-model change; see the upgrade notes below and [Security](docs/security.md).
- Existing encrypted Camera credential values are decrypted during migration into the Data columns, then their old Camera `__Auth` entries are removed. The original `encryption_key` must be available until the migration completes.
- Online geocoder search and reverse results now honor the configured cache duration, bounded to 1–365 days.

### Fixed

- Dock and Sidebar discovery, migration and runtime resolution are covered by integration tests; the v15-to-v16 upgrade job now checks the catalog Dock/Sidebar records after migration.

### Upgrade notes

- **From 2.1.x:** this is a Frappe v16 minor update with schema and data migrations. Back up database, public/private files, and `site_config.json`; retain the old `encryption_key` for decrypting existing values; rehearse on a staging clone. Camera credential values become plaintext and available to all Camera readers, so review role assignments and export rights first. A code-only rollback is not safe after migration: restore the full pre-upgrade backup and the prior code/key together. See [the v2.2.0 release runbook](docs/releases/v2.2.0-release-runbook.md).
- **From 1.x on Frappe v15:** follow the side-by-side v15→v16 instructions in [upgrading.md](docs/upgrading.md#2-upgrade-a-frappe-v15-site-1x-to-2x), then read the v2.2.0 runbook before cutover.

## [2.1.0] – 2026-12-13

### Added

- **Comprehensive reports suite (11 reports, all Frappe report methods)**:
  - *Script Reports*: Camera Coverage, Camera Fleet Summary, Camera Activity Report, Vehicle Movement Timeline, Vehicle Activity Report, Unidentified Movement Report, Area Security Overview, Geo Location Quality (filters, report summaries, charts, and prepared-report support for event-heavy reports).
  - *Query Report*: Motion Event Log (SQL-backed, filterable event log).
  - *Report Builder*: Camera Master List, Motion Events Register (user-customizable list reports).
- **Dedicated Reports and Settings dock sections** (v16 Dock + Sidebar) with grouped report navigation (Camera & Fleet / Movement & Vehicles / Geographic & Area) and a dedicated Reference Data settings sidebar.
- **"Cameras Needing Attention" number card** (Inactive or Maintenance) for at-a-glance fleet health on the workspace.
- **Live count badges** on core DocType shortcuts (Camera, Motion Event, CAM Vehicle) via v16 `stats_filter`.
- **Geographic Camera Management** as a dedicated v16 unit (Dock entry + Sidebar + Workspace) for the map, geo datasets/boundaries/gazetteer, CAM Geo Settings, and Geo Location Quality — separated from the operational Camera Archive unit.

### Changed

- **Workspace redesigned for Frappe v16**: curated quick actions, a balanced six-card operational pulse, a clearer trends layout (daily movements full-width), live quick lists (recent motion events and cameras needing attention), and focused domain cards that group child-table records with their parent domains.
- **Existing Script Reports enhanced** (Camera Coverage, Vehicle Movement Timeline, Geo Location Quality) with richer filters, KPI summaries, charts, and corrected field mapping.
- Workspace/sidebar Arabic translations updated; stale workspace references in user-facing docs cleaned up to match the current layout.

### Fixed

- **Reports/Settings dock icons** now use valid Frappe v16 icons (prevents plain/missing dock icons).
- Vehicle Movement Timeline keeps permission-aware/batched file-visibility lookup while adding timeline summaries and filters.

## [2.0.0] – 2026-12-04

**Frappe v16 release.** This version runs on Frappe Framework v16 only. Frappe v15 sites stay on `v1.1.0` until they upgrade the framework; see [docs/upgrading.md §2](docs/upgrading.md#2-upgrade-a-frappe-v15-site-1x-to-2x).

### Breaking

- Requires **Frappe v16** (`>=16,<17`; tested on `v16.62.2` and `v16.63.1`), **Python 3.14** and **Node.js 24**. MariaDB 10.6–11.8, as supported by Frappe v16.
- The desk lives under **`/desk`** (app home `/desk/camera-archive-management`). Frappe v16 redirects old `/app/...` links, but update saved bookmarks and integrations.
- Internal use of APIs that Frappe deprecates for v17 (`FrappeTestCase`, `frappe.cache()`, `limit_page_length`) was replaced. This doesn't affect sites, but forks with their own tests should do the same.

### Added

- **Grouped module sidebar** (v16 `Sidebar`). Top entries: Home, Map, Camera, Motion Event and CAM Vehicle. Groups: *Map & Geographic Data*, *Reports* and *Setup*. CAM Geo Settings sits at the bottom. Items are filtered per user and translated (en/ar).
- **Dock entry** *Camera Archive* in the v16 desk rail.
- **Apps-screen tile**, shown to users who can read any of Camera, Motion Event, CAM Vehicle or Geo Dataset.
- **Geo Boundary centroids**: computed on save (a point inside the largest polygon) and backfilled for existing rows by an idempotent patch. As a result, the Geo Boundary list **Map** view shows markers.
- **List map cap**: list map views return at most 5000 markers and report `truncated` / `skipped`; the UI shows an alert.
- **Siraj-Research companion fallback**: a missing, broken or incompatible Siraj install is treated as absent and logged, and the map keeps working. `api.tiles.companion_status()` reports its state without exposing settings.
- **Diagnostics bundle** `collect_diagnostics.sh`: sanitized, checksummed, with a fail-closed secret scan.
- **In-desk "What's new"** notes (`change_log/v2/`).
- **Documentation set**: from-scratch [installation](docs/installation.md), [upgrading](docs/upgrading.md), [configuration](docs/configuration.md), [user guide](docs/user-guide.md), [operations](docs/operations.md), [architecture](docs/architecture.md), [API reference](docs/api-reference.md), [security](docs/security.md), [development](docs/development.md), plus English onboarding pages next to the Arabic ones.
- **Release consistency tests** (`test_release.py`): version, change-log note, changelog/README, and every relative Markdown link and anchor.

### Changed

- **Native v16 MapView**: the Camera, Motion Event and Geo Boundary list map views were adapted to v16's rewritten map view (`get_coords_method` adapters).
- **Query builder**: aggregate queries use v16's function syntax, and every list query has an explicit, deterministic `order_by` and `limit`.
- **File lookups** for dataset sources resolve exactly one *private* File (attached to the dataset first). Public files are never used.
- **HTTP methods**: `map.get_custom_map_coords` now declares `GET, POST` explicitly, like every other endpoint. The HTTP behaviour is unchanged.
- **Translations**: all server-side user-facing messages are wrapped in `_()`; the Arabic catalogue is complete, with placeholders checked by tests.
- **CI** ran the full suite on `v16.62.2`, `version-16`, and `version-16` + Siraj-Research `v2.9.6` at this historical release. The current 3.0 integration pins `v2.14.0`. A **v15 → v16 upgrade** job adds live worker, scheduler, REST and browser (en + ar) checks.

### Fixed

- Workspace charts rendered empty because blocks referenced chart record names instead of row labels (also present on v15).
- Duplicate DocPerm rows, which v16 rejects, were removed.
- `remove_archive_doctypes` read legacy Motion Event defaults by iterating dict keys instead of values.
- Motion events dropped linked peer cameras from the nearby-camera list, and could raise `UnboundLocalError` when a camera had no links.
- The Vehicle Movement Timeline had two columns labelled "Vehicle"; the image column is now "Vehicle Image".
- A throttled-logging bug dropped the first Siraj failure on hosts up for less than five minutes.

### Upgrade notes

- **From 1.1.0 on Frappe v15:** follow the side-by-side procedure in [docs/upgrading.md §2](docs/upgrading.md#2-upgrade-a-frappe-v15-site-1x-to-2x). Copy the site's `encryption_key`, or stored camera passwords cannot be decrypted. Patches run automatically. In the CI upgrade (v15 demo data → v16), row counts were identical across all 13 DocTypes and an encrypted v15 credential decrypted on v16.
- **From the pre-release v16 branch** `arena/f866aff8-camera-archive-management`: fast-forward to `main` ([docs/upgrading.md §3](docs/upgrading.md#3-move-from-the-pre-release-branch-to-main)).
- **From 1.0.0:** read the 1.1.0 runbook first. The archive retirement and credential merge are destructive.

### Known issues

- Not yet exercised: a migrate of a **real production backup** (CI uses synthetic demo data), Leaflet.Draw drawing interactions, imports of real large datasets, human visual review and native-speaker review of the Arabic text. Rehearse on staging first.
- CAM Geo Settings **Ambiguity Threshold (m)** is stored but not applied by the resolver.
- There is no desk button for bulk camera location resolution yet; use the API ([user guide §3](docs/user-guide.md#3-cameras)).
- GitHub Actions shows a Node.js 20 deprecation notice for some third-party actions; it does not affect results.
- Full list: [docs/migration/v16/V16_KNOWN_ISSUES.md](docs/migration/v16/V16_KNOWN_ISSUES.md).

## [1.1.0] – 2026-11-27

Last release for **Frappe v15**.

- **Archive retirement and credential merge** (destructive, fail-closed patches): `Archive Asset`, `Archive Ingest Batch`, `Archive Settings` and the `Archive Integrity` report removed, including their tables. `Camera Credential` was merged into `Camera` as permlevel-1, System Manager–only fields. See [releases/v1.0.0-release-runbook.md](docs/releases/v1.0.0-release-runbook.md).
- **Natural Earth Vector geography**: 18 SHA-256-pinned public-domain layers, country profiles and choropleths, all self-hosted ([docs/natural-earth-vector.md](docs/natural-earth-vector.md)).
- **Complete Arabic/English localisation**, with an RTL-correct map.
- **Cache-busted** geography assets.
- Runbook: [docs/releases/v1.1.0-release-runbook.md](docs/releases/v1.1.0-release-runbook.md).

## [1.0.0] – 2026-11-23

First release on Frappe v15:

- the camera registry with image galleries;
- motion events with nearby-camera context;
- vehicle registers;
- the Camera Archive Map with offline snapshots;
- local-first geographic lookup with imported GeoJSON datasets;
- opt-in Siraj tile cache integration;
- the opt-in synthetic demo scenario.

[Unreleased]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v3.0.0...HEAD
[3.0.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v2.3.0...v3.0.0
[2.3.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/josuecano22222-rgb/camera_archive_management/releases/tag/v1.0.0
