# Security policy

## Supported versions

| Version | Frappe | Status |
|---|---|---|
| 2.x | v16 | Supported: security fixes in the latest release |
| 1.1.x | v15 | No new features; security fixes at the maintainer's discretion. Plan the upgrade to 2.x |
| < 1.1 | — | Unsupported |

## Reporting a vulnerability

Please report privately; **do not open a public issue** with exploit details.

1. If the repository's **Security → Report a vulnerability** button is available, use it (GitHub private vulnerability reporting).
2. Otherwise, e-mail the maintainer address listed under `authors` in [`pyproject.toml`](pyproject.toml), with the subject `SECURITY: camera_archive_management`.

Include the affected version (`bench version`), the Frappe version, steps to reproduce and the impact. Remove secrets, personal data and real camera locations from anything you send. The app's diagnostics bundle is redacted for exactly this purpose (`docs/operations.md` §6), but review it before sending.

The maintainer aims to acknowledge reports promptly. Fixes are released as patch versions and noted in [CHANGELOG.md](CHANGELOG.md).

How the app protects data, and the hardening checklist for operators, are described in [docs/security.md](docs/security.md).
