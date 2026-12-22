#!/usr/bin/env bash
# Collect a sanitized diagnostics bundle for camera_archive_management on a Frappe v16 bench.
#
# Produces ./camera_archive_diagnostics.tar.gz plus ./camera_archive_diagnostics.tar.gz.sha256.
# Read-only by default. Optional steps that write to the site only run when their flag is given;
# use a STAGING site for --run-tests and --migrate.
#
#   bash collect_diagnostics.sh --bench ~/frappe-bench --site mysite.local \
#       [--build] [--migrate] [--run-tests] [--lint] [--security] [--smoke http://127.0.0.1:8000] \
#       [--out-dir DIR]
#
#   --build       bench build --app camera_archive_management (rebuilds assets)
#   --migrate     bench --site SITE migrate (changes the database)
#   --run-tests   bench run-tests --app camera_archive_management (creates test records; staging only)
#   --lint        pre-commit run --all-files in the app checkout (needs pre-commit)
#   --security    semgrep (Frappe rules) and pip-audit, if installed
#   --smoke URL   Playwright Chromium smoke test (en + ar); needs SMOKE_PASSWORD in the environment
#   --out-dir DIR where to write the archive (default: current directory)
#
# Never collected: site_config.json / common_site_config.json values, passwords, API keys or
# secrets, cookies, database dumps, uploaded files, or document contents. Logs are passed
# through redaction (credentials, the literal secret values of both config files, e-mail
# addresses, IP addresses). Review README.md and the files before sharing the archive.

set -uo pipefail

APP=camera_archive_management
NAME=camera_archive_diagnostics
BENCH=""
SITE=""
DO_BUILD=0
DO_MIGRATE=0
DO_TESTS=0
DO_LINT=0
DO_SECURITY=0
SMOKE_URL=""
OUT_DIR="$PWD"

usage() { sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
	case "$1" in
		--bench) BENCH=$2; shift 2 ;;
		--site) SITE=$2; shift 2 ;;
		--build) DO_BUILD=1; shift ;;
		--migrate) DO_MIGRATE=1; shift ;;
		--run-tests) DO_TESTS=1; shift ;;
		--lint) DO_LINT=1; shift ;;
		--security) DO_SECURITY=1; shift ;;
		--smoke) SMOKE_URL=$2; shift 2 ;;
		--out-dir) OUT_DIR=$2; shift 2 ;;
		-h|--help) usage; exit 0 ;;
		*) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
	esac
done

[ -n "$BENCH" ] && [ -n "$SITE" ] || { usage >&2; exit 2; }
BENCH=$(cd "$BENCH" && pwd) || { echo "Bench directory not found" >&2; exit 2; }
SITE_DIR="$BENCH/sites/$SITE"
APP_DIR="$BENCH/apps/$APP"
[ -d "$SITE_DIR" ] || { echo "Site $SITE not found in $BENCH/sites" >&2; exit 2; }
[ -d "$APP_DIR" ] || { echo "$APP is not in $BENCH/apps" >&2; exit 2; }
mkdir -p "$OUT_DIR" && OUT_DIR=$(cd "$OUT_DIR" && pwd)

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
D="$WORK/$NAME"
mkdir -p "$D"
SUMMARY="$D/SUMMARY.md"

# ---- Redaction -------------------------------------------------------------------------------
# Literal values of every string in both config files (db_password, encryption_key, redis URLs
# with passwords, mail passwords, ...) are removed wherever they appear, in addition to patterns.
SECRETS_FILE="$WORK/secrets.txt"
: > "$SECRETS_FILE"
for cfg in "$SITE_DIR/site_config.json" "$BENCH/sites/common_site_config.json"; do
	[ -f "$cfg" ] || continue
	"$BENCH/env/bin/python" - "$cfg" >> "$SECRETS_FILE" 2>/dev/null <<'PY'
