# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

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

**Frappe v16 release.** This version runs on Frappe Framework v16 only. Frappe v15 sites stay on `v1.1.0` until they upgrade the framework; see [docs/upgrading.md §2](docs/upgrading.md#2-upgrade-a-frappe-v15-site-1x-to-200).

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
- **CI** now runs the full suite on `v16.62.2`, `version-16`, and `version-16` + Siraj-Research `v2.9.6`. A **v15 → v16 upgrade** job adds live worker, scheduler, REST and browser (en + ar) checks.

### Fixed

- Workspace charts rendered empty because blocks referenced chart record names instead of row labels (also present on v15).
- Duplicate DocPerm rows, which v16 rejects, were removed.
- `remove_archive_doctypes` read legacy Motion Event defaults by iterating dict keys instead of values.
- Motion events dropped linked peer cameras from the nearby-camera list, and could raise `UnboundLocalError` when a camera had no links.
- The Vehicle Movement Timeline had two columns labelled "Vehicle"; the image column is now "Vehicle Image".
- A throttled-logging bug dropped the first Siraj failure on hosts up for less than five minutes.

### Upgrade notes

- **From 1.1.0 on Frappe v15:** follow the side-by-side procedure in [docs/upgrading.md §2](docs/upgrading.md#2-upgrade-a-frappe-v15-site-1x-to-200). Copy the site's `encryption_key`, or stored camera passwords cannot be decrypted. Patches run automatically. In the CI upgrade (v15 demo data → v16), row counts were identical across all 13 DocTypes and an encrypted v15 credential decrypted on v16.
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

[Unreleased]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/josuecano22222-rgb/camera_archive_management/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/josuecano22222-rgb/camera_archive_management/releases/tag/v1.0.0
