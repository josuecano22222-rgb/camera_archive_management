# Installing Camera Archive Management from scratch with `bench`

This guide takes a clean Linux machine to a working site with Camera Archive Management **3.0.0** on **Frappe v16**. It covers a development bench, a production bench (nginx + supervisor), and a container image. The Frappe v16 baseline is `v16.62.2`; Siraj Research `v2.14.0` is required.

> Already running the app? You are upgrading, not installing. Use [upgrading.md](upgrading.md).
>
> **Credential security:** Camera credential values are plain-text Data columns restricted to System Managers at field permission level 1. The migration requires the original site `encryption_key` to recover any legacy encrypted values; preserve it and protect database backups as plaintext-secret material. See [Security](security.md).

- [1. What you are installing](#1-what-you-are-installing)
- [2. Requirements](#2-requirements)
- [3. Prepare the operating system](#3-prepare-the-operating-system)
- [4. MariaDB](#4-mariadb) (or [PostgreSQL](databases.md#2-a-site-on-postgresql))
- [5. Node.js 24 and Yarn](#5-nodejs-24-and-yarn)
- [6. Python 3.14, uv and bench](#6-python-314-uv-and-bench)
- [7. Create the bench and a site](#7-create-the-bench-and-a-site)
- [8. Install Camera Archive Management](#8-install-camera-archive-management)
- [9. Dependencies and required Siraj](#9-dependencies-and-required-siraj)
- [10. First run and first login](#10-first-run-and-first-login)
- [11. Initial configuration checklist](#11-initial-configuration-checklist)
- [12. Production deployment](#12-production-deployment)
- [13. Container image (frappe_docker)](#13-container-image-frappe_docker)
- [14. Verify the installation](#14-verify-the-installation)
- [15. Uninstalling](#15-uninstalling)
- [16. Installation problems](#16-installation-problems)

---

## 1. What you are installing

```mermaid
flowchart LR
  subgraph bench["~/frappe-bench"]
    F[apps/frappe<br/>version-16] --- C[apps/camera_archive_management<br/>3.0.0]
    F --- S[apps/siraj_research<br/>v2.14.0 required]
    ENV[env/ Python 3.14 venv]
    SITES[sites/&lt;site&gt;/<br/>site_config.json, files]
  end
  DB[(MariaDB 10.6–11.8<br/>or PostgreSQL 15–18)]
  R[(Redis: cache + queue)]
  bench --> DB
  bench --> R
```

| Component | Version for app 3.0.0 | Notes |
|---|---|---|
| Frappe Framework | **v16** (`version-16` branch). Tested baseline `v16.62.2` | ERPNext is **not** needed. Siraj Research is required. Frappe v15 sites use app release `v1.1.0` before upgrading. |
| Python | **3.14** | Frappe v16 declares `requires-python = ">=3.14,<3.15"`. |
| Node.js | **24** or newer | Frappe v16 declares `engines.node >= 24`. |
| Yarn | 1.x (classic) | bench runs `yarn install` for each app. |
| MariaDB | 10.6 – 11.8 | The range Frappe v16 accepts without a warning. CI runs on **11.8**. |
| or PostgreSQL | 15 – 18 | Works from the release after 2.2.0. Frappe v16 calls it experimental: see [databases.md](databases.md). |
| Redis | 6 or newer | Used for cache and background queues. bench starts its own instances. |
| frappe-bench | 5.x (5.31.1 at release) | Uses `uv` for Python environments by default. |
| Siraj-Research | `v2.14.0` (required) | Geographic datasets, boundaries, gazetteer, reverse geocoding and raster tiles; install on the Bench and the site. |
| shapely | `>=2,<3` (required) | Geometry and Siraj reverse resolution; installed by Bench requirements. |

**Supported operating systems.** Ubuntu 24.04 LTS and Debian 12/13 are what this guide uses. macOS works for development with Homebrew equivalents. Windows users should use WSL 2 with Ubuntu 24.04.

**Sizing (guidance).** 2 vCPU / 4 GB RAM / 20 GB disk for development or a small office site. Large imported boundary datasets (Geo Dataset imports) are memory-intensive on the `long` worker; give production 8 GB or more.

## 2. Requirements

You need:

- a non-root Linux user with `sudo` (bench refuses to run as root). The commands below assume the user `frappe` and the bench directory `~/frappe-bench`.
- outbound HTTPS to `github.com`, `pypi.org`, `files.pythonhosted.org` and `registry.npmjs.org` while installing.
- a DNS name for production (for example `cam.example.com`). For development, `cam.localhost` works without DNS.

```bash
# as root, once, if the user does not exist yet
adduser frappe && usermod -aG sudo frappe
su - frappe
```

## 3. Prepare the operating system

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git curl ca-certificates build-essential pkg-config \
  redis-server cron xvfb libfontconfig1 software-properties-common
```

- `redis-server` provides the binary bench uses. bench runs its **own** Redis processes on ports 13000 (cache) and 11000 (queue), so the system service on 6379 can stay as it is.
- `xvfb` and `libfontconfig1` are only needed for PDF generation by Frappe itself. This app does not print PDFs.

Set the timezone the site will use (Frappe stores it per site, but logs use the OS clock):

```bash
sudo timedatectl set-timezone Europe/Amsterdam   # adapt
```

## 4. MariaDB

This guide uses MariaDB, which is Frappe's standard database. For PostgreSQL follow [databases.md §2](databases.md#2-a-site-on-postgresql) here and in §7.2, and the rest of this guide unchanged.

### 4.1 Install

**Option A, distribution packages** (Ubuntu 24.04 and Debian 12 ship 10.11, which is inside the supported range):

```bash
sudo apt install -y mariadb-server mariadb-client
```

**Option B, MariaDB 11.8 LTS** (the version this app's CI runs), from MariaDB's official repository:

```bash
curl -LsS https://r.mariadb.com/downloads/mariadb_repo_setup \
  | sudo bash -s -- --mariadb-server-version="mariadb-11.8"
sudo apt update && sudo apt install -y mariadb-server mariadb-client
```

### 4.2 Character set

Frappe requires `utf8mb4`. Create `/etc/mysql/mariadb.conf.d/99-frappe.cnf`:

```ini
[mysqld]
character-set-server = utf8mb4
collation-server     = utf8mb4_unicode_ci

[mysql]
default-character-set = utf8mb4
```

```bash
sudo systemctl restart mariadb
sudo mariadb -e "SHOW VARIABLES LIKE 'character_set_server'; SHOW VARIABLES LIKE 'collation_server';"
```

### 4.3 Root password

`bench new-site` connects as the database root user with a password. Keep socket login for `sudo mariadb` and add a password:

```bash
read -rsp "New MariaDB root password: " DBROOT; echo
sudo mariadb -e "ALTER USER 'root'@'localhost' IDENTIFIED VIA unix_socket OR mysql_native_password USING PASSWORD('${DBROOT}'); FLUSH PRIVILEGES;"
mariadb -u root -p"${DBROOT}" -e "SELECT VERSION();"
```

Store this password in your password manager. bench only needs it to create or drop sites.

## 5. Node.js 24 and Yarn

Install Node through nvm, as your bench user (not root):

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.41.0/install.sh | bash
source ~/.nvm/nvm.sh
nvm install 24
nvm alias default 24
npm install -g yarn
node --version    # v24.x
yarn --version    # 1.22.x
```

## 6. Python 3.14, uv and bench

bench uses [uv](https://docs.astral.sh/uv/) to create the bench's virtual environment (disable with `BENCH_DISABLE_UV=1`). uv can also install Python 3.14 without touching the system Python:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env          # or open a new shell
uv python install 3.14
uv python find 3.14              # prints the interpreter path used below
uv tool install frappe-bench
bench --version                  # 5.x
```

If `bench` is not found, add `~/.local/bin` to your `PATH` (`uv tool update-shell`).

## 7. Create the bench and a site

### 7.1 Initialise the bench with Frappe v16

```bash
cd ~
bench init frappe-bench \
  --frappe-branch version-16 \
  --python "$(uv python find 3.14)"
cd ~/frappe-bench
```

- To pin an exact framework release, pass a tag instead: `--frappe-branch v16.63.1`.
- Use `--dev` for a development bench. It enables developer mode and installs development dependencies.
- `bench init` builds Frappe's assets, which takes a few minutes.

> **Run every later `bench` command from `~/frappe-bench`.** Most "command not found" or "not a bench directory" errors come from running bench inside `apps/…`.

### 7.2 Create a site

```bash
bench new-site cam.localhost \
  --db-root-password "${DBROOT}" \
  --admin-password '<choose-an-Administrator-password>'
bench use cam.localhost          # makes it the default site for this bench
```

For production, name the site after its DNS name (`cam.example.com`). The site name becomes the directory `sites/<site>/`, and is matched against the HTTP `Host` header when DNS multitenancy is on.

## 8. Install Camera Archive Management

```bash
cd ~/frappe-bench
bench get-app --branch v2.14.0 https://github.com/josuecano22222-rgb/Siraj-Research.git
bench get-app --branch v3.0.0 https://github.com/josuecano22222-rgb/camera_archive_management.git
bench --site cam.localhost install-app siraj_research
bench --site cam.localhost install-app camera_archive_management
bench --site cam.localhost migrate
bench build
bench --site cam.localhost clear-cache
```

What happens:

1. `get-app` clones the repository to `apps/camera_archive_management`, installs it into `env/`, and builds its assets. bench names the git remote **`upstream`**, not `origin`.
2. `install-app` creates the 19 DocTypes (3 of them child tables), the 5 CAM roles, the workspace, the module sidebar, the dock entry, reports, number cards, dashboard charts and the onboarding checklist.
3. `migrate` runs the `after_migrate` hooks. These seed the additive camera and vehicle classifications and import the Number Cards. Geographic data is owned by Siraj; configure its active boundary and gazetteer datasets in Siraj Geo Settings. Reference data is only *added*, never overwritten. The Number Cards are standard records: every `migrate` resets them to the shipped version, so copy a card before you change it.

**Choosing a ref**

| `--branch` | Use it when |
|---|---|
| `main` | You want the current release line, updated with `git merge --ff-only`. Recommended. |
| `v3.0.0` | Pin the current release. The checkout is a detached tag. To update, switch to a newer tag ([upgrading.md §4](upgrading.md#4-updating-within-2x)). |
| `v1.1.0` | You are on **Frappe v15**. This is the last v15 release. |

No sample records are created. The optional synthetic demo is described in [§10.3](#103-optional-synthetic-demo-data).

<a id="9-optional-components"></a>

## 9. Dependencies and required Siraj

### 9.1 Geometry dependencies

`shapely>=2,<3` is installed by Bench requirements. Camera does not declare `pyproj` or `pyogrio`; if you need Siraj's optional import formats, consult Siraj's own documentation and install its dependencies separately.

### 9.2 Siraj-Research (required geography and raster service)

```bash
cd ~/frappe-bench
bench get-app --branch v2.14.0 https://github.com/josuecano22222-rgb/Siraj-Research.git
bench --site cam.localhost install-app siraj_research
bench --site cam.localhost migrate
bench --site cam.localhost execute camera_archive_management.api.tiles.companion_status
# {"installed": true, "importable": true, "missing": [], "contract_ok": true, "version_ok": true, ...}
```

Camera Archive Management delegates reference searches, reverse lookups, Natural Earth and raster tiles to Siraj. Configure enabled layers and fetching only in Siraj's **Geo Settings**; its `local` layer requires no provider. See [configuration.md §5](configuration.md#5-siraj-research-tile-companion-required).

## 10. First run and first login

### 10.1 Development server

```bash
cd ~/frappe-bench
bench start
```

`bench start` runs the web server (port 8000), the socket.io server, Redis, the scheduler and the workers in one terminal. Open <http://cam.localhost:8000>; most browsers resolve `*.localhost` to 127.0.0.1. If yours doesn't, run `bench --site cam.localhost add-to-hosts`.

Log in as `Administrator` with the password from §7.2. The app is on the apps screen and opens at **`/desk/camera-archive-management`**. The dock entry *Camera Archive* opens the module sidebar.

### 10.2 Create real users

Give every person the narrowest CAM role they need ([configuration.md §2](configuration.md#2-roles-and-permissions)):

```bash
bench --site cam.localhost add-user operator@example.com \
  --first-name Olga --user-type "System User" --add-role "CAM Operator"
bench --site cam.localhost add-user analyst@example.com \
  --first-name Ali --user-type "System User" --add-role "CAM Analyst"
```

### 10.3 Optional synthetic demo data

The demo is fictional (12 cameras, 8 vehicles, 72 movement events around Amsterdam), tagged `CAM-MAP-V1-DEMO`, and hidden from the map unless the synthetic-data toggle is selected. It requires an explicit per-site opt-in:

```bash
bench --site cam.localhost set-config camera_archive_allow_demo_data true --parse
bench --site cam.localhost execute camera_archive_management.setup.demo_data.create_demo_scenario
# remove it again (only demo-owned records and files are deleted)
bench --site cam.localhost execute camera_archive_management.setup.demo_data.delete_demo_scenario
bench --site cam.localhost set-config camera_archive_allow_demo_data false --parse
```

Never enable this on a production site that real operators use.

## 11. Initial configuration checklist

1. **System Settings → Enable Onboarding.** Frappe v16 hides onboarding while this is off. The app deliberately does not change this global setting. The *Camera Archive Management Setup* checklist then appears on the workspace.
2. **CAM Geo Settings:** review the active dataset, search radius, ambiguity threshold, motion-event defaults and nearby-camera alerts. Online geocoding and online tiles are **off** by default; keep them off until reviewed ([configuration.md §3](configuration.md#3-cam-geo-settings)).
3. **Reference data:** Country → CAM Governorate → CAM City → CAM Street (operational hierarchy), Camera Types, Vehicle Types. The seeded classifications are a starting point; edit them freely.
4. **Geography:** import your administrative boundaries as a **Geo Dataset** (a private GeoJSON FeatureCollection with license and attribution). Follow [user-guide.md §6](user-guide.md#6-geographic-data).
5. **Cameras, vehicles, motion events:** follow the onboarding guide in [`camera_archive_management/docs/onboarding/`](../camera_archive_management/docs/onboarding/README.md).

## 12. Production deployment

Run these steps on a dedicated server with the DNS name already pointing at it.

### 12.1 Site and bench settings

```bash
cd ~/frappe-bench
bench new-site cam.example.com --db-root-password "${DBROOT}" --admin-password '<strong-password>'
bench --site cam.example.com install-app camera_archive_management
bench --site cam.example.com migrate
bench config dns_multitenant on
bench --site cam.example.com enable-scheduler
bench --site cam.example.com set-maintenance-mode off
```

### 12.2 nginx + supervisor

`bench setup production` installs missing prerequisites with the interpreter bench runs under, and a uv-installed bench has no `pip`. Install the prerequisites from the distribution first, then let bench write the configuration:

```bash
sudo apt install -y nginx supervisor fail2ban ansible
sudo "$(command -v bench)" setup production "$USER" --yes
sudo supervisorctl status            # frappe-bench-web, -workers, -redis … RUNNING
```

This creates `/etc/supervisor/conf.d/frappe-bench.conf` (gunicorn web, socket.io, workers for the `default`, `short` and `long` queues, the scheduler and Redis) and `/etc/nginx/conf.d/frappe-bench.conf`. The app enqueues Geo Dataset imports and bulk camera location resolution on the **`long`** queue, so keep at least one long worker running.

### 12.3 HTTPS

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d cam.example.com
```

(bench's own `bench setup lets-encrypt cam.example.com` is an alternative.)

### 12.4 Backups

`bench init` (without `--no-backups`) installs a cron job that runs `bench --site all backup` every six hours. That covers the **database only**; add files backups and make sure everything leaves the machine:

```bash
bench --site cam.example.com backup --with-files       # on demand
ls -lh sites/cam.example.com/private/backups/
```

Back up `sites/cam.example.com/site_config.json` together with the database. The original `encryption_key` is required during migration to decrypt legacy Camera Password values and remains required for other Frappe-encrypted data. New Camera credential Data columns are plaintext, so protect database backups accordingly. Do not change or remove the key during upgrade. See [operations.md §3](operations.md#3-backups-and-restore) and [Security](security.md).

## 13. Container image (frappe_docker)

To bake the app into a production image, follow frappe_docker's *build setup* procedure with this `apps.json`:

```json
[
  { "url": "https://github.com/josuecano22222-rgb/Siraj-Research", "branch": "v2.14.0" },
  { "url": "https://github.com/josuecano22222-rgb/camera_archive_management", "branch": "v3.0.0" }
]
```

```bash
git clone https://github.com/frappe/frappe_docker && cd frappe_docker
# save the apps.json above in the repository root
docker build \
  --build-arg=FRAPPE_PATH=https://github.com/frappe/frappe \
  --build-arg=FRAPPE_BRANCH=version-16 \
  --secret=id=apps_json,src=apps.json \
  --tag=camera-archive:3.0.0 \
  --file=images/layered/Containerfile .
```

`apps.json` is passed as a BuildKit **secret**, as frappe_docker requires, so tokens for private forks never end up in image history. Then deploy with frappe_docker's compose files and run `bench --site <site> install-app camera_archive_management` inside the backend container. Add `shapely` to the image only if you need it.

## 14. Verify the installation

```bash
cd ~/frappe-bench
bench version | grep -E "^(frappe|siraj_research|camera_archive_management) "     # frappe 16.x, siraj_research 2.14.0, camera_archive_management 3.0.0
bench --site cam.localhost list-apps
bench doctor                                                          # "Workers online" >= 1 (production / bench start)
bench --site cam.localhost execute frappe.db.count --args '["Sidebar Item", {"parent": "Camera Archive Management"}]'   # 6 (the shipped layout; edits in the sidebar editor create a separate Custom Sidebar)
bench --site cam.localhost execute camera_archive_management.api.tiles.companion_status
```

In the browser:

- `/desk/camera-archive-management` shows the setup checklist as a card in the bottom-right corner (when **Enable Onboarding** is on), 6 number cards, 5 charts, 16 shortcuts and 2 quick lists.
- The sidebar shows *Home*, then *Camera*, *Camera Account*, *Motion Event* and *CAM Vehicle* under *Operations*. The dock opens the other sidebars.
- `/desk/camera-archive-map` draws the map. On an empty site it shows the Natural Earth country outlines.
- Switch your user's language to **Arabic** and reload: the desk turns right-to-left and the sidebar, workspace and reports are translated.

Running the app's automated tests on a disposable site is described in [development.md](development.md#4-tests).

## 15. Uninstalling

```bash
bench --site cam.localhost backup --with-files
bench --site cam.localhost uninstall-app camera_archive_management   # deletes the app's DocTypes and their data
bench remove-app camera_archive_management                          # removes it from the bench (all sites must be uninstalled first)
```

Do you want to install it again on the same site? Run `bench --site cam.localhost migrate` in between. Frappe removes the dock of an uninstalled app only then, and would otherwise leave the new one empty.

## 16. Installation problems

| Symptom | Cause and fix |
|---|---|
| `bench get-app` without `--branch` installed an old version | A plain `get-app` clones the repository's default branch. Pass `--branch main` (or a tag). To fix an existing clone, see [upgrading.md §5](upgrading.md#5-switching-an-existing-clone-to-main). |
| `requires-python >=3.14` / `No interpreter found` during `bench init` | Pass `--python "$(uv python find 3.14)"`. Frappe v16 does not run on 3.12/3.13. |
| `The engine "node" is incompatible` | `nvm use 24` in the shell that runs bench. `nvm alias default 24` keeps it. |
| `Access denied for user 'root'@'localhost'` on `new-site` | Root has no password yet: see §4.3. |
| `Incorrect string value` / collation errors | MariaDB is not using `utf8mb4` (§4.2). Fix the config and recreate the site. |
| `install-app` succeeds but the workspace is empty | Run `bench --site <site> migrate` (seeds reference data and Number Cards), then `bench --site <site> clear-cache`. |
| Sidebar still shows the old automatic list | `bench --site <site> migrate` imports the shipped sidebar. If someone customised it in the desk, open **Manage Camera Archive Management Sidebar** and choose **Reset to Standard**. |
| Geo Dataset stays *Queued* | No worker is consuming the `long` queue. Use `bench start` (dev) or check `sudo supervisorctl status` (production). The daily job re-enqueues stuck imports. |

More in [operations.md §7](operations.md#7-troubleshooting).
