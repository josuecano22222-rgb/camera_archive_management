# Camera Archive Management — audit work log (in progress)

**Authorization:** the user has explicitly authorized implementation fixes, configuration/documentation changes, tests, integration, versioning, commits, tags, and release publication once necessary work is thoroughly verified. Do not request approval again; do not skip verification or claim unobserved results.

**Repository state at this checkpoint:** branch `arena/592c6a0c-camera-archive-management`, latest known committed HEAD `84ad48c5f9b19312adad41b381d304bc0fc49668`; substantial audit fixes are currently uncommitted. Audit coverage remains incomplete. This work log is not a final audit report and does not assert that all tracked files, functions, or integrations have been reviewed.

## Implementation progress — 2026-12-14

The following audit fixes are implemented in the working tree but remain uncommitted and are not release-verified:

- **Superseded by the user's latest explicit design direction:** Camera username, password and secondary-secret now use ordinary Data fields at permission level 1 (System Manager only). The site key is retained and used only to recover legacy encrypted values before deleting their `__Auth` rows; new values are plaintext in the database and backups. Map/report/bundle payloads must omit values, while permission-aware Desk/REST/export paths must enforce field-level access. This is an intentional no-encryption-at-rest tradeoff, not a claim of encrypted storage.
- Camera attachment work is in progress: native private File links, logical per-Camera folders, non-destructive gallery removal, Frappe File lifecycle cleanup, and Camera bundle API code/tests are being added. The supported physical layout remains Frappe's flat files roots; only logical File folders provide organization.
- The Reference Catalogs sidebar target now has a standard Desk Page with six launchers; Dashboard Chart fixtures have an idempotent additive repair hook. Browser smoke now checks rendered SVGs and catalog launchers.
- Vehicle Movement Timeline now uses permission-aware list queries for events/vehicles/types; Motion Event Log is a Script Report using `frappe.get_list`, with tests/contracts added.
- Reports that retain fixed row ceilings query one extra row and expose orange partial-results summary indicators when truncated. Area filtering in movement reports is pushed into snapshot-area query filters. Camera/Vehicle Activity membership logic now filters empty metadata matches instead of treating them as unrestricted.
- Release docs/runbook draft v2.2.1 is present and old upgrade anchors were reconciled. This is release preparation only; package version/changelog still need an appropriate final coordinated bump after gates pass.
- Latest request changed the storage target to plaintext. Camera schema, migration ordering, merge conflict checks, and test expectations were edited accordingly. A new post-merge credential migration handles previously encrypted values. This migration chain has not run and still requires careful integration review.
- New attachment code centralizes native File policy, per-Camera logical folders, private conversion, stale reference cleanup, and ZIP bundle import/export. Frappe-native upload paths feed the File hook; bundle import/export omits credential fields. Camera Version diffs now suppress credential/profile values and the migration redacts those values from historical Camera versions. These changes and tests are unverified; standard Frappe Data Importer behavior and hook ordering still need integration validation.

**Verification in this turn:** the framework-independent batch passed 89 tests across workspace, release, DocType metadata, v16 static compatibility, and geo suites after fixing two Arabic-translation omissions that the static compatibility test exposed. The earlier 57-test batch had 55 passes and two release-link failures; the repaired release suite passed. `git diff --check`, `compileall`, AST parsing (142 Python files), 68 JSON parses, both 2-column translation CSV validations, and `ruff check .` passed. Ruff 0.17.7 was installed only in `/tmp/ruff-check` after the system Python correctly rejected a global pip install. Targeted report, Dashboard Chart, credential, and migration integration tests could not import because local Python has no `frappe` module; do not count these as passing. Frappe v16 source inspection confirmed DataExporter queries through `frappe.get_list(fields=["*"])` and its query layer strips fields above the user's permission level; an integration regression test was added but remains unrun. No push, commit, tag, or release has occurred.

## Inventory and verification limits

