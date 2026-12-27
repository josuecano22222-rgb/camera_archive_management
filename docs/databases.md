# MariaDB and PostgreSQL

The app runs on both databases with the same code, the same records and the same answers. You choose the database when you create a site. Nothing has to be configured in the app.

- [1. Which one to choose](#1-which-one-to-choose)
- [2. A site on PostgreSQL](#2-a-site-on-postgresql)
- [3. Backup, restore, upgrade, uninstall](#3-backup-restore-upgrade-uninstall)
- [4. Moving an existing site to the other database](#4-moving-an-existing-site-to-the-other-database)
- [5. Differences that remain](#5-differences-that-remain)
- [6. Troubleshooting](#6-troubleshooting)
- [7. How the app works on both](#7-how-the-app-works-on-both)
- [8. Rules for developers](#8-rules-for-developers)
- [9. Testing on both](#9-testing-on-both)

## 1. Which one to choose

| | MariaDB | PostgreSQL |
|---|---|---|
| Versions for this app | 10.6 to 11.8, as Frappe v16 accepts | 15 to 18. Tested on 15 and 18; older releases lack a function that the app needs (`REGEXP_LIKE`) |
| Frappe versions | v16 (tested on 16.62.2, 16.67.1 and 16.68.0) | v16 (tested on 16.62.2, 16.67.1 and 16.68.0) |
| CI of this app | Every pull request, on 11.8 | Every pull request, on 18 and 15 |
| Support by Frappe | The standard database | `bench new-site` says: *"PostgreSQL support is currently in development and considered experimental"* |

**MariaDB remains the recommended choice**, because Frappe itself still calls its PostgreSQL support experimental. That concerns the framework and other apps on the site. Section 5 lists what we know of. Choose PostgreSQL if your organization runs it anyway, and try your own data on a staging site first.

## 2. A site on PostgreSQL

The bench is the same as in [installation.md](installation.md). Install PostgreSQL in place of MariaDB (its §4):

```bash
sudo apt install -y postgresql postgresql-client      # 16 on Ubuntu 24.04, 15 on Debian 12, 17 on Debian 13
psql --version                                        # 15 or newer
sudo -u postgres psql -c '\password postgres'         # bench connects as this user to create the database
```

For PostgreSQL 18 use the [repository of the project](https://www.postgresql.org/download/linux/ubuntu/). `psql` and `pg_dump` must be on the server that runs bench, and at least as new as the database server.

```bash
cd ~/frappe-bench
bench new-site cam.localhost --db-type postgres --db-host 127.0.0.1 --db-root-username postgres
bench --site cam.localhost install-app camera_archive_management
bench --site cam.localhost migrate
```

`new-site` asks for the password of `postgres` and for one for the Administrator. It creates a database and a database user for this site only and writes `"db_type": "postgres"` to `site_config.json`.

One bench can hold sites on both databases. Check the result:

```bash
bench --site cam.localhost postgres -c 'SELECT version()'      # on MariaDB: bench --site … mariadb -e 'SELECT VERSION()'
```

For production, do what you would do for any PostgreSQL server: `shared_buffers` at about a quarter of the memory, backups away from the host, and monitoring. The app needs no special server setting. Two things to know:

- **The server log holds data.** PostgreSQL writes the full text of every failed statement to its log, with the values of the record. MariaDB does not. Protect the log like a backup, or set `log_min_error_statement = panic`.
- A connection pool must work per session, not per transaction, because Frappe and this app set options for a session.

## 3. Backup, restore, upgrade, uninstall

The commands are the same on both databases: see [operations.md §3](operations.md#3-backups-and-restore), [upgrading.md](upgrading.md) and [installation.md §15](installation.md#15-uninstalling).

- `bench backup` calls `pg_dump`. It refuses to work when it is older than the server.
- `bench restore` asks for the database administrator: add `--db-root-username postgres`. Create the target site with `--db-type postgres` first. A backup from PostgreSQL 15 can be restored on 18; the opposite direction is not tested.
- A backup of a MariaDB site cannot be restored into a PostgreSQL site, and the other way round.
- The upgrade from a Frappe v15 site (app 1.0.0 or 1.1.0) and from 2.x is tested on both.
- `migrate` compares codes of areas, boundaries and places without case and accents. If a PostgreSQL site has both `nl` and `NL` in one dataset, it stops and names them. Rename or delete one and run it again. See [upgrading.md §4.4](upgrading.md#44-from-220-or-older-check-for-duplicate-codes-first).

## 4. Moving an existing site to the other database

Choosing the database of a new site and moving the data of an existing one are two different things.

**Changing `db_type` in `site_config.json` does not convert anything.** The site would look for its tables on the other server and not find them.

Neither Frappe v16 nor this app has a command that converts a site, and we have not tested any third-party tool. If you have to move, treat it as a data migration project: create a new site on the other database, bring the records over with Frappe's Data Export and Data Import or its REST API, copy the files, and compare the number of records and samples before anybody works on the new site. Keep the old site until that is done.

## 5. Differences that remain

These come from Frappe or from the databases themselves. The app cannot change them.

| Where | On PostgreSQL | What to do |
|---|---|---|
| Filters in lists, the report builder and REST | `=` and `in` tell `Active` from `active`. `like` ignores case, but not accents: `zurich` does not find `Zürich` | Use the spelling of the record. The app's own reports, map, searches and account view do accept every spelling |
| Names of records in links, URLs and API calls | `Gate 1` and `gate 1` are different names, and the second one is not found | As above |
| `like` on a date and time | Refused with an error | Use *Between* |
| Sorting by text | Follows the language of the database (`lc_collate`). Lower and upper case, digits and Arabic letters can come in another order | None needed; only the order changes |
| Sorting by a field that is often empty | Empty values come first when sorting downwards | Add a filter *is set* |
| Charts and grouped lists of other apps | Frappe v16 leaves out their order. A chart over time can put everything on one day | Fixed in the next major version of Frappe ([frappe#35940](https://github.com/frappe/frappe/pull/35940)). Camera corrects time series for its own records; Siraj's group sorting remains in place regardless of install order |
| Part of a name with `ß` or `œ` | `strasse` also finds `Straße` in the search for places | None needed |
| Text with the character U+0000 | Refused. PostgreSQL cannot store it | Remove it before sending. No keyboard produces it |
| Emoji in names | `Gate 🚗` and `Gate 🚙` are two names. MariaDB takes them for one | None needed |
| Indexes of other apps | Frappe drops an index called `camera` or `vehicle` of any app when it changes the table of Motion Event | Run `bench migrate` for the other app again. We know of no app that has one |

On **both** databases a request can fail because another one changed the same record in the same moment (`QueryDeadlockError`, or `SerializationFailure` on PostgreSQL). Nothing is saved then, and the client should send the request again. Requests that allocate numbers for events, cameras, vehicles, incident cases and camera bundles wait for each other. Background jobs of the app are repeated.

**A login can fail this way on PostgreSQL.** Frappe v16 writes the time of the login into the User record. If a job or another person changes the same User in that moment, the login answers HTTP 500 with `SerializationFailure`, and works when it is sent again. It happens most easily right after the setup wizard, whose job `set_timezone` writes the Administrator and Guest records. Frappe has a guard for this (`update_user_metadata` in `sessions.py`), but v16 does not count PostgreSQL's error 40001 as a conflict. The development branch does (commit `bc730bb9a7`); this app does not patch Frappe. After the setup wizard, or in a script, let the queue finish before the first login: `bench worker --queue short,default,long --burst`.

Two requests that add *the same new name in two spellings* at the very same moment are held one at a time on PostgreSQL (`lock_name_checks`): the second one waits for the first to finish, then finds the name and refuses it, as MariaDB's unique index does. A save that leaves the unique text as it is takes no lock.

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `new-site` stops with *connection refused* or *password authentication failed* | PostgreSQL does not listen on `127.0.0.1`, or the user has no password | `sudo systemctl status postgresql`, then set the password as in §2 |
| `pg_dump: error: aborting because of server version mismatch` | The client programs are older than the server | Install `postgresql-client-<version of the server>` |
| `psql: command not found` during `new-site` or `restore` | Only the server package, or a remote server | `sudo apt install postgresql-client` |
| `function regexp_like(…) does not exist` | PostgreSQL 14 or older | Upgrade to 15 or newer |
| *Unicode normalization can only be performed if server encoding is UTF8* | The database server was set up without UTF-8 | Create the cluster with UTF-8 (`initdb -E UTF8`) and create the site again |
| `migrate` prints *Cannot install … uniqueness constraint* | Two codes that differ only in case or accents | §3, last point |
| *"… must be unique"* or *"… already exists"* for a name that you do not see in the list | It exists in another spelling, with other case or accents | Filter the list with *Like* and a part of the name that has no accents |
| A list filter finds nothing on PostgreSQL that it found on MariaDB | Case or accents | §5 |

## 7. How the app works on both

Frappe's database functions and its query builder produce the right statement for each database, so nearly all of the app does not know which one it runs on. What is left lives in three places:

| File | Purpose |
|---|---|
| `utils/database.py` | Comparing and searching text, reading numbers from text fields, repeating work after a conflict |
| `setup/database.py` | Indexes and unique keys that Frappe creates on MariaDB only. Runs after installing and migrating, does nothing on MariaDB |
| `api/charts.py` | Chart data in the right order. Orders Camera time series on PostgreSQL and leaves Siraj's group sorting and other chart types in place, whichever app was installed last. Can be removed when Frappe corrects it |

**Text.** MariaDB takes `Gate 1`, `GATE 1` and `Gäte 1` for the same text, in filters and in unique keys. PostgreSQL takes them for three. The app follows MariaDB everywhere, so a site behaves the same on both:

- `folded(column)` builds the expression that ignores case, accents, Arabic vowel signs, invisible characters and spaces at the end, and reads `٣` as `3`. `fold(text)` does the same in Python. Letters that MariaDB tells apart, such as أ and ا or й and и, stay apart. Python and PostgreSQL agree on all 3,094 characters that were compared. MariaDB differs for a few rare ones, for example final Hebrew letters and Thai.
- `refuse_same_text` checks the unique fields when a record is saved, and `refuse_same_name` before it is renamed. An index on the folded text makes that fast. The codes of areas, boundaries and places have a unique key on the folded text.
- `lock_name_checks` holds those checks one at a time on PostgreSQL. MariaDB's index refuses a second spelling by itself, at the moment of the write; a check in Python reads before it writes, so two requests at the same moment could both pass it. The lock is an advisory lock of the database: it ends with the transaction, needs no table and no extension, and is taken only when a unique text is new or changed.

**Numbers.** Coordinates are stored as text, to keep every digit. `number(column)` returns `NULL` for a text that is no number. A plain `CAST` reads an empty text as 0 on MariaDB and stops the whole query on PostgreSQL.

**Simultaneous work.** `wait_for_the_next_number` lets requests that add events, cameras, vehicles, incident cases or bundles wait for each other. It also creates an absent counter safely, so the first concurrent requests (including the first case of a year) cannot race to insert the same counter. It sends nothing in maintenance mode, where the transaction is read-only and cannot take the statement. `repeat_after_conflict` makes Frappe run a job again when PostgreSQL has undone it.

## 8. Rules for developers

**Do**

- Use `frappe.get_all`, `frappe.get_list`, `frappe.db.get_value` or `frappe.qb`. Filters may contain a query builder term.
- Use the functions of `utils/database.py` when people type what you compare: `same_text`, `contains_text`, `find_same`, `stored_name`.
- Sort grouped data in Python, or on the query itself: `frappe.qb.get_query(…).groupby(…).orderby(…)`. Pass `order_by=None` to a grouped `get_list`.
- Say where empty values belong: `.orderby(column.isnull())` before `.orderby(column, order=desc)`.
- Roll back to a savepoint after a database error that you catch. PostgreSQL refuses every further statement until then. Do not catch what `transaction_was_undone` recognizes.
- Give an index a name that starts with the table (`_index_name`). PostgreSQL knows each name only once per site, and cuts it at 63 characters: two long names that differ only at their end become the same index.
- Pass 0 and 1 for a Check field, and numbers to `set_single_value`. Frappe makes a Boolean of the text `"1"`, which PostgreSQL stores as `true` and Frappe later reads as 0.
- Return a query builder term from a `permission_query_conditions` hook, not SQL text. In text, Frappe puts quotes around numbers after `=`, even inside a name.

**Do not**

- Write SQL for one database: backticks in statements of your own, `IFNULL`, `GROUP_CONCAT`, `ON DUPLICATE KEY`, `SHOW INDEX`, `IF()`, `REGEXP`.
- Write a table name without quotes. PostgreSQL reads `tabFile` as `tabfile`.
- `CAST` a text field, or compare it with a number.
- Rely on an order that you did not ask for, or on the case or accents of a text being ignored.
- Ask `frappe.db.db_type` outside the three files above.

If raw SQL is unavoidable, put both statements next to each other with `frappe.db.multisql({"mariadb": …, "postgres": …})` and test both.

## 9. Testing on both

A test expects the same on both databases. `test_databases.py` holds one test for every difference that was found; add yours there. Run the suite on a site of each kind, on one bench:

```bash
bench new-site test-maria.localhost --db-type mariadb
bench new-site test-pg.localhost --db-type postgres --db-host 127.0.0.1 --db-root-username postgres
for site in test-maria.localhost test-pg.localhost; do
  bench --site $site install-app camera_archive_management
  bench --site $site set-config allow_tests true
  bench --site $site migrate
  bench --site $site run-tests --app camera_archive_management
done
```

A pass on one database says nothing about the other. In a test that expects an error from the database, roll back to a savepoint, or the tests after it fail on PostgreSQL. What was examined and measured is recorded in [audit/database-compatibility.md](audit/database-compatibility.md).

## 10. A trial with your own data

Everything in this document was tried on generated data. Before a production site gets this version, or another database, try a copy of its own data on a machine that is not the production one. Nothing here changes the production site.

1. **Back up.** On production: `bench --site SITE backup --with-files`. Copy the backup files and `site_config.json` away, and never restore into the production site.
2. **Look for duplicate codes before the update**, with the query in [upgrading.md §4.4](upgrading.md#44-from-220-or-older-check-for-duplicate-codes-first). No output means that the update can run; on PostgreSQL the migration itself lists the records and changes nothing before that.
3. **Restore into staging** on the same database, with files: `bench --site STAGING restore …-database.sql.gz --with-public-files …-files.tar --with-private-files …-private-files.tar`.
4. **Write down what the site holds** before the update: `cd sites && ../env/bin/python ../apps/camera_archive_management/.github/scripts/site_state.py write STAGING before.json`. It only reads the fields it lists, and leaves out File records and every credential field.
5. **Update the staging site** to this version and run `bench migrate`. [upgrading.md §4.4](upgrading.md#44-from-220-or-older-check-for-duplicate-codes-first) names the indexes and patches it adds, and the Error Log titles to look for.
6. **Compare.** `… write STAGING after.json`, then `python3 …/site_state.py compare before.json after.json`. It reports every record that was lost or changed, with its name.
7. **Look at the pages that read many records**: the map with its five charts, Camera Activity, Area Security Overview and Vehicle Activity for a year, the account view of an account with many cameras, the location quality report, and a list filtered in another case or with an accent. Then a user limited to one area, and the same pages in Arabic.
8. **Run the tests on the staging site**: `bench --site STAGING run-tests --app camera_archive_management` (see §9).
9. **On PostgreSQL**, do the same on a copy, and read §5 first: text filters and link fields behave as Frappe made them, not as MariaDB did.
10. **Roll back** by leaving production as it is until the trial has passed. Going back from this version on an existing site needs no restored backup ([upgrading.md §8](upgrading.md#8-rolling-back)).
