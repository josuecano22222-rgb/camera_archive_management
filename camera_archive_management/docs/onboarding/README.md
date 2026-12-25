# Camera Archive Management — guided onboarding

**العربية:** [دليل التهيئة باللغة العربية](../ar/onboarding/README.md)

This guide follows the native Frappe **Module Onboarding → Onboarding Step** framework, as implemented in the public Siraj-Research app. The in-app checklist is called **Camera Archive Management Setup** and is embedded in the Camera Archive Management workspace. It walks from geographic and classification reference data to a camera, a vehicle, and a verified movement observation. The JSON records live under `camera_archive_management/camera_archive_management/module_onboarding/` and `onboarding_step/`; the checklist floats in the corner of the workspace ([The floating panel](#the-floating-panel)) and tests verify every step target.

## Show the checklist

Frappe v16 hides onboarding when the global **Enable Onboarding** setting is off. A System Manager should open **System Settings**, enable **Enable Onboarding**, and save. This app deliberately does not toggle that global setting during installation: doing so could also expose onboarding flows belonging to other apps. Reload Desk and open `/desk/camera-archive-management`: the checklist arrives as a card in the bottom-right corner, and a small pill in the corner brings it back after it has been dismissed.

The checklist is shown to System Manager, CAM Operator, CAM Archive Manager, and CAM Geo Administrator. Read-only CAM Viewer and CAM Analyst roles still use the workspace, live cards, charts, and reports; the create-heavy setup checklist is not shown to them. Some steps are marked optional because permissions are intentionally split across geo and operations roles. The onboarding checklist does not grant permissions. Ask a System Manager to assign the minimum needed CAM roles before starting:

| Role | Typical work |
|---|---|
| CAM Viewer | Read workspace, map, reports, and records |
| CAM Operator | Maintain camera/vehicle/event operational records |
| CAM Analyst | Review authorized reports and movement data |
| CAM Archive Manager | Maintain the camera registry and movement records |
| CAM Geo Administrator | Maintain geographic datasets, areas, and boundaries |
| System Manager | Site-wide configuration and restricted credential profile metadata |

Camera username, password, and secondary-secret values are plain-text Data fields restricted to System Managers. Preserve the original site's `encryption_key` for legacy migration and other Frappe-encrypted values; protect database backups. Map payloads and portable Camera bundles omit all credential values.

## Recommended sequence

1. **Workspace and access** — identify the responsible operator, analyst, archive manager, and geo administrator.
2. **Geographic settings and source** — decide whether local/offline data is required; review the active dataset, tile policy, online geocoder, and source licensing. The Motion Events tab holds the default event importance and nearby-camera alert radius.
3. **Geographic reference data** — register a dataset, build administrative areas, then import/verify boundary geometry. The install includes generalized Natural Earth country outlines only; these are not legal boundaries or detailed local coverage.
4. **Operational taxonomies and localities** — create the Country → CAM Governorate → CAM City → CAM Street chain for deployed locations, then Camera Areas, Camera Types, and Vehicle Types. The locality links are distinct from Geo Admin Area jurisdiction records. The app seeds missing core camera/vehicle classifications additively and preserves local changes.
5. **Inventory** — register the camera with precise coordinates and provenance; select its Country/Governorate/City/Street from the linked catalogs. Credential fields are plain-text Data restricted to System Managers; preserve the site's original `encryption_key` for migration and other Frappe-encrypted data, and protect database backups. Add vehicle identities only when supported and authorized.
6. **Observation** — record a movement event with accurate time/direction; link it to a vehicle only when supported by the observation.
7. **Quality loop** — inspect the map, Camera Coverage, Vehicle Movement Timeline, and Geo Location Quality reports. Fix issues in the source records and re-run the relevant report.

Detailed notes: [01 — Geographic reference data](01-reference-data.md), [02 — Camera registry](02-camera-registry.md), [03 — Movements](03-movements.md), and [04 — Operations and privacy](04-operations.md).

## Guided tours

Two Form Tours coach the forms where a mistake is expensive, and one UI tour explains the map page. They are standard records under `form_tour/`, so `bench migrate` ships them and updating the app updates them; nothing has to be created by hand on a site.

| Tour | Starts from | Fields or elements |
|---|---|---|
| **Register a camera** | The *Register a camera* step, button *Register Camera* | name, type, area, latitude, location source, view on/off, bearing, view source |
| **Record a motion event** | The *Record a vehicle movement event* step, button *Record a movement* | camera, entry/exit, detected at, vehicle, confidence, evidence file, notes |
| **Camera archive map tour** | Opening `/desk/camera-archive-map` | filters, basemap, tile-source badge, tools, the saved snapshot, counts |

The two form tours start from the checklist, not on every form load: an operator who does not want coaching is never interrupted. The map tour is Frappe's own UI tour, so it opens once per user on that page until it is finished or skipped, and then stays away.

What the tours say, and why it matters:

- The camera tour points out that a position must keep the source's precision and that a *field of view* is an estimate from bearing, width and range — not proof of what the camera sees.
- The motion event tour points out that the camera snapshots the context at the moment of recording, that a doubtful vehicle link should stay doubtful, and that a held event cannot be rewritten.
- The map tour names the badge that says where the tiles came from — `local`, `cache`, `external`, `grid` or `none`. A map that needed the internet says so; a map drawn from local files or the coordinate grid says that instead. No tour description links to an external site, and the app ships no video steps.

The tour's tooltip is Frappe's own driver: a title, the instruction, and **Back** / **Next** (the map tour also has **Skip**). It draws no step counter, so where somebody is in the journey is the checklist's own progress bar behind it — the card steps aside while a tour is on screen and returns when the tour ends.

Replay or reset a tour from the desk, with `Form Tour` open for editing (System Manager):

- **Show Tour** (on *Register a camera* or *Record a motion event*) opens the form and starts the tour again for you.
- **Reset** (on *Camera archive map tour*) clears that tour's progress for every user, so each of them sees it once more. It calls `frappe.desk.doctype.form_tour.form_tour.reset_tour` and touches only that tour's key in *User → Onboarding Status*.

## The floating panel

The checklist is a card in the bottom-right corner of `/desk/camera-archive-management`, not a row inside the workspace. It shows the onboarding's title and subtitle, a progress bar with the count of finished steps, and every step with its state and a one-line summary. The step to do next is marked with its own background and a **Start Step** button; opening any step shows its full instructions and its action.

| Control | What it does |
|---|---|
| **Start Step** | Runs the step: opens the form (with its guided tour when one is attached), the settings page, the report or the page |
| **Skip** (on the open step) | Skips that step for the whole site |
| **Skip all** | Skips every open step, after a confirmation |
| **Hide for a day** | Puts the card away for 24 hours in this browser |
| **Collapse** (chevron) | Keeps the header line only, with the count |
| **Close** (×) | Dismisses the card and leaves a small pill in the corner; the pill brings it back |
| **Done** | Appears with the onboarding's closing message once every step is done or skipped, and closes the card |

Progress and completion belong to the site, as they do for Frappe's own onboarding: a step is ticked when its work is really done — a Camera saved, a movement event recorded, an active dataset saved — and the server refuses a tick for a step whose work is missing. Skipping and hiding are per user and per browser; collapsing, dismissing and hiding never mark anything.

The panel ships as `public/js/camera_onboarding_panel.js` and `public/css/camera_onboarding_panel.css` (registered in `hooks.py`), reads the standard **Module Onboarding** record, and honours **System Settings → Enable Onboarding** and the onboarding's own role list, so a site that keeps onboarding off sees nothing and the desk is unchanged. It requests nothing outside the site, and it is laid out with logical offsets, so in Arabic it sits in the bottom-left corner.

### Reusing it in another project

The component does not know this app: point it at any Module Onboarding and the routes it belongs on.

```js
frappe.cam_onboarding.start({
	onboarding: "Stock Setup", // a Module Onboarding record
	routes: ["stock", "stock-reports"],
});
```

Step names, descriptions and order come from the Module Onboarding; the completion rule comes from each step's action (`Create Entry`, `Update Settings`, `View Report`, `Go to Page`, `View Docs`, `Show Form Tour`, `Complete Onboarding`); and a guided tour comes from the Form Tour named on the step, with `show_form_tour` set. Giving a step a tour therefore needs no JavaScript: it is a `Form Tour` record plus two fields on the step.

### Why the workspace has no inline checklist

Frappe's onboarding block scrolls away with the workspace, cannot be put aside while somebody works, and repeated the same list in a second place once the panel existed. The block was removed from the workspace's content; the `module_onboarding` link stays, so the workspace still names its checklist. A site that prefers the inline block can add it back in **Workspace → Customize** (add an *Onboarding* block and pick *Camera Archive Management Setup*); both surfaces read the same records, so ticking a step in one updates the other.

## How to read the live dashboard

The workspace includes five live Number Cards: total/active cameras, camera areas, recorded movements, and registered vehicles. The charts cover camera status, daily movements, Entry/Exit direction, vehicle type, and cameras by area.

These are triage indicators, not evidence by themselves. A zero can mean no records, insufficient permission, or an incomplete import; charts aggregate records visible to the current user. Always drill into the source list/report, verify date/time zones and source coverage, and account for role permissions before making operational conclusions.

## Safe update and verification commands

Updates track the `main` branch (release tags `v2.x.y`). The full procedure, including dirty working trees, the pre-release branch and rollback, is in [docs/upgrading.md](../../../docs/upgrading.md). In short, from the bench directory with a clean app tree and a fresh backup:

```bash
cd ~/frappe-bench
SITE=<your-site>
APP=apps/camera_archive_management
REMOTE=$(git -C "$APP" remote | head -1)      # bench get-app names it "upstream"
bench --site "$SITE" backup --with-files
git -C "$APP" status --short                  # must be empty; otherwise see upgrading.md §6
git -C "$APP" fetch "$REMOTE" main --tags
git -C "$APP" switch main 2>/dev/null || git -C "$APP" switch -c main --track "$REMOTE/main"
git -C "$APP" merge --ff-only "$REMOTE/main"
bench --site "$SITE" migrate
bench build --app camera_archive_management
bench --site "$SITE" clear-cache
```

For a fresh site, install instead (never repeat `install-app` on an installed site):

```bash
bench get-app --branch main https://github.com/josuecano22222-rgb/camera_archive_management
bench --site "$SITE" install-app camera_archive_management
```

To check the packaged JSON and static workspace references without a live site, run from the repository root:

```bash
python -m unittest camera_archive_management.camera_archive_management.test_workspace -v
python -m compileall -q camera_archive_management
```

A static test is not a substitute for clicking the onboarding flow in a running Frappe site with the actual Desk roles, site data, and browser. Confirm `Enable Onboarding`, role visibility, create/save actions, chart results, and report routes in the target site after migration.