- `git ls-files`: 346 tracked files at inventory time: 139 Python files and 67 JSON files. The application subtree contained 61 JSON files by `find` (includes generated metadata not necessarily tracked).
- A repository Python AST pass parsed 139 Python files and counted 616 function/method definitions and 78 classes. It reported no async function definitions. This is an inventory count, not evidence that each definition has been reviewed.
- A prior `find` count of 382 included generated/cache items and is not used as the tracked-file denominator.
- Local `python -m unittest discover -v` is not a valid full-suite result here: Frappe is absent. It reported 127 tests and import failures in 21 Frappe-dependent modules (`ModuleNotFoundError: frappe`). Frappe-aware CI is the appropriate runtime verification environment.
- A focused local run of the framework-independent geometry, Natural Earth, and tile-cache suites passed: 42 tests total. Python AST parsing and `compileall` passed for 136 application Python files. This does not replace Frappe bench integration tests.
- CI run `49322950097` completed **failure**: all three v16 server-test jobs passed (standard v16, pinned 16.62.2, and v16 with `siraj_research`); upgrade migration/schema checks, asset build, REST/worker/scheduler checks all passed; Chromium browser smoke failed in English with two checks (charts and Reference Catalogs route). Arabic smoke passed. Linter and vulnerable-dependency scan passed. The workflow log download returned EOF, but check-run annotations provide the test outcome and route errors. CI results are evidence of observed failures, not proof that the audit is complete.
- At the initial audit checkpoint, no application source code had been changed; implementation is now authorized and the uncommitted fixes are summarized above. The environment limitation on Frappe runtime tests remains.

## Evidence reviewed in this checkpoint

The following were read or inspected, but some review was selective rather than exhaustive:

- `camera_archive_management/api/accounts.py` (entire file)
- `camera_archive_management/api/spatial.py` (entire file)
- `camera_archive_management/api/natural_earth.py` (entire file)
- `camera_archive_management/api/tiles.py` (entire file; first and last portions separately)
- `camera_archive_management/api/map.py` (lines 1–450 and 430–689; full file has 689 lines)
- `camera_archive_management/jobs/geo.py` (entire file)
- `camera_archive_management/geo/tile_cache.py` (read through line 498; check entire tail/remaining lines against repository length)
- `camera_archive_management/geo/online.py`, `geo/files.py`, `geo/geometry.py` (entire files)
- `camera_archive_management/setup/seed.py`, `setup/dashboard.py`, `setup/demo_data.py` (entire files), `setup/storage.py` (entire file), `jobs/dispatch.py`, `tasks/reconcile.py`, `hooks.py`
- `patches.txt`, plus targeted migration patches: `assert_doctype_namespace.py`, `ensure_child_table_columns.py`, `ensure_unique_keys.py`, `rename_camera_location_ids.py`, `migrate_camera_location_catalogs.py`, `plaintext_camera_credentials.py`, `merge_camera_credentials.py`, `migrate_camera_photo_gallery.py`, `remove_archive_doctypes.py`, `normalize_camera_geolocation.py`, `backfill_geo_boundary_centroids.py`, `rename_geo_settings.py`, `rename_vehicle_camera.py`
- targeted Python and JSON DocTypes for Camera, Motion Event, Camera Account, CAM City/Governorate/Street, CAM Vehicle, Vehicle Type, Geo Dataset, Geo Gazetteer Place, Geo Admin Area, Geo Boundary, and CAM Geo Settings; review is incomplete across schemas and form scripts
- all Script Report Python implementations under `camera_archive_management/camera_archive_management/report/` (area security, camera activity/coverage/fleet, geo quality, unidentified movement, vehicle activity/timeline); all report `.js` filter declarations; report JSON role/SQL inspection was targeted, not a full semantic review of every report record
- Workspace JSON and `test_workspace.py`; Frappe v16 Workspace `Block.make()` / Chart render and `SingleWidgetGroup` source; CI browser-smoke annotations for run `49322950097`
- `camera_archive_management/doctype/camera/camera.js`, `camera_list.js`, and `camera_account/camera_account.js` (entire files)
- selected schema permission and field metadata, plus repository-wide JavaScript sink/API pattern scan
- Frappe v16 `frappe/core/doctype/data_export/exporter.py` and `frappe/model/db_query.py`: DataExporter fetches with `frappe.get_list(fields=["*"])`; the query layer applies `get_permitted_fields` before SQL selection, supporting field-level exclusion from export values
- Frappe v16 `frappe/utils/password.py` and `frappe/model/document.py`: verified `set_encrypted_password(doctype, name, pwd, fieldname)` argument order, encrypted `__Auth` lookup, Password-field masking during save, and `get_password` behavior