import json, re, sys
SECRET_KEY = re.compile(r"pass|secret|key|token|auth|credential|dsn|cookie|private", re.I)
CREDENTIALED_URL = re.compile(r"://[^/@\s:]+:[^/@\s]+@")
def walk(value, key=""):
	if isinstance(value, dict):
		for child_key, child in value.items():
			yield from walk(child, str(child_key))
	elif isinstance(value, list):
		for child in value:
			yield from walk(child, key)
	elif isinstance(value, str) and len(value) >= 4 and (SECRET_KEY.search(key) or CREDENTIALED_URL.search(value)):
		yield value
for secret in walk(json.load(open(sys.argv[1]))):
	print(secret)
PY
done

redact() {
	"$BENCH/env/bin/python" -c '
import re, sys
secrets = sorted({line.rstrip("\n") for line in open(sys.argv[1]) if line.strip()}, key=len, reverse=True)
patterns = [
	# Whole header values first, so "Authorization: token key:secret" leaves nothing behind.
	(re.compile(r"(?i)\b((?:proxy-)?authorization|cookie|set-cookie|x-frappe-csrf-token)(\"?\s*[:=]\s*).*"), r"\1\2<redacted>"),
	(re.compile(r"(?i)\b(token|bearer|basic)\s+[A-Za-z0-9._~+/=:-]{8,}"), r"\1 <redacted>"),
	(re.compile(r"(?i)(\"?(?:password|passwd|pwd|secret|api_key|api_secret|token|sid|encryption_key|db_password|admin_password)\"?\s*[:=]\s*)(\"[^\"]*\"|[^\s,}]+)"), r"\1<redacted>"),
	(re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/@\s:]+:[^/@\s]+@"), r"\1<redacted>@"),
	(re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "<redacted private key>"),
	(re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
	(re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
]
text = sys.stdin.read()
for secret in secrets:
	text = text.replace(secret, "<redacted>")
for pattern, repl in patterns:
	text = pattern.sub(repl, text)
sys.stdout.write(text)
' "$SECRETS_FILE"
}

{
	echo "# $APP diagnostics"
	echo
	echo "- Collected (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
	echo "- Site: \`$SITE\`"
	echo "- Flags: build=$DO_BUILD migrate=$DO_MIGRATE run-tests=$DO_TESTS lint=$DO_LINT security=$DO_SECURITY smoke=${SMOKE_URL:+yes}"
	echo
	echo "| Step | Exit | File |"
	echo "|---|---|---|"
} > "$SUMMARY"

record() { echo "| $1 | $2 | \`$3\` |" >> "$SUMMARY"; }

# run <title> <file> <command...>: run inside the bench, redact, record the exit code.
run() {
	local title=$1 file=$2 code
	shift 2
	echo "==> $title"
	(cd "$BENCH" && "$@") > "$WORK/raw.log" 2>&1
	code=$?
	redact < "$WORK/raw.log" > "$D/$file"
	record "$title" "$code" "$file"
	return 0
}

# The consoles of MariaDB and PostgreSQL. The statements below are valid in both, apart from the quotes.
sql() { sql_console "$1" 2>&1; }
sql_values() { sql_console "$1" values 2>/dev/null; }
sql_console() {
	local options
	if [ "$DB_TYPE" = postgres ]; then
		options=(postgres -A -F $'\t' -P footer=off ${2:+-t} -c "${1//\`/\"}")
	else
		options=(mariadb ${2:+-N -B} -e "$1")
	fi
	(cd "$BENCH" && bench --site "$SITE" "${options[@]}")
}

# conf_get <key> [default]: non-secret value from site_config.json, falling back to common_site_config.json.
conf_get() {
	"$BENCH/env/bin/python" - "$SITE_DIR/site_config.json" "$BENCH/sites/common_site_config.json" "$1" "${2:-}" <<'PY' 2>/dev/null
import json, sys
site, common, key, default = sys.argv[1:5]
merged = {}
for path in (common, site):
	try:
		merged.update(json.load(open(path)))
	except (OSError, ValueError):
		pass
print(merged.get(key, default))
PY
}

DB_TYPE=$(conf_get db_type mariadb)

conf_flags() {
	for key in developer_mode maintenance_mode pause_scheduler allow_tests; do
		echo "$key=$(conf_get "$key" 0)"
	done
}

# ---- 01 Environment ----------------------------------------------------------------------------
{
	echo "## OS"; uname -srm; (grep -E '^(NAME|VERSION)=' /etc/os-release 2>/dev/null || sw_vers 2>/dev/null)
	echo "## bench CLI"; (cd "$BENCH" && bench --version) 2>&1
	echo "## Installed app versions (bench version)"; (cd "$BENCH" && bench version) 2>&1
	echo "## Apps installed on the site"; (cd "$BENCH" && bench --site "$SITE" list-apps) 2>&1
	echo "## Python (bench env)"; "$BENCH/env/bin/python" --version 2>&1
	echo "## Node / yarn"; node --version 2>&1; yarn --version 2>&1
	echo "## Database client ($DB_TYPE)"; ([ "$DB_TYPE" = postgres ] && psql --version || mariadb --version || mysql --version) 2>&1
	echo "## Database server"; sql "SELECT VERSION()" | tail -n 1
	echo "## Redis"; (redis-server --version || echo "redis-server not on PATH") 2>&1
	echo "## Site config keys (values withheld)"
	"$BENCH/env/bin/python" -c 'import json,sys; print(sorted(json.load(open(sys.argv[1]))))' "$SITE_DIR/site_config.json" 2>&1
	echo "## Mode flags (site_config over common_site_config)"
	conf_flags
} 2>&1 | redact > "$D/01-environment.txt"
record "Environment and versions" - 01-environment.txt

# ---- 02 App checkouts --------------------------------------------------------------------------
{
	for repo in "$BENCH"/apps/*/; do
		[ -d "$repo/.git" ] || continue
		echo "## $(basename "$repo")"
		echo "branch: $(git -C "$repo" rev-parse --abbrev-ref HEAD 2>&1)"
		echo "commit: $(git -C "$repo" log -1 --format='%H %cI %s' 2>&1)"
		echo "upstream: $(git -C "$repo" rev-parse --abbrev-ref '@{upstream}' 2>/dev/null || echo none)"
		echo "ahead/behind: $(git -C "$repo" rev-list --left-right --count '@{upstream}...HEAD' 2>/dev/null || echo n/a)"
		echo "remote: $(git -C "$repo" remote get-url origin 2>/dev/null)"
		echo "modified/untracked files: $(git -C "$repo" status --porcelain 2>/dev/null | wc -l)"
		git -C "$repo" status --porcelain 2>/dev/null | head -30
	done
	echo "## $APP version"; "$BENCH/env/bin/python" -c "import $APP; print($APP.__version__)" 2>&1
	echo "## $APP recent commits"; git -C "$APP_DIR" log -10 --format='%h %cI %s' 2>&1
} 2>&1 | redact > "$D/02-app.txt"
record "App and framework checkouts" - 02-app.txt

# ---- 03 Optional state-changing steps ----------------------------------------------------------
[ "$DO_MIGRATE" = 1 ] && run "bench migrate" 03-migrate.log bench --site "$SITE" migrate
if [ "$DO_BUILD" = 1 ]; then
	run "bench build" 03-build.log bench build --app "$APP"
	run "clear-cache" 03-clear-cache.log bench --site "$SITE" clear-cache
fi

# ---- 04 Database checks (read-only, aggregate counts only) ------------------------------------
{
	echo "## Patch Log entries for $APP"
	sql "SELECT patch, creation FROM \`tabPatch Log\` WHERE patch LIKE '$APP.%' ORDER BY creation"
	echo "## patches.txt entries missing from Patch Log (expected: none)"
	while IFS= read -r patch; do
		case "$patch" in ""|\[*|\#*) continue ;; esac
		found=$(sql_values "SELECT COUNT(*) FROM \`tabPatch Log\` WHERE patch='$patch'")
		[ "$found" = "0" ] && echo "MISSING $patch"
	done < "$APP_DIR/$APP/patches.txt"
	echo "## Row counts"
	for dt in "CAM Vehicle" "Camera" "Camera Area" "Camera Type" "Geo Admin Area" "Geo Boundary" \
		"Geo Boundary Geometry" "Geo Dataset" "Geo Gazetteer Place" "Motion Event" \
		"Motion Event Nearby Camera" "Vehicle Type"; do
		printf '%s\t' "$dt"; sql "SELECT COUNT(*) FROM \`tab$dt\`" | tail -n 1
	done
	echo "## Geo Boundary centroid coverage (with centroid / total)"
	sql "SELECT SUM(CASE WHEN centroid_lat <> '' THEN 1 ELSE 0 END), COUNT(*) FROM \`tabGeo Boundary\`"
	echo "## Geo Dataset import status"
	sql "SELECT import_status, COUNT(*) FROM \`tabGeo Dataset\` GROUP BY import_status"
	echo "## Duplicate DocPerm rows in app DocTypes (expected: none)"
	sql "SELECT parent, role, permlevel, COUNT(*) c FROM \`tabDocPerm\` WHERE parent IN (SELECT name FROM \`tabDocType\` WHERE module='Camera Archive Management') GROUP BY parent, role, permlevel HAVING COUNT(*) > 1"
	echo "## App DocTypes with a non-creation sort_field (expected: none)"
	sql "SELECT name, sort_field FROM \`tabDocType\` WHERE module='Camera Archive Management' AND COALESCE(sort_field,'') NOT IN ('', 'creation')"
	echo "## Workspace, Number Cards, Dashboard Charts, Dock"
	sql "SELECT name, public FROM \`tabWorkspace\` WHERE module='Camera Archive Management'"
	sql "SELECT COUNT(*) number_cards FROM \`tabNumber Card\` WHERE module='Camera Archive Management'"
	sql "SELECT COUNT(*) dashboard_charts FROM \`tabDashboard Chart\` WHERE module='Camera Archive Management'"
	sql "SELECT name, app, standard FROM \`tabDock\` WHERE app='$APP'"
	echo "## File rows referenced by app records that are missing on disk (count only)"
	missing=0
	while IFS=$'\t' read -r url private; do
		[ -n "$url" ] || continue
		base="$SITE_DIR/public"; [ "$private" = "1" ] && base="$SITE_DIR"
		[ -f "$base$url" ] || missing=$((missing + 1))
	done < <(sql_values \
		"SELECT DISTINCT file_url, is_private FROM \`tabFile\` WHERE COALESCE(is_folder,0)=0 AND file_url LIKE '%/files/%' AND attached_to_doctype IN ('Camera','Motion Event','CAM Vehicle','Vehicle Type','Geo Dataset')")
	echo "missing=$missing"
	echo "## Error Log (newest 30; method/title only)"
	sql "SELECT creation, LEFT(method, 140) FROM \`tabError Log\` ORDER BY creation DESC LIMIT 30"
	echo "## Failed Scheduled Job Logs (newest 20)"
	sql "SELECT creation, scheduled_job_type FROM \`tabScheduled Job Log\` WHERE status='Failed' ORDER BY creation DESC LIMIT 20"
} 2>&1 | redact > "$D/04-database.txt"
record "Database checks (aggregates only)" - 04-database.txt

# ---- 05 Runtime: web, workers, scheduler ------------------------------------------------------
{
	echo "## Scheduler"; (cd "$BENCH" && bench --site "$SITE" scheduler status) 2>&1
	echo "## bench doctor"; (cd "$BENCH" && bench doctor --site "$SITE") 2>&1 | tail -n 40
	echo "## Pending jobs"; (cd "$BENCH" && bench --site "$SITE" show-pending-jobs) 2>&1 | tail -n 40
	echo "## Processes (command names only)"
	ps -eo pid,etime,args 2>/dev/null | grep -E "frappe|gunicorn|rq|redis-server|node .*socketio|bench (serve|start|worker|schedule)" | grep -v grep | cut -c1-200
	echo "## supervisor / systemd"; (sudo -n supervisorctl status 2>/dev/null || systemctl --no-pager --type=service 2>/dev/null | grep -Ei "frappe|bench|supervisor|redis|mariadb|postgres" || echo "not available without privileges")
	echo "## Listening ports"; (ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null) | head -30
	echo "## Ping"; curl -s -m 10 -o /dev/null -w 'HTTP %{http_code} in %{time_total}s\n' "http://127.0.0.1:$(conf_get webserver_port 8000)/api/method/ping" 2>&1 || true
	echo "## Siraj-Research companion (names only)"
	(cd "$BENCH" && bench --site "$SITE" execute "$APP.api.tiles.companion_status") 2>&1 | tail -n 3
} 2>&1 | redact > "$D/05-runtime.txt"
record "Runtime (web, workers, scheduler, companion)" - 05-runtime.txt

# ---- 06 Assets ----------------------------------------------------------------------------------
{
	assets="$BENCH/sites/assets"
	echo "## assets/$APP"; ls -la "$assets/$APP" 2>&1 | head -5
	echo "## Built bundles for $APP in assets.json"
	"$BENCH/env/bin/python" -c "
import json, sys
for name in ('assets.json', 'assets-rtl.json'):
    try:
        data = json.load(open('$assets/' + name))
    except Exception as exc:
        print(name, 'unreadable:', type(exc).__name__); continue
    keys = [k for k in data if '$APP' in data[k] or k.startswith('$APP')]
    print(name, len(data), 'entries;', len(keys), 'for $APP')
" 2>&1
	echo "## Vendored libraries"; ls "$APP_DIR/$APP/public/vendor" 2>&1
} 2>&1 | redact > "$D/06-assets.txt"
record "Asset build" - 06-assets.txt

# ---- 07 Tests, lint, security, browser ---------------------------------------------------------
if [ "$DO_TESTS" = 1 ]; then
	(cd "$BENCH" && bench --site "$SITE" set-config allow_tests true) > /dev/null 2>&1
	run "bench run-tests" 07-tests.log bench --site "$SITE" run-tests --app "$APP"
	grep -E "Running [0-9]+ .* tests|^Ran [0-9]+ tests|^(OK|FAILED)" "$D/07-tests.log" > "$D/07-tests-summary.txt" 2>/dev/null || true
fi
if [ "$DO_LINT" = 1 ]; then
	if command -v pre-commit > /dev/null 2>&1; then
		(cd "$APP_DIR" && pre-commit run --all-files) > "$WORK/raw.log" 2>&1
		code=$?; redact < "$WORK/raw.log" > "$D/07-lint.log"; record "pre-commit" "$code" 07-lint.log
	else
		record "pre-commit" "skipped (pip install pre-commit)" -
	fi
fi
if [ "$DO_SECURITY" = 1 ]; then
	if command -v semgrep > /dev/null 2>&1; then
		rules="$WORK/frappe-semgrep-rules"
		git clone -q --depth 1 https://github.com/frappe/semgrep-rules.git "$rules" 2>/dev/null
		(cd "$APP_DIR" && SEMGREP_SEND_METRICS=off semgrep scan --metrics=off --disable-version-check --config "$rules/rules" "$APP") > "$WORK/raw.log" 2>&1
		code=$?; redact < "$WORK/raw.log" > "$D/07-semgrep.log"; record "semgrep (Frappe rules)" "$code" 07-semgrep.log
	else
		record "semgrep" "skipped (pip install semgrep)" -
	fi
	if command -v pip-audit > /dev/null 2>&1; then
		(cd "$APP_DIR" && pip-audit --desc on .) > "$WORK/raw.log" 2>&1
		code=$?; redact < "$WORK/raw.log" > "$D/07-pip-audit.log"; record "pip-audit" "$code" 07-pip-audit.log
	else
		record "pip-audit" "skipped (pip install pip-audit)" -
	fi
fi
if [ -n "$SMOKE_URL" ]; then
	if [ -z "${SMOKE_PASSWORD:-}" ]; then
		record "Browser smoke" "skipped (export SMOKE_PASSWORD)" -
	else
		venv="$WORK/pw"
		python3 -m venv "$venv" && "$venv/bin/pip" install -q playwright > /dev/null 2>&1 \
			&& "$venv/bin/python" -m playwright install chromium > /dev/null 2>&1
		SMOKE_BASE_URL="$SMOKE_URL" SMOKE_SITE="$SITE" SMOKE_BENCH="$BENCH" SMOKE_OUT="$D/07-browser-smoke" \
			"$venv/bin/python" "$APP_DIR/.github/scripts/browser_smoke.py" > "$WORK/raw.log" 2>&1
		code=$?; redact < "$WORK/raw.log" > "$D/07-browser-smoke.log"
		record "Browser smoke (en + ar; screenshots in 07-browser-smoke/)" "$code" 07-browser-smoke.log
	fi
fi

# ---- 08 Sanitized log tails --------------------------------------------------------------------
{
	for log in "$BENCH"/logs/web.error.log "$BENCH"/logs/worker.error.log "$BENCH"/logs/schedule.error.log \
		"$BENCH"/logs/scheduler.log "$BENCH"/logs/worker.log "$SITE_DIR"/logs/frappe.log; do
		[ -f "$log" ] || continue
		echo "## ${log#"$BENCH"/} (last 200 lines)"
		tail -n 200 "$log"
	done
} 2>&1 | redact > "$D/08-log-tails.txt"
record "Sanitized log tails" - 08-log-tails.txt

# ---- README, leak check, manifest, archive ------------------------------------------------------
cat > "$D/README.md" <<EOF
# $NAME

Diagnostics for \`$APP\` on Frappe v16, collected by \`.github/scripts/collect_diagnostics.sh\`.
Start with SUMMARY.md: every step and its exit code.

| File | Contents |
|---|---|
| 01-environment.txt | OS, bench, Frappe/ERPNext/app versions, Python, Node, MariaDB or PostgreSQL, Redis, site config *key names* |
| 02-app.txt | Branch, commit, upstream, ahead/behind and dirty-file count of every app checkout |
| 03-*.log | Optional migrate / build output |
| 04-database.txt | Patch log, row counts, centroid coverage, DocPerm duplicates, workspace/cards/charts/dock, Error Log titles |
| 05-runtime.txt | Scheduler status, bench doctor, pending jobs, processes, ports, ping, Siraj companion status |
| 06-assets.txt | Built asset bundles for the app |
| 07-*.log | Optional tests, pre-commit, semgrep, pip-audit, browser smoke |
| 08-log-tails.txt | Last 200 lines of web/worker/scheduler/frappe logs |
| MANIFEST.sha256 | SHA-256 of every file in this bundle |

Not included: site_config.json / common_site_config.json values, passwords, API keys, tokens,
cookies, database dumps, uploaded files, or document contents. Logs were redacted for credential
patterns, the literal values of both config files, e-mail addresses and IP addresses.

Verify integrity:

    sha256sum -c camera_archive_diagnostics.tar.gz.sha256
    tar -xzf camera_archive_diagnostics.tar.gz && cd camera_archive_diagnostics && sha256sum -c MANIFEST.sha256
EOF

# Fail closed: no literal secret value may survive anywhere in the bundle.
leaks=0
while IFS= read -r secret; do
	[ -n "$secret" ] || continue
	if grep -rqF -- "$secret" "$D"; then
		leaks=$((leaks + 1))
		grep -rlF -- "$secret" "$D" | while IFS= read -r f; do
			"$BENCH/env/bin/python" -c 'import sys; p, s = sys.argv[1], sys.argv[2]; t = open(p, encoding="utf-8", errors="replace").read(); open(p, "w", encoding="utf-8").write(t.replace(s, "<redacted>"))' "$f" "$secret"
		done
	fi
done < "$SECRETS_FILE"
echo "| Post-redaction secret scan | $leaks literal value(s) found and removed | - |" >> "$SUMMARY"

(cd "$D" && find . -type f ! -name MANIFEST.sha256 -print0 | sort -z | xargs -0 sha256sum > MANIFEST.sha256)
ARCHIVE="$OUT_DIR/$NAME.tar.gz"
tar -czf "$ARCHIVE" -C "$WORK" "$NAME"
(cd "$OUT_DIR" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")

echo
cat "$SUMMARY"
echo
echo "Archive:  $ARCHIVE"
echo "Checksum: $ARCHIVE.sha256 ($(cut -d' ' -f1 "$ARCHIVE.sha256"))"
echo "Review the files, then attach both to your report."
