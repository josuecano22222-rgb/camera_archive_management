# MariaDB and PostgreSQL: audit, inventory and verification

State of 2026-12-22, on top of commit `cf3d854`. How to use the result is described in [databases.md](../databases.md).

- [1. Result](#1-result)
- [2. What was examined, and how](#2-what-was-examined-and-how)
- [3. Inventory](#3-inventory)
- [4. Examined without a finding](#4-examined-without-a-finding)
- [5. Plan](#5-plan)
- [6. Verification](#6-verification)
- [7. Limits and open points](#7-limits-and-open-points)

## 1. Result

| Status | What |
|---|---|
| **Implemented and tested on both** | Installation, all 19 DocTypes, permissions, the 11 reports, 6 number cards and 5 charts, the app's API, jobs, daily task, all patches, upgrades from 1.0.0, 1.1.0 and 2.2.0, backup, restore, uninstall, simultaneous work |
| **Implemented, runs in CI on every change** | Tests on PostgreSQL 18 and 15 and on both Frappe versions, the upgrade from Frappe v15 on PostgreSQL, one final job for the branch protection |
| **Partially supported** | Frappe's own list filters, links and text sorting, which stay as Frappe made them ([databases.md §5](../databases.md#5-differences-that-remain)) |
| **Not tested** | Upgrading a PostgreSQL site that has stored camera credentials, real production data, PostgreSQL 16, 17 and 19, MariaDB older than 11.8 (§7) |
| **Blocked by Frappe** | Frappe v16 calls its PostgreSQL support experimental |

## 2. What was examined, and how

**Code.** All Python, JavaScript, SQL, DocType definitions, hooks, patches, fixtures, reports, jobs, CI and scripts of the app; Frappe's database layer, query builder, naming, charts, jobs and schema code in 16.62.2, 16.67.1 and 16.68.0. Patches and fields that handle camera credentials were left out on instruction.

**Baseline.** Before any change, the committed code ran on both databases:

| | MariaDB 11.8.10 | PostgreSQL 18.7 and 15.20 |
|---|---|---|
| Install, migrate, upgrade from v15 | pass | pass |
| Test suite (408 tests) | 408 pass | 404 pass, 4 fail |
| 2,400 questions to lists, reports, map, charts, cards, searches and API, by 10 users on the same data | reference | 1,696 equal, 163 fail, 284 with other rows, 257 in another order |
| 6 clients that record 15 events each at the same moment | 41 of 90 saved | 30 of 90 saved |

So a green installation and a nearly green suite hid most of the problems. The questions and the simultaneous requests found them.

## 3. Inventory

"Both" means that the defect also existed on MariaDB. Tests are in `test_databases.py` unless another file is named. Each fails without its correction, on the database named in the title.

### 3.1 Wrong or missing results

**D1. A limited user got an error instead of events** (PostgreSQL)
- *Where:* `utils/permissions.py`, `motion_event_query_conditions`.
- *Cause:* the hook returned SQL text with the names of areas in it. Frappe puts quotes around numbers after `=`, `<` and `>` in such text, also inside a name like `Site =10`.
- *Effect:* a syntax error in every event list, the map, six reports and a number card, for each user limited to such an area. Access was refused, not widened.
- *Correction:* the hook returns a query builder term.
- *Proof:* `test_an_area_name_that_looks_like_sql`.

**D2. One empty coordinate stopped all lookups** (PostgreSQL)
- *Where:* `motion_event.py`, `geo/resolver.py`.
- *Cause:* `CAST` of a text field. PostgreSQL stops at a text that is no number. MariaDB reads it as 0.
- *Effect:* after somebody cleared the position of one active camera, no event could be recorded at any other. One damaged boundary or place stopped every location lookup.
- *Correction:* `number()` returns `NULL` for such a text, on both databases. For 10,000 cameras the check adds about 3 ms on MariaDB and 9 ms on PostgreSQL to each new event.
- *Proof:* the three tests in `TestNumbersInText`, with nine kinds of text.

**D3. Other spellings were not found** (PostgreSQL)
- *Where:* eight reports, `api/map.py`, `api/accounts.py`, `api/spatial.py`.
- *Cause:* MariaDB compares without case and accents, PostgreSQL exactly.
- *Effect:* empty reports, an empty account view and an empty search for `zurich`.
- *Correction:* `stored_name`, `stored_choice`, `same_text` and `contains_text`.
- *Proof:* `TestSearches`: 11 report calls, the map, 6 filters of the account view, 3 searches.

**D4. Charts showed wrong figures** (PostgreSQL)
- *Where:* the five workspace charts, through Frappe's `dashboard_chart.get`.
- *Cause:* Frappe v16 drops the order of grouped lists on PostgreSQL. Its charts depend on it.
- *Effect:* *Daily Movements* showed 317 of 326 events on one day. The other charts did not start with the largest group, and the widget cuts off the rest.
- *Correction:* `api/charts.py`, reached through the hook `override_whitelisted_methods`. It serves charts on the app's own record types and passes all others to Frappe. The five chart records are unchanged.
- *Proof:* `TestCharts`. Compared with MariaDB for 17 kinds of chart.

**D5. Grouped lists relied on an order** (PostgreSQL)
- *Where:* `api/natural_earth.py`, `api/map.py`, `area_security_overview.py`.
- *Cause:* as D4. One of them also cut the unordered list.
- *Effect:* with more than 5,000 cameras that have events, countries could miss movements. Not seen, found by reading.
- *Correction:* no order and no cut; the results are used by name.

**D6. Cameras without a lookup came first** (PostgreSQL)
- *Where:* `geo_location_quality.py`.
- *Cause:* PostgreSQL puts empty values first when sorting downwards.
- *Effect:* the report began with cameras that were never looked up, and above its limit showed other cameras.
- *Correction:* the order names the place of empty values.
- *Proof:* `test_cameras_that_were_never_looked_up_come_last`.

**D7. An unknown place showed cameras without a place** (both)
- *Where:* `api/accounts.py`.
- *Cause:* an unknown name became a filter for an empty value.
- *Effect:* asking for a city that does not exist listed all cameras without a city.
- *Correction:* the answer is empty.
- *Proof:* `test_cameras_of_an_account`.

### 3.2 Records

**D8. The same name twice** (PostgreSQL)
- *Where:* names of areas, accounts, categories, types, vehicles and cameras, places, and codes of areas, boundaries and gazetteer places; when adding, renaming and importing.
- *Cause:* unique keys and checks compare exactly on PostgreSQL.
- *Effect:* `Gate 1` and `GATE 1` side by side, a bundle import that took a used camera name, `Bullet` added beside `bullet` by the reference data.
- *Correction:* the hooks `refuse_same_text` and `refuse_same_name`, `find_same` in seven controllers, a unique key on the folded text for codes. The message names the field, as on MariaDB.
- *Proof:* `TestUniqueTexts`, `test_installation.py`. "Unique" can still be taken off a field in Customize Form.
- *Also:* a check in Python reads before it writes, so two requests that added the same new name in two spellings at the same moment could both pass it (D22).

**D9. Renaming to another spelling of a used name** (both)
- *Effect:* PostgreSQL accepted it. MariaDB answered with a raw database error.
- *Correction:* `refuse_same_name` answers with Frappe's normal message on both.

**D10. A file with `nl` and `NL`** (both, in different ways)
- *Where:* `jobs/geo.py`.
- *Effect:* PostgreSQL imported both. On MariaDB the import failed with the raw database error as its message.
- *Correction:* the import compares codes as the database does, names a double code, and updates `nl` from a file with `NL`.

**D11. Raw errors for double codes** (PostgreSQL)
- *Cause:* Frappe recognizes a unique key on PostgreSQL only by `_key` in its name. The app's keys had none.
- *Correction:* new names. The patch `ensure_unique_keys` is dated again and replaces the old keys.

### 3.3 Simultaneous work

**D12. Most simultaneous events were refused** (both)
- *Where:* every request that adds an event, camera or vehicle.
- *Cause:* all take their number from one row. PostgreSQL, and MariaDB from 11.6 on, refuse a transaction that finds this row changed since it began.
- *Effect:* HTTP 500 for 49 of 90 requests on MariaDB 11.8 and for 60 of 90 on PostgreSQL, with 6 clients.
- *Correction:* the hook `before_request` lets these requests wait for each other, at the level READ COMMITTED. Frappe's automation engine works at the same level. Older MariaDB servers are left as they are.
- *Also:* the hook sent its statement in maintenance mode, where the request runs in a read-only transaction that cannot change its isolation level. MariaDB accepts the statement there; PostgreSQL accepts it but every further statement of the request fails with *current transaction is aborted*.
- *Correction 2:* `in_read_only_mode()` in `utils/database.py` covers both maintenance mode (`frappe.flags.read_only`) and a read-only transaction (`frappe.db.in_read_only_transaction`, which is what Frappe's own `read_only()` sets). The hook sends nothing then.
- *Proof:* `test_maintenance_mode_still_answers` fails without the guard on both databases (it sees the statement), and passes with it. 180 of 180 requests from 12 clients on both. Seven ways to add records, 48 requests each, none refused. CI repeats it with 8 clients (`live_concurrency_check.py`).

**D13. A disturbed import ended as *Failed*** (PostgreSQL)
- *Where:* `jobs/geo.py`.
- *Cause:* Frappe repeats a job after a deadlock on MariaDB, but not after a serialization failure of PostgreSQL. The job also caught the error itself.
- *Effect:* an import failed because somebody saved one of its boundaries.
- *Correction:* `repeat_after_conflict`.
- *Proof:* with a real worker and a real conflict, the committed code fails and the new code completes. Also `test_geo.py`.

### 3.4 Tables, patches, tools

**D14. Missing indexes** (PostgreSQL)
- *Cause:* Frappe names an index after its field. PostgreSQL knows a name once per site, so the second one is silently left out. Frappe creates the indexes for child rows and for the creation time on MariaDB only.
- *Effect:* no index on the status of cameras, on the amended event, on the parent of three child tables and on all creation times.
- *Correction:* `ensure_postgres_indexes`, after installing and migrating.
- *Proof:* `test_installation.py`. The indexes stay after a second migration, a forced synchronization of all tables and a changed DocType.

**D15. The upgrade stopped at two spellings of a place** (both)
- *Where:* `migrate_camera_location_catalogs`.
- *Cause:* the patch took `Zürich` and `Zurich` for two places. The catalog has only one.
- *Effect:* the upgrade from 1.x stopped, without naming the camera.
- *Correction:* the patch compares as the catalog does. `Curacao` now also finds `Curaçao`.
- *Proof:* `test_an_upgrade_makes_one_place_of_all_spellings`.

**D16. An option was switched off during the upgrade from 1.0.0** (PostgreSQL)
- *Where:* `remove_archive_doctypes`.
- *Cause:* Frappe makes a Boolean of the text `"1"`. PostgreSQL stores `true`, which Frappe reads as 0.
- *Effect:* nearby-camera alerts were off after the upgrade.
- *Correction:* the patch passes numbers.
- *Proof:* `test_an_option_stays_switched_on_when_its_settings_move`, and an upgrade from 1.0.0 on both.

**D17. A Single could not be renamed** (PostgreSQL)
- *Where:* `rename_geo_settings`, for sites older than 1.0.0.
- *Cause:* Frappe's own statement does not quote the table `tabSingles`.
- *Correction:* a temporary view with the unquoted name.
- *Proof:* `test_the_old_settings_record_gets_its_new_name`, and a simulated old site on both.

**D18. Tools for MariaDB only**
- *Where:* `collect_diagnostics.sh`, `collect_v16_results.sh`, one test, the CI, the documentation.
- *Correction:* the scripts work on both and give the same content. The CI and the documentation cover both.

### 3.5 Found after the inventory, while the corrections were tested

**D19. A camera bundle imported at the same moment as another** (PostgreSQL)
- *Where:* `api/camera_bundle.py`, `import_camera_bundle`; the hook `wait_for_the_next_number`.
- *Cause:* bundles take their number from `tabSeries` as events do (D12), but `Camera Bundle` was not in the list of DocTypes the hook lets wait.
- *Effect:* with a real worker and two imports at the same moment, the second one ended as *Failed* with *Geo Dataset import failed* in the Error Log on PostgreSQL. MariaDB completed both.
- *Correction:* `import_camera_bundle` is in the hook's list.
- *Proof:* 18 of 18 concurrent imports on both. The race with the committed code fails on PostgreSQL, the new code completes.

**D20. An index name longer than 63 characters** (PostgreSQL)
- *Where:* any custom unique field with a long name, through `utils/database.py`.
- *Cause:* PostgreSQL cuts identifiers at 63 characters. MariaDB allows 64.
- *Effect:* two names that differ only after the 63rd character would become the same index; one name that is cut is still unique and still idempotent.
- *Correction:* none needed in code. The rule is in [databases.md §8](../databases.md#8-rules-for-developers).
- *Proof:* a 61-character custom unique field, migrated twice: the key is created once, stays unique, and a second migration changes nothing.

**D21. Names of records in other API calls** (PostgreSQL)
- *Where:* `api/map.py` (`map_payload` for events), `api/geo.py` (`get_dataset`), `api/spatial.py` (`resolve_coordinates`, `queue_camera_resolution`, `queue_geo_dataset_import`), `api/camera_bundle.py` (`build_camera_bundle`, `import_camera_bundle_content`).
- *Cause:* these calls passed the name from the request to the database as it was, as `get_dataset` did not use `stored_name`. On PostgreSQL `Gate 1` and `gate 1` are two names.
- *Effect:* the answer was an unhelpful or inconsistent error (`WrongNameError`, `DoesNotExistError`, or the raw database error), where MariaDB found the record.
- *Correction:* `stored_name` after the permission check, as in the rest of the app.
- *Proof:* `test_names_in_other_api_calls`.

**D22. Two spellings of one new name at the same moment** (PostgreSQL)
- *Where:* `utils/database.py`, `refuse_same_text` and `refuse_same_name`.
- *Cause:* both are checks in Python: they read the names, find no other record, and insert. MariaDB then refuses the second one through its unique index, which ignores case and accents. PostgreSQL has no such index for a name field, because *Unique* can be taken off a field in Customize Form.
- *Effect:* measured over HTTP, 25 pairs at the same moment: on MariaDB 25 of 25 refused the second one; on PostgreSQL 23 pairs were saved twice. Sequential requests are refused on both.
- *Correction:* `lock_name_checks` takes a PostgreSQL advisory lock (`pg_advisory_xact_lock`) per DocType before the check. The second request waits until the first has committed, then reads the name and refuses it. The lock belongs to the transaction, needs no table and no extension, and is taken only when a unique text is new or changed, so saves that leave it as it is cost nothing.
- *Proof:* the same 25 pairs: 25 of 25 refused on both databases. The test `test_the_checks_for_a_second_spelling_wait_for_each_other` checks that the lock is taken before the check, and that MariaDB sends nothing. The CI check `live_concurrency_check.py` repeats it with 10 pairs on each database.

## 4. Examined without a finding

- Field types: the app has no JSON, Time, Currency or Dynamic Link field. Coordinates are text and keep every digit. Decimals with 12 digits, the years 1 and 9999, 140 characters, emoji, Arabic and joining characters are stored equally. An impossible date is an error on both.
- Submitting, cancelling, amending, merging, deleting linked records, area trees, sharing and User Permissions.
- Prepared reports in the worker, Excel export, global search, data import and export.
- Error handling: where the app catches an error, no statement has failed before, or it goes back to a savepoint.
- The daily task, the tile service, the Natural Earth layers and the online geocoder use no statement of their own.
- The optional companion `siraj_research` 2.9.6 installs on PostgreSQL, and this app's suite passes beside it. Its own functions were not examined.

## 5. Plan

The work was done in stages. Each stage was tested on both databases before the next one.

| Stage | Content |
|---|---|
| 1. Baseline | Benches with Frappe 15.131.1, 16.62.2 and 16.67.1; MariaDB 11.8.10, PostgreSQL 15.20 and 18.7; the same data on both |
| 2. Common layer | `utils/database.py`; folding compared with MariaDB character by character |
| 3. Results | D1 to D7 |
| 4. Records | D8 to D11 |
| 5. Tables and patches | D14 to D17, upgrades from three versions |
| 6. Simultaneous work | D12, D13 |
| 7. Life of a site | Backup, restore, uninstall, install again |
| 8. Tools, CI, documentation | D18 |
| 9. Last pass | D19 to D22, found while the corrections were tested; every check repeated |

Not done on purpose: no second code path per database, no new dependency, no change of a DocType, role, report, API or name.

## 6. Verification

Run on 2026-12-22 on local test sites, with the final code.

| Check | MariaDB 11.8.10 | PostgreSQL |
|---|---|---|
| Test suite (441 tests), Frappe 16.67.1 | pass | pass on 18.7 and 15.20 |
| Test suite, Frappe 16.62.2 | pass | pass on 18.7 |
| Test suite, Frappe 16.68.0, in CI | 441 pass (3 skipped) | 441 pass on 18.7 and 15.20 |
| Test suite beside `siraj_research` | pass | pass on 18.7 |
| Test suite on a site upgraded from v15 | pass | pass on 18.7 |
| 2,400 questions, as in the baseline | reference | 2,084 equal (2,073 in an earlier run: charts of equal counts can come in another order). The other 316 are Frappe's own list filters, the order of text and groups of equal size. The app's own answers have equal content |
| Upgrade from 1.0.0 and 1.1.0 (Frappe v15) | every record equal | every record equal |
| Upgrade from 2.2.0 | pass, stops at a double code and names it | the same |
| Patches for states before 1.0.0, simulated | pass | same results |
| Backup, restore, migrate | every record equal | the same, also from 15.20 to 18.7 |
| Uninstall, install again | nothing left but charts and roles | the same |
| Browser test, English and Arabic | pass | pass |
| 80 events from 8 clients, one import disturbed by saves, 10 pairs of two spellings at the same moment | 80 of 80, import repeated, 10 of 10 pairs refused | the same |
| 300,000 events, 2,000 cameras | see below | see below |

Response times with 300,000 events, median in milliseconds:

| | MariaDB | PostgreSQL |
|---|---|---|
| Map of one day | 43 | 42 |
| Event list, newest 20, for a user limited to four areas | 3 | 3 |
| Camera Activity, 30 days / a year | 223 / 1,463 | 83 / 887 |
| Area Security Overview, 30 days / a year | 281 / 1,487 | 164 / 1,676 |
| Vehicle Activity, 30 days / a year | 274 / 1,529 | 158 / 813 |
| Chart *Daily Movements* | 112 | 20 |
| Record and submit an event | 12 | 16 |
| New camera / new vehicle | 9 / 2 | 18 / 6 |

Both servers ran on one small machine with settings for tests, so only the comparison means something.

The last correction adds a lock where a new or changed unique text is checked (D22). With it, a new camera took 7.0 ms on MariaDB and 11.7 ms on PostgreSQL, and a new vehicle 1.6 ms and 5.2 ms (median of 20, on the upgrade sites). A save that leaves the unique text as it is takes no lock.

## 7. Limits and open points

1. **Stored credentials.** The three patches that handle camera credentials were not examined, on instruction. They contain SQL of their own. All upgrades on PostgreSQL ran with sites that had no stored credentials. Try the upgrade of a PostgreSQL site that has some on a copy first.
2. **PostgreSQL's log.** The server writes the full text of every failed statement to its log, with the values of the record. MariaDB does not. Protect this log like a backup, or set `log_min_error_statement = panic`.
3. **Real data.** Everything above ran with generated data. A trial with a copy of real data is still needed before production; [databases.md §10](../databases.md#10-a-trial-with-your-own-data) walks through it, including the duplicate-code check that comes first.
4. **Versions.** PostgreSQL 16 and 17 lie between the tested ones and are expected to work. 19 and MariaDB 10.6 to 11.4 were not tried.
5. **Frappe.** On PostgreSQL, Frappe 16.67.1 cannot make a number field unique, and synchronizing all its tables by force loses some indexes of its own. Neither concerns this app.
6. **A site that went from 1.0.0 to 1.1.0 on PostgreSQL** may have lost its setting for nearby-camera alerts then (D16). Look at CAM Geo Settings once.
7. **Merging.** "No merge when a check fails" needs a rule on GitHub: protect `main` and require the check *CI passed on MariaDB and PostgreSQL*. That is a setting of the repository, which nobody but its owner can change.
