# Documentation

Documentation for **Camera Archive Management 3.0** on Frappe v16. Start with the row that matches your role.

| Role | Start here | Then |
|---|---|---|
| 🧑‍💼 Operator / analyst | [User guide](user-guide.md) | [Onboarding (en)](../camera_archive_management/docs/onboarding/README.md) · [التهيئة (ar)](../camera_archive_management/docs/ar/onboarding/README.md) |
| 🛠️ Administrator | [Installation](installation.md) | [Configuration](configuration.md) · [Security](security.md) |
| 🚦 Site operator / SRE | [Operations](operations.md) | [Upgrading](upgrading.md) · [Databases](databases.md) |
| 👩‍💻 Developer / integrator | [Development](development.md) | [Architecture](architecture.md) · [API reference](api-reference.md) |

## All documents

### Getting started

- [installation.md](installation.md): from a bare server to a running site with `bench`, with production (nginx, supervisor, HTTPS, backups) and container options.
- [upgrading.md](upgrading.md): v15 → v16, routine updates, the pre-release branch → `main`, local modifications, rollback.

### Using and running

- [user-guide.md](user-guide.md): cameras, motion events, vehicles, geographic data, the map, reports.
- [configuration.md](configuration.md): roles and permission matrix, CAM Geo Settings, `site_config` keys, the Siraj tile companion, API limits.
- [operations.md](operations.md): health checks, queues and logs, backup/restore drills, scaling, the diagnostics bundle, troubleshooting.
- [databases.md](databases.md): MariaDB or PostgreSQL, a site on PostgreSQL, remaining differences, rules for developers.
- [security.md](security.md): data classification, access control, egress, hardening checklist.

### Building

- [architecture.md](architecture.md): components, data model, request paths, desk integration.
- [api-reference.md](api-reference.md): every whitelisted endpoint with parameters, responses and errors.
- [development.md](development.md): dev bench, layout, conventions, tests, CI, release process.
- [doctype-interface.md](doctype-interface.md): DocType field contracts.
- [natural-earth-vector.md](natural-earth-vector.md): Siraj's Natural Earth integration and Camera's API.

### In-app topics

- [Map tile cache](../camera_archive_management/docs/map-tile-cache.md) · [Offline storage](../camera_archive_management/docs/offline-storage.md) · [Hardening evidence](../camera_archive_management/docs/phase-5-hardening.md), with Arabic versions in `camera_archive_management/docs/ar/`.
- [Reference data](../camera_archive_management/data/README.md) ([ar](../camera_archive_management/data/README.ar.md)).

### Records

- [3.0.0 release runbook](releases/v3.0.0-release-runbook.md) and [Desk release notes](../camera_archive_management/change_log/v3/v3_0_0.md); [historical release runbooks](releases/v2.3.0-release-runbook.md) (v1.0.0, v1.1.0, v2.0.0, v2.2.0, v2.3.0). The v2.2.1 runbook is a draft that v2.3.0 supersedes.
- [migration/v16/](migration/v16/V16_COMPATIBILITY_REPORT.md): the Frappe v15 → v16 migration record, with discovery, plan, compatibility report, changelog, test report, deployment and rollback guides, and known issues.
- [audit/database-compatibility.md](audit/database-compatibility.md): what was found, corrected and verified for PostgreSQL.
- [../CHANGELOG.md](../CHANGELOG.md): release history.

## Conventions used in these docs

- `~/frappe-bench` is the bench directory, `<site>` your site name, `$APP` = `apps/camera_archive_management`.
- Commands marked *bench* run on the server as the bench user. *Developer machine* commands run in a clone of this repository.
- Nothing in these docs uses `git reset --hard`, `git clean` or force operations. Updates are fast-forward only.
- Every relative link and `#anchor` here is checked by `test_release.py` in CI.