## Preliminary issue register (needs final cross-check and severity confirmation)

The finding descriptions below record the defects/risks at the pre-fix audit baseline. Current working-tree remediation and its verification state are summarized in “Implementation progress” above; findings with code edits are not marked resolved until their Frappe v16 integration and browser/upgrade gates pass.

### SEC-01 — Camera device secrets are ordinary read-level fields

- **Status:** Confirmed design/defect in shipped metadata; assess operational severity and document as a finding in final report.
- **Severity candidate:** High (credential confidentiality); final rating depends on intended threat model and supported deployment assumptions.
- **Evidence:** `camera_archive_management/camera_archive_management/doctype/camera/camera.json:384-395` declares `password` and `secondary_secret` as ordinary `Data` fields (no elevated `permlevel`). Their own descriptions explicitly say they are plain-text and readable/exportable by Camera readers/exporters. `camera.json:525-575` grants Camera `read` to CAM Viewer, CAM Operator, CAM Analyst, CAM Archive Manager, and System Manager; CAM Viewer and CAM Analyst also have `export: 1`. Only `credential_label`, `credentials_active`, `last_rotated_at`, and `credential_notes` are assigned `permlevel: 1`; `camera.json:577-581` grants level 1 read/write only to System Manager.
- **Root cause:** Secrets were modeled as ordinary `Data` fields at permission level 0 while broad application roles have Camera read permission; `Data` does not provide encryption-at-rest or secret field isolation. The corresponding migration `patches/v1_0/plaintext_camera_credentials.py` intentionally decrypts old `__Auth` entries into those columns and deletes the old credential rows, so this is not just a UI-only exposure.
- **Implications:** Any account with Camera read access can retrieve usernames/passwords/API keys through normal document read APIs, and export-capable roles can export them. Compromise or misuse of a low-privilege viewer/analyst account can therefore expose camera-control credentials beyond the System Manager boundary. Hiding the form section or omitting secrets from map payloads does not prevent REST/export access.
- **Original audit recommendation (superseded):** The audit initially recommended encrypted storage. The user later explicitly required plaintext fields with restricted access; current implementation follows that choice, applies permission-level restrictions and excludes values from broad map/report/bundle projections. This reduces application-level disclosure but does not provide encryption at rest; protect database backups and database access accordingly.
- **Classification:** Confirmed shipped exposure. No exploit test was run against a live Frappe site in this environment.

### SEC-03 — Vehicle Movement Timeline bypasses record-level permission filters

- **Status:** Confirmed permission-bypass query pattern; exact real-world impact depends on whether the site uses Frappe User Permissions/custom query conditions for these DocTypes.
- **Severity candidate:** Medium.
- **Evidence:** `camera_archive_management/report/vehicle_movement_timeline/vehicle_movement_timeline.py:73-95` loads up to 5,000 `Motion Event` rows with `frappe.get_all` and returns camera/vehicle identity, exact coordinates, address snapshots, and timestamps. Lines 101-109 and 115-123 likewise load `CAM Vehicle` and `Vehicle Type` with `frappe.get_all`; `has_permission("CAM Vehicle", "read")` and `has_permission("Vehicle Type", "read")` at lines 99 and 113 check only DocType-level read, not per-record filters. All other report Python modules in this repository use `frappe.get_list` for business DocTypes (confirmed by a repository report-directory scan). The report is available to CAM Viewer, CAM Analyst, CAM Archive Manager, CAM Geo Administrator, and System Manager (`vehicle_movement_timeline.json`).
- **Root cause:** The report uses permission-bypassing `get_all` for user-owned business rows rather than applying Frappe's permission-aware list query, and the coarse DocType permission check does not reproduce User Permission or custom query conditions.
- **Implications:** On sites that scope cameras, events, or vehicles with User Permissions/custom query conditions, a user who may run the report can receive rows and associated surveillance location/history outside their permitted record subset. Even if the report role is authorized broadly, the current implementation does not honor finer-grained record restrictions.
- **Recommendation:** Use `frappe.get_list` (or explicitly apply the same permission query conditions) for report events, vehicles, and vehicle types; add integration tests with a user permission limiting the user's visible cameras/vehicles and assert excluded records and their counts/metadata do not appear.
- **Classification:** Confirmed permission bypass in implementation; exposure is conditional on record-level restrictions being configured.

