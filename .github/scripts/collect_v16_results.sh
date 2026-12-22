#!/usr/bin/env bash
# Collect Frappe v16 validation evidence for camera_archive_management into one archive.
#
# Run from anywhere on the machine that hosts the bench. Read-only by default; steps that
# change the site (migrate, tests) only run when their flag is given. Use a STAGING site.
#
#   .github/scripts/collect_v16_results.sh --bench ~/frappe-bench --site staging.local \
#       [--migrate] [--build] [--run-tests] [--smoke http://127.0.0.1:8000] [--gh] [--pr 3]
#
#   --migrate     bench migrate (changes the database)
#   --build       bench build --app camera_archive_management + clear-cache
#   --run-tests   bench run-tests --app camera_archive_management (sets allow_tests; creates test records)
#   --smoke URL   Playwright Chromium smoke (en + ar) against URL; needs SMOKE_PASSWORD for SMOKE_USER
#                 (default Administrator). Temporarily switches that user's language, then restores it.
#   --gh          also collect GitHub PR checks, failed CI logs and the browser-smoke artifact (needs gh)
#   --out DIR     output directory (default ./v16-results-<UTC timestamp>)
#
# Every step records its exit code in SUMMARY.md and the script continues, so a failure in one
# step still yields a complete bundle. Output is passed through a redaction filter, but review the
# archive before sharing it.

set -uo pipefail

APP=camera_archive_management
BENCH=""
SITE=""
DO_MIGRATE=0
DO_BUILD=0
DO_TESTS=0
SMOKE_URL=""
DO_GH=0
PR=3
OUT=""

usage() { sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
	case "$1" in
		--bench) BENCH=$2; shift 2 ;;
		--site) SITE=$2; shift 2 ;;
		--migrate) DO_MIGRATE=1; shift ;;
		--build) DO_BUILD=1; shift ;;
		--run-tests) DO_TESTS=1; shift ;;
		--smoke) SMOKE_URL=$2; shift 2 ;;
		--gh) DO_GH=1; shift ;;
		--pr) PR=$2; shift 2 ;;
		--out) OUT=$2; shift 2 ;;
		-h|--help) usage; exit 0 ;;
		*) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
	esac
done

[ -n "$BENCH" ] && [ -n "$SITE" ] || { usage >&2; exit 2; }
BENCH=$(cd "$BENCH" && pwd) || { echo "Bench directory not found" >&2; exit 2; }
[ -d "$BENCH/sites/$SITE" ] || { echo "Site $SITE not found in $BENCH/sites" >&2; exit 2; }
APP_DIR="$BENCH/apps/$APP"
[ -d "$APP_DIR" ] || { echo "$APP is not installed in $BENCH/apps" >&2; exit 2; }

OUT=${OUT:-"$PWD/v16-results-$(date -u +%Y%m%dT%H%M%SZ)"}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
SUMMARY="$OUT/SUMMARY.md"
SITE_DIR="$BENCH/sites/$SITE"

redact() {
	sed -E \
		-e 's/("?(password|passwd|pwd|secret|api_key|api_secret|token|encryption_key|db_password|admin_password)"?[[:space:]]*[:=][[:space:]]*)("[^"]*"|[^[:space:],}]+)/\1"<redacted>"/Ig' \
		-e 's#(redis|mysql|mariadb|postgres)://[^@[:space:]]+@#\1://<redacted>@#Ig'
}

{
	echo "# camera_archive_management v16 results"
	echo
	echo "- Collected: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
	echo "- Bench: \`$BENCH\`  Site: \`$SITE\`"
	echo "- Flags: migrate=$DO_MIGRATE build=$DO_BUILD run-tests=$DO_TESTS smoke=${SMOKE_URL:-no} gh=$DO_GH"
	echo
	echo "| Step | Exit | Log |"
	echo "|---|---|---|"
} > "$SUMMARY"

# step <name> <logfile> <command...>: run in the bench dir, tee redacted output, record exit code.
step() {
	local name=$1 log=$2
	shift 2
	echo "==> $name"
	(cd "$BENCH" && "$@") 2>&1 | redact | tee "$OUT/$log"
	local code=${PIPESTATUS[0]}
	echo "| $name | $code | \`$log\` |" >> "$SUMMARY"
	return 0
}

DB_TYPE=mariadb
grep -Eq '"db_type": *"postgres"' "$SITE_DIR/site_config.json" && DB_TYPE=postgres

# The consoles of MariaDB and PostgreSQL. The statements below are valid in both, apart from the quotes.
sql() { sql_console "$1" 2>&1 | redact; }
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

