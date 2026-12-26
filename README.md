# Camera Archive Management · 3.0.0

[![CI](https://github.com/josuecano22222-rgb/camera_archive_management/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/josuecano22222-rgb/camera_archive_management/actions/workflows/ci.yml)
[![Linters](https://github.com/josuecano22222-rgb/camera_archive_management/actions/workflows/linter.yml/badge.svg?branch=main)](https://github.com/josuecano22222-rgb/camera_archive_management/actions/workflows/linter.yml)
![Frappe v16](https://img.shields.io/badge/Frappe-v16-0089FF)
![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB)
![License: MIT](https://img.shields.io/badge/License-MIT-green)

**العربية:** [دليل التهيئة والتوثيق باللغة العربية](camera_archive_management/docs/ar/onboarding/README.md)

A **Frappe v16** app for people who run camera networks. It keeps the camera registry, records what each camera saw, follows vehicles across cameras, and shows it all on a map. Siraj Research supplies geographic reference data and basemaps; external fetching is opt-in in Siraj.

> **Credential storage:** Camera username, password, and secondary-secret fields are plaintext Data columns restricted to System Managers at permission level 1. The migration needs the original site `encryption_key` to recover legacy encrypted values; preserve it for migration and other Frappe-encrypted data, and protect database backups. The Camera bundle API packages attachments but excludes credential fields. See [Security](docs/security.md) and [the v2.3.0 release runbook](docs/releases/v2.3.0-release-runbook.md) before upgrading.

```text
   Camera Account ─┐
   Camera Category ├─ Camera ──(sees)── Motion Event ──(of)── CAM Vehicle ── Vehicle Type
   Camera Type ────┘  └── nearby cameras · photos · credentials (System Manager only; see Security)
                           └─ Country → CAM Governorate → CAM City → CAM Street
                           └─ Siraj: Boundary Dataset → Admin Boundary / Gazetteer
```

## What you get

| | |
|---|---|
| 📷 **Camera registry** | Camera Accounts and Categories, status, type, importance, precise coordinates, photo gallery, nearby-camera links, and a searchable Country → Governorate → City → Street catalog. Camera credentials are plaintext Data columns restricted to System Managers; see [Security](docs/security.md). |
| 🚗 **Motion events and vehicles** | Submittable Entry/Exit events that snapshot the camera's context at the time, plus nearby-camera alerts and vehicle registers with per-vehicle timelines. |
| 🗺️ **Camera Archive Map** | Live filters, movement replay, distance and area tools, an insights panel, basemaps through the required Siraj tile service, and an opt-in offline snapshot that never passes for live data. |
| 🌍 **Siraj geography** | Natural Earth layers (public domain), Siraj-managed boundaries and gazetteers, point lookups and confidence scores. Online geocoding is opt-in in Siraj. |
| 📊 **Reports and workspace** | Eleven reports on cameras, movements, vehicles and areas; number cards, charts, an onboarding checklist and a grouped v16 sidebar. |
| 🔐 **Built for sensitive data** | Five least-privilege roles, permission-filtered APIs, bounded payloads, no default egress and a redacted diagnostics bundle. |
| 🌐 **English and Arabic** | Full translations with a right-to-left desk and map. |

## Quick start

On a machine that already has a Frappe v16 bench:

```bash
cd ~/frappe-bench
bench get-app --branch v2.14.0 https://github.com/josuecano22222-rgb/Siraj-Research
bench get-app --branch v3.0.0 https://github.com/josuecano22222-rgb/camera_archive_management
bench --site <your-site> install-app siraj_research
bench --site <your-site> install-app camera_archive_management
bench --site <your-site> migrate
bench build
```

Then open `/desk/camera-archive-management`. Starting from a bare server? Follow **[docs/installation.md](docs/installation.md)**. It goes from a fresh Ubuntu/Debian machine to an HTTPS production site, including the database, Node 24, Python 3.14 via uv, bench and the optional components.

**Want to look around first?** On a throwaway site, load the synthetic demo (12 cameras, 8 vehicles, 72 events, all tagged `CAM-MAP-V1-DEMO`):

```bash
bench --site <test-site> set-config camera_archive_allow_demo_data true --parse
bench --site <test-site> execute camera_archive_management.setup.demo_data.create_demo_scenario
```

## Documentation

| I want to… | Read |
|---|---|
| Install from scratch with bench (dev or production, or Docker) | [Installation](docs/installation.md) |
| Upgrade from v15, update, switch branches, roll back | [Upgrading](docs/upgrading.md) · [3.0.0 runbook](docs/releases/v3.0.0-release-runbook.md) |
| Configure roles, settings, tiles and geocoding | [Configuration](docs/configuration.md) |
| Use the app day to day | [User guide](docs/user-guide.md) · [Onboarding (en)](camera_archive_management/docs/onboarding/README.md) · [(ar)](camera_archive_management/docs/ar/onboarding/README.md) |
| Run it in production: backups, monitoring, troubleshooting | [Operations](docs/operations.md) |
| Choose between MariaDB and PostgreSQL | [Databases](docs/databases.md) |
| Understand how it works | [Architecture](docs/architecture.md) |
| Integrate over HTTP | [API reference](docs/api-reference.md) |
| Review the security model | [Security](docs/security.md) · [Policy](SECURITY.md) |
| Contribute | [Development](docs/development.md) |
| See what changed | [Changelog](CHANGELOG.md) |

The full index is in [docs/README.md](docs/README.md).

## Compatibility

| App | Frappe | Python | Node | Database | Get it |
|---|---|---|---|---|---|
| **3.0.x** | v16 (tested baseline 16.62.2) | 3.14 | 24 | MariaDB 10.6–11.8 and PostgreSQL 15–18, which Frappe itself still calls experimental ([Databases](docs/databases.md)) | `--branch main` or tag `v3.0.0` |
| 2.3.x | v16 (tested 16.62.2, 16.67.1, 16.68.0) | 3.14 | 24 | MariaDB 10.6–11.8 and PostgreSQL 15–18 | tag `v2.3.0` |
| 2.2.x | v16 | 3.14 | 24 | MariaDB 10.6–11.8 | tag `v2.2.0` |
| 1.1.0 | v15 | 3.10–3.12 | 18/20 | MariaDB 10.6+ | tag `v1.1.0` |

ERPNext is **not** required. Siraj-Research (`v2.14.0` minimum, latest tested) is **required** for geographic data and raster tiles in 3.0.x.

## Quality

Every pull request and every push to `main` runs:

- the full bench suite on MariaDB 11.8 and on PostgreSQL 18 and 15, on Frappe `v16.62.2`, on `version-16`, and with Siraj-Research installed (CI fails if fewer than 500 app tests are discovered);
- backup, restore, uninstall and a second installation on both databases;
- a **real v15 → v16 upgrade** on both databases: backup, restore, migrate, then a comparison of the records, Dock/Sidebar sync, workers, simultaneous requests and a headless browser in English and Arabic — including the setup checklist and the archive map's tour. On MariaDB also the v2.2.0 credential migration, scheduler and REST;
- on pull requests also Semgrep with Frappe's rules, Ruff, ESLint, Prettier and a check of Shapely and the bundled Leaflet for known vulnerabilities, which runs every week as well.

The offline subset runs anywhere:

```bash
python -m unittest camera_archive_management.geo.test_tile_cache camera_archive_management.geo.test_geometry \
  camera_archive_management.geo.test_natural_earth camera_archive_management.camera_archive_management.test_doctype_interface \
  camera_archive_management.camera_archive_management.test_release -v
```

## Getting help

Collect the sanitized diagnostics bundle and attach it to an issue (see [Operations §6](docs/operations.md#6-diagnostics-bundle)):

```bash
cd ~/frappe-bench
bash apps/camera_archive_management/.github/scripts/collect_diagnostics.sh --bench . --site <your-site>
```

Security issues: please follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Data notes

Reference catalogs (camera and vehicle types) are seeded additively and never overwrite your records. Synthetic demo data is never created by install or migrate. Natural Earth outlines are generalized cartography, not legal or cadastral boundaries; import authoritative data with its licence and attribution into Siraj Research.

## License

MIT. See [license.txt](license.txt). Bundled third-party assets keep their own licences: [NOTICE](camera_archive_management/public/vendor/NOTICE.md) and [data/README.md](camera_archive_management/data/README.md).