### SEC-04 — Motion Event Log Query Report does not apply record-level permission filters

- **Status:** Confirmed permission-bypass query pattern; impact is conditional on sites using Frappe User Permissions/custom row filters.
- **Severity candidate:** Medium.
- **Evidence:** `camera_archive_management/camera_archive_management/report/motion_event_log/motion_event_log.json` defines a Query Report whose SQL selects Motion Event name, timestamp, camera, vehicle, address, latitude, longitude, and importance directly from `tabMotion Event`; its `WHERE` clause applies docstatus and user-supplied date/camera/vehicle/motion-type filters but no permission-query/User Permission predicate. Report role restrictions include CAM Viewer, CAM Analyst, CAM Archive Manager, CAM Geo Administrator, and System Manager. Frappe v16 `frappe.core.doctype.report.report.Report.execute_query_report` calls `frappe.db.sql(self.query, filters)` after checking that the user may run/report on the DocType; this does not append record-level permission conditions to the custom SQL.
- **Root cause:** The report executes direct SQL, which bypasses `frappe.get_list` row filtering. Its report-role gate proves only report/DocType-level access, not that each returned Camera/Motion Event row is within the caller's User Permission scope.
- **Implications:** Users constrained to particular cameras/events can receive other event histories and exact location/address data through the report.
- **Recommendation:** Replace the raw Query Report with a Script Report using `frappe.get_list`, or explicitly and correctly apply the same permission query conditions and linked-record constraints as Frappe. Add integration tests with a user permission limiting Motion Event/Camera records.
- **Classification:** Confirmed permission bypass; exposure depends on site row-level permission configuration.

### DATA-01 — Report hard caps and post-query filters silently undercount activity

- **Status:** Confirmed correctness defect when source populations exceed the fixed result caps.
- **Severity candidate:** Medium for operational/reporting accuracy; impact depends on event volume and selected filters.
- **Evidence:** `report/vehicle_movement_timeline/vehicle_movement_timeline.py:73-96` orders Motion Events newest-first, fetches at most 5,000, then applies `camera_area` in Python using `camera_area_snapshot`; totals/charts are calculated from this partial set with no truncation flag, warning, or pagination. `report/unidentified_movement_report/unidentified_movement_report.py:27-52` likewise fetches at most 10,000 unidentified events and applies its camera-area filter after the cap. `report/camera_activity_report/camera_activity_report.py:25-30` caps Motion Events at 20,000 before aggregating and exposes no partial-result indicator; `report/area_security_overview/area_security_overview.py:93-103` caps at 20,000 before area-based aggregation/filtering. Several reports also cap metadata sets at 10,000 (see lines 18-24, 46-51 of area security and 42-56 of camera activity). For the two post-filtered reports, matching older events can be omitted merely because newer events from other areas filled the initial cap; the summary and chart are then understated without signaling incompleteness.
- **Root cause:** Fixed limits are treated as complete result sets, and area filtering/aggregation occurs after a global capped query instead of in the database; no partial-result contract is exposed.
- **Recommendation:** Push all supported filters (including snapshot-area filters) into the database query before applying limits. Use pagination or explicit truncation/partial-result metadata where complete aggregation is required. Add regression tests with >cap mixed-area events and verify the filtered area's older records are counted or the response signals truncation.
- **Classification:** Confirmed defect when caps are exceeded; production incidence depends on deployment volume.

### DATA-02 — Camera/Vehicle Activity reports ignore filters when their metadata lookup is empty