# 1. Environment and versions ------------------------------------------------------------------
{
	echo "## uname"; uname -a
	echo "## bench CLI"; (cd "$BENCH" && bench --version) 2>&1
	echo "## bench version (apps)"; (cd "$BENCH" && bench version) 2>&1
	echo "## bench Python"; "$BENCH/env/bin/python" --version 2>&1
	echo "## node"; node --version 2>&1
	echo "## yarn"; yarn --version 2>&1
	echo "## $DB_TYPE"; ([ "$DB_TYPE" = postgres ] && psql --version || mariadb --version || mysql --version) 2>&1
	echo "## redis"; redis-server --version 2>&1
	echo "## site apps"; (cd "$BENCH" && bench --site "$SITE" list-apps) 2>&1
	for repo in "$APP_DIR" "$BENCH/apps/frappe"; do
		echo "## git $(basename "$repo")"
		git -C "$repo" rev-parse --abbrev-ref HEAD 2>&1
		git -C "$repo" log -1 --format='%H %cI %s' 2>&1
		git -C "$repo" status --short 2>&1 | head -50
	done
} 2>&1 | redact > "$OUT/01-environment.txt"
echo "| Environment & versions | - | \`01-environment.txt\` |" >> "$SUMMARY"

# 2. Optional state-changing steps -----------------------------------------------------------------
if [ "$DO_MIGRATE" = 1 ]; then
	step "bench migrate" 02-migrate.log bench --site "$SITE" migrate
fi
if [ "$DO_BUILD" = 1 ]; then
	step "bench build" 03-build.log bench build --app "$APP"
	step "clear-cache" 03-clear-cache.log bench --site "$SITE" clear-cache
fi
if [ "$DO_TESTS" = 1 ]; then
	step "allow_tests" 04-allow-tests.log bench --site "$SITE" set-config allow_tests true
	junit=()
	if "$BENCH/env/bin/python" -c "import xmlrunner" 2>/dev/null; then
		junit=(--junit-xml-output "$OUT/04-tests-junit.xml")
	else
		echo "xmlrunner missing: install with 'bench pip install unittest-xml-reporting' for JUnit XML" \
			> "$OUT/04-tests-junit.MISSING.txt"
	fi
	step "run-tests" 04-run-tests.log bench --site "$SITE" run-tests --app "$APP" "${junit[@]}"
	grep -E "^Running [0-9]+ .* tests|^Ran [0-9]+ tests|^(OK|FAILED)" "$OUT/04-run-tests.log" \
		> "$OUT/04-tests-summary.txt" 2>/dev/null || true
fi

# 3. Database / data integrity checks (read-only) ---------------------------------------------------
{
	echo "## Patches logged for $APP (newest 40)"
	sql "SELECT patch, creation FROM \`tabPatch Log\` WHERE patch LIKE '$APP.%' ORDER BY creation DESC LIMIT 40"
	echo "## Row counts"
	for dt in "CAM Vehicle" "Camera" "Camera Area" "Camera Nearby Camera" "Camera Type" "Geo Admin Area" \
		"Geo Boundary" "Geo Boundary Geometry" "Geo Dataset" "Geo Gazetteer Place" "Motion Event" \
		"Motion Event Nearby Camera" "Vehicle Type"; do
		printf '%s\t' "$dt"; sql "SELECT COUNT(*) FROM \`tab$dt\`" | tail -n 1
	done
	echo "## App DocTypes with non-creation sort_field (expected: none)"
	sql "SELECT name, sort_field FROM \`tabDocType\` WHERE module IN (SELECT name FROM \`tabModule Def\` WHERE app_name='$APP') AND COALESCE(sort_field,'') NOT IN ('', 'creation')"
	echo "## CAM Geo Settings DocPerm rows (expected 2)"
	sql "SELECT role, permlevel, \`read\`, \`write\` FROM \`tabDocPerm\` WHERE parent='CAM Geo Settings'"
	echo "## Number Cards for the app module"
	sql "SELECT name FROM \`tabNumber Card\` WHERE module='Camera Archive Management'"
	echo "## Geo Boundary centroid coverage"
	sql "SELECT SUM(CASE WHEN centroid_lat <> '' THEN 1 ELSE 0 END), COUNT(*) FROM \`tabGeo Boundary\`"
	echo "## Workspace / Dock records"
	sql "SELECT name, public FROM \`tabWorkspace\` WHERE module='Camera Archive Management'"
	sql "SELECT name FROM \`tabDock\` WHERE name LIKE '%amera%'" || true
	echo "## Recent Error Log entries (titles only, newest 30)"
	sql "SELECT creation, LEFT(method, 140) FROM \`tabError Log\` ORDER BY creation DESC LIMIT 30"
} > "$OUT/05-db-checks.txt" 2>&1
echo "| DB checks (patches, row counts, contracts, errors) | - | \`05-db-checks.txt\` |" >> "$SUMMARY"

