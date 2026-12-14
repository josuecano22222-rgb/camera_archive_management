# 04 — Routine operations, statistics, privacy, and recovery

## A useful review cadence

Set a cadence appropriate to operational volume and legal obligations:

- **Daily or per shift:** inspect camera status changes, movement timestamps/direction, and location exceptions that affect active operations.
- **Weekly:** use Camera Coverage, Vehicle Movement Timeline, and Geo Location Quality to resolve gaps and stale/inconsistent records.
- **At the approved retention interval:** review obsolete records through the organization's authorized deletion/retention procedure. A dashboard is not a deletion approval.

## Interpret dashboard statistics carefully

Number Cards count documents visible under the current user's read permissions. Filtered cards report Active Cameras. Charts show distributions by camera status/area, movement direction, and vehicle type, plus the daily movement trend. The daily movement chart uses the event detection time.

A chart count is not an independent audit. Missing records, role-limited visibility, delayed workers, duplicate source events, or the wrong timezone can distort a trend. Compare the aggregate with the report and source records; investigate a sudden jump or drop instead of inferring a cause from the graph alone.

## Privacy and security checklist

- Assign only the CAM roles needed for each job; test with a non-System-Manager account.
- Camera credential fields are plain-text Data values restricted to System Managers. Preserve the original site's `encryption_key` for legacy migration and other Frappe-encrypted data; protect database backups as plaintext-secret material. Map payloads and portable Camera bundles omit credential values.
- Treat movement histories, image attachments, and precise locations as potentially sensitive. Follow purpose limitation, retention, access logging, and legal hold rules.
- Online geocoding and tile requests may disclose locations to a third party. Keep integrations disabled until reviewed, and document the provider and data-flow approval.
- Use private files for sensitive dataset GeoJSON as required by the DocType validation. Never publish secret-bearing storage references.
- Preserve provenance and audit history. Do not overwrite source facts to make dashboard totals or reports look tidy.

## Troubleshooting guide

- **Checklist missing:** System Settings → Enable Onboarding must be on; reload Desk; confirm the user has a CAM role and read access to the workspace.
- **Create step unavailable:** the onboarding entry does not grant access. Ask an administrator to assign the appropriate role rather than weakening DocType permissions.
- **Workspace card is blank:** verify the Number Card imported during migrate, the linked DocType is readable, and the user's role can read its source records. Check the browser/server logs for import or permission errors.
- **Map point absent or ambiguous:** verify coordinate order, signs, exact source values, active dataset coverage, and Geo Location Quality. Do not round coordinates to work around a mismatch.
- **Credential values unavailable:** only System Managers can read or update credential fields. Values are plain text in the restricted Camera columns; if legacy values were not recovered during migration, keep the site in maintenance and restore the original `encryption_key` before retrying the migration.
- **Unexpected movement pattern:** validate time zone, camera clock, direction, duplicate events, and data completeness before treating it as a real route.

## Safe deployment sequence

Take the normal database/files backup and follow change approval before production updates. On an already-installed site, update to the latest `main` (fast-forward only), migrate, rebuild and clear cache. The full procedure, including dirty trees and rollback, is in [docs/upgrading.md](../../../docs/upgrading.md#4-updating-within-2x):

```bash
APP=apps/camera_archive_management; REMOTE=$(git -C "$APP" remote | head -1)
git -C "$APP" fetch "$REMOTE" main --tags && git -C "$APP" merge --ff-only "$REMOTE/main"
bench --site <your-site> migrate
bench build --app camera_archive_management
bench --site <your-site> clear-cache
```

The migration imports app-owned Number Card JSON idempotently and refreshes standard Dashboard Chart fixtures and onboarding records. Validate the workspace and checklist in Desk after migration. Do not run `install-app` again on an already-installed site.