- **Status:** Confirmed filter-semantics defect in both Script Reports; not runtime-reproduced because local Frappe is unavailable.
- **Severity candidate:** Medium (reports can show activity outside requested status/area/type criteria and mislead operational decisions).
- **Evidence:** `report/camera_activity_report/camera_activity_report.py:42-56` selects Camera records using `camera_area` and `status`; it then builds `allowed` from those records (line 58). During event aggregation, lines 82-85 reject a camera only under `if not cam or (allowed and cam not in allowed)`. When the filters return no cameras, `allowed` is empty and all permission-visible events from the date/camera event query pass despite the area/status filter. Likewise, `report/vehicle_activity_report/vehicle_activity_report.py:23-30` selects vehicles by `vehicle`, `vehicle_type`, and `status`; lines 31-48 query events with only date and optional exact vehicle; lines 74-76 apply `if not vid or (allowed and vid not in allowed)`. When `vehicle_type` or `status` produces no matching vehicles, the empty-set condition allows unrelated linked vehicle events into output rows. In both cases the report synthesizes fallback rows for IDs whose metadata did not match (`camera_activity_report.py:86-104`; `vehicle_activity_report.py:78-98`).
- **Root cause:** The membership predicate treats an empty allowed set as “do not restrict,” conflating “no metadata filters supplied” with “filters supplied but matched no records.”
- **Implications:** An impossible area/status or vehicle type/status selection can return event rows instead of an empty report. The event list still goes through `frappe.get_list`, so this finding is about filter correctness, not an independent `get_all` permission bypass; however, synthetic rows may disclose identifiers/address snapshots already present in the event query to a report user whose metadata filter should have excluded them.
- **Recommendation:** Apply the metadata predicates directly to the event query where possible, or distinguish whether a restrictive filter was supplied and return no matching events when its allowed set is empty. Add report tests for nonmatching camera-area/status and vehicle-type/status combinations, verifying empty rows and summaries.
- **Classification:** Confirmed logic defect; test coverage missing.

### APP-01 — Reference Catalogs dock route resolves to a missing Desk page

- **Status:** Confirmed navigation failure observed by CI.
- **Severity candidate:** Medium (an advertised navigation entry cannot be opened).
- **Evidence:** CI run `49322950097`, upgrade job `151770961020`, annotation “Browser smoke failures”: it discovered the shell route `camera-reference-catalogs`, navigated to `/desk/camera-reference-catalogs`, then timed out waiting for the Reference Catalogs sidebar; the same run recorded HTTP 404 for `/api/method/frappe.desk.desk_page.getpage?name=camera-reference-catalogs`. Frappe v16 `frappe/desk/desk_page.py:get()` resolves that name with `frappe.get_doc("Page", name)`, so a Sidebar record alone cannot satisfy this request. Repository metadata contains `camera_archive_management/sidebar/camera_reference_catalogs/camera_reference_catalogs.json` and a Dock item, but the tracked `camera_archive_management/camera_archive_management/workspace/` inventory contains only the main `Camera Archive Management` workspace; there is no matching Workspace, Desk Page, or page JSON for `Camera Reference Catalogs` / `camera-reference-catalogs`.
- **Root cause:** Navigation is registered as a Sidebar shell route, but the corresponding route content record required by Desk's `getpage` request is absent.
- **Implications:** Users can reach the advertised Reference Catalogs entry but the destination returns 404, so the catalog navigation feature is not usable through that route.
- **Recommendation:** Add and permission-test a matching Workspace/Desk Page shell with the expected shortcut links, or change the Dock/sidebar entry to a route that resolves to an existing page. Keep the browser smoke as an end-to-end regression check.
- **Classification:** Confirmed user-visible defect from CI.

### APP-02 — Workspace chart blocks are absent at runtime on the migrated v16 site

- **Status:** Confirmed CI-observed rendering failure; exact cause is not yet isolated.
- **Severity candidate:** Medium (loss of the advertised dashboard insight widgets).
- **Evidence:** CI run `49322950097` annotation “Browser smoke results” reported 5 Number Cards but `charts: 0`, `chart_svgs: 0`; the smoke check failed with “expected 5 chart blocks, rendered 0.” The shipped Workspace JSON contains five `type: chart` blocks and five chart child rows; the standard fixture contains five Dashboard Charts; pure `test_workspace.py` asserts the chart labels and references resolve. Frappe v16's `Chart.render()` returns an empty wrapper when `Block.make("chart", chart_name)` finds no matching runtime chart item; `Block.make()` resolves against `page_data.charts.items` by translated row label. Frappe's `SingleWidgetGroup` applies the `.widget-charts` class, confirming that the browser selector corresponds to the v16 implementation.
- **Root cause:** Unisolated. Static workspace references are consistent, but the migrated runtime page data/render path did not produce chart widgets. Possible mismatch or missing runtime Dashboard Chart data/labels needs bench inspection.
- **Implications:** After a v15→v16 migration, chart widgets promised by the main workspace are absent even though cards and other content render. Server-test jobs and migration checks passed, so this integration/render path is not covered by current tests.
- **Recommendation:** Inspect runtime `frappe.boot`/workspace `page_data.charts.items`, Dashboard Chart records, and translated labels on the CI site; fix whichever record/import/render contract is missing. Add a Frappe/browser regression asserting all five chart widgets and SVGs appear on a clean install and v15→v16 upgrade.
- **Classification:** Confirmed CI failure; implementation root cause is unknown pending reproduction.