missing=0
: > "$OUT/06-files-missing-on-disk.txt"
while IFS=$'\t' read -r url private; do
	[ -n "$url" ] || continue
	base="$SITE_DIR/public"
	[ "$private" = "1" ] && base="$SITE_DIR"
	if [ ! -f "$base$url" ]; then
		echo "$url" >> "$OUT/06-files-missing-on-disk.txt"
		missing=$((missing + 1))
	fi
done < <(sql_values \
	"SELECT DISTINCT file_url, is_private FROM \`tabFile\` WHERE COALESCE(is_folder,0)=0 AND file_url LIKE '%/files/%'")
echo "| File rows whose bytes are missing on disk | $missing | \`06-files-missing-on-disk.txt\` |" >> "$SUMMARY"

# 4. Linters --------------------------------------------------------------------------------------
if command -v pre-commit >/dev/null 2>&1; then
	echo "==> pre-commit"
	(cd "$APP_DIR" && pre-commit run --all-files) 2>&1 | redact > "$OUT/07-pre-commit.log"
	echo "| pre-commit run --all-files | ${PIPESTATUS[0]} | \`07-pre-commit.log\` |" >> "$SUMMARY"
else
	echo "| pre-commit run --all-files | skipped (pip install pre-commit) | - |" >> "$SUMMARY"
fi

# 5. Server logs (tails) ------------------------------------------------------------------------
{
	for log in "$BENCH"/logs/web.error.log "$BENCH"/logs/worker.error.log "$BENCH"/logs/scheduler.error.log \
		"$SITE_DIR"/logs/frappe.log "$SITE_DIR"/logs/database.log; do
		[ -f "$log" ] || continue
		echo "## $log (last 200 lines)"
		tail -n 200 "$log"
	done
} 2>&1 | redact > "$OUT/08-server-log-tails.txt"
echo "| Server log tails | - | \`08-server-log-tails.txt\` |" >> "$SUMMARY"

# 6. Browser smoke --------------------------------------------------------------------------------
if [ -n "$SMOKE_URL" ]; then
	if [ -z "${SMOKE_PASSWORD:-}" ]; then
		echo "| Browser smoke | skipped (export SMOKE_PASSWORD) | - |" >> "$SUMMARY"
	else
		venv="$OUT/.playwright-venv"
		python3 -m venv "$venv" && "$venv/bin/pip" install -q playwright \
			&& "$venv/bin/python" -m playwright install chromium > "$OUT/09-playwright-install.log" 2>&1
		echo "==> browser smoke"
		SMOKE_BASE_URL="$SMOKE_URL" SMOKE_SITE="$SITE" SMOKE_BENCH="$BENCH" SMOKE_OUT="$OUT/09-browser-smoke" \
			"$venv/bin/python" "$APP_DIR/.github/scripts/browser_smoke.py" 2>&1 | redact > "$OUT/09-browser-smoke.log"
		code=${PIPESTATUS[0]}
		echo "| Browser smoke (en + ar) | $code | \`09-browser-smoke.log\`, \`09-browser-smoke/\` |" >> "$SUMMARY"
		echo "If Chromium fails to start: sudo \"$venv/bin/python\" -m playwright install-deps chromium" \
			>> "$OUT/09-browser-smoke.log"
		rm -rf "$venv"
	fi
fi

# 7. GitHub CI evidence ---------------------------------------------------------------------------
if [ "$DO_GH" = 1 ] && command -v gh >/dev/null 2>&1; then
	(
		cd "$APP_DIR" || exit 1
		gh pr checks "$PR" > "$OUT/10-gh-pr-checks.txt" 2>&1
		branch=$(gh pr view "$PR" --json headRefName --jq .headRefName 2>/dev/null)
		gh run list --branch "$branch" --limit 10 > "$OUT/10-gh-runs.txt" 2>&1
		run=$(gh run list --branch "$branch" --workflow ci.yml --limit 1 --json databaseId --jq '.[0].databaseId' 2>/dev/null)
		if [ -n "$run" ]; then
			gh run view "$run" --log-failed > "$OUT/10-gh-failed-logs.txt" 2>&1
			gh run download "$run" -n browser-smoke -D "$OUT/10-ci-browser-smoke" > /dev/null 2>&1 \
				|| echo "browser-smoke artifact not available for run $run" > "$OUT/10-ci-browser-smoke.txt"
		fi
	)
	echo "| GitHub PR #$PR checks & CI artifacts | - | \`10-*\` |" >> "$SUMMARY"
fi

# 8. Package --------------------------------------------------------------------------------------
{
	echo
	echo "Tests summary:"
	echo '```'
	cat "$OUT/04-tests-summary.txt" 2>/dev/null || echo "(tests not run)"
	echo '```'
} >> "$SUMMARY"
archive="$OUT.tar.gz"
tar -czf "$archive" -C "$(dirname "$OUT")" "$(basename "$OUT")"
echo
cat "$SUMMARY"
echo
echo "Bundle: $archive  (review it, then attach it or paste SUMMARY.md and failing logs)"