### SEC-02 — Spatial API access policy differs from underlying Geo DocType roles

- **Status:** Risk / policy ambiguity, not yet confirmed as a defect: endpoint policy may intentionally expose a small lookup projection to Camera readers, although it bypasses the narrower direct DocType grants.
- **Severity candidate:** Low to Medium if active datasets can contain sensitive/non-public location records.
- **Evidence:** `api/spatial.py:31-48` authorizes `search_locations` only with Camera read, then fetches `Geo Gazetteer Place` via `frappe.get_all`; lines 64-85 do the same for `Geo Admin Area`. The Geo Gazetteer Place and Geo Admin Area schemas grant read only to CAM Geo Administrator, CAM Viewer, CAM Analyst, and System Manager; neither CAM Operator nor CAM Archive Manager is granted read. Both CAM Operator and CAM Archive Manager do have Camera read. The API returns matching place/admin-area labels and exact coordinates. `api/spatial.py:89-116` → `geo/resolver.py` additionally uses query-builder / `frappe.get_all` to return boundary, hierarchy, and nearest-place data after checking Geo Dataset read, while those underlying Geo records have narrower direct DocType role grants.
- **Root cause / implication:** API endpoint-level Camera/Geo Dataset authorization and lower-level DocType role grants do not align. `frappe.get_all` bypasses the latter, but the endpoint may intentionally define a broader, constrained lookup policy; product/data-owner intent is unknown. The data may be general reference data or may contain private imported details.
- **Recommendation:** Document the intended policy and make role grants/endpoint checks consistent. If only Geo readers should view these datasets, require the relevant permission and add tests for Camera-only roles; if Camera readers are intentionally authorized, grant/document that scope explicitly and ensure imported datasets are safe to expose to those roles.
- **Classification:** Risk / assumption; no live endpoint test with role-isolated users was possible locally.

### PERF-01 — Account-camera overview has no result cap or pagination

- **Status:** Candidate risk; needs workload assumptions and interaction review before final inclusion.
- **Evidence:** `camera_archive_management/api/accounts.py:129-135` calls `frappe.get_list("Camera", ..., limit=0)` and returns every matching camera for the account; the client then retains the full response and renders all rows/markers (`camera_account.js`).
- **Potential impact:** Large accounts can trigger unbounded database result transfer, browser memory use, DOM creation, and map marker work. Do not call this a confirmed production defect without expected deployment cardinalities.
- **Recommendation:** Consider bounded pagination/virtualization and clustering, ideally coordinated with filters and server-side search.

## Open work / outstanding coverage

1. Reconcile complete tracked inventory (including non-Python/JSON assets) with the audit coverage ledger and inspect every in-scope source/config/doc type; current file/function counts are not complete coverage evidence.
2. Complete review of `api/map.py`, `api/tiles.py`, `geo/tile_cache.py`, map/report/report scripts, all DocType lifecycle handlers and all schema role/field permission records.
3. Trace security-sensitive workflows end-to-end: credential reads/migrations, private File authorization, map/account output filtering, Geo dataset permissions, queued imports/resolution, and any destructive migration behavior.
4. Review UI JavaScript and CSS, bundled third-party asset/license/version provenance, CI/pre-commit/security configuration, packaging/dependencies, seed/migration data and docs for behavior contradictions.
5. Build test-to-requirement coverage, identify meaningful untested paths, and run/observe the final CI result; do not substitute local discovery for Frappe bench tests.
6. Check for regressions/compatibility on supported Frappe versions and for optional companion-app integration assumptions.
7. Finalize severity, root cause, effect, remediation, evidence locations and confidence for each issue; clearly separate confirmed findings from risks/unknowns.
8. Complete the audit, run all feasible local checks, then use the authorized current-branch workflow to obtain Frappe v16 CI/browser/migration evidence. Do not publish until every required gate passes; document any external blocker precisely.
