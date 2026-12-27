"""Headless browser smoke test for a running Frappe v16 site with the demo scenario.

Used by the CI `upgrade` job after a v15 -> v16 `bench migrate`. Results are emitted
as GitHub workflow-command annotations so they are readable from the check-run API,
and screenshots are written to ``$SMOKE_OUT`` for the uploaded artifact.

Hard failures: any request to another host (tile addresses would give away where the cameras
are), uncaught page errors originating from this app's assets, missing
Leaflet containers on map views, empty maps, failing report, missing RTL direction.
Everything else (console noise, widget counts) is reported as notices.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

BASE = os.environ.get("SMOKE_BASE_URL", "http://127.0.0.1:8000")
SITE = os.environ.get("SMOKE_SITE", "v16site")
BENCH = os.environ.get("SMOKE_BENCH", str(Path.home() / "bench16"))
OUT = Path(os.environ.get("SMOKE_OUT", "browser-smoke"))
USER = os.environ.get("SMOKE_USER", "Administrator")
PASSWORD = os.environ.get("SMOKE_PASSWORD", "admin")
OUT.mkdir(parents=True, exist_ok=True)

# Socket.IO is not started in CI; its reconnect noise is not an app problem.
IGNORED_CONSOLE = re.compile(r"socket\.io|websocket|ERR_CONNECTION_REFUSED|favicon", re.I)

# Titles of the workspace charts that contain a drawing. Frappe v16 draws a chart inside a shadow
# root, which querySelectorAll does not enter. The SVGs it does find in a chart widget are the icons
# of its menu buttons, and those are there without any chart.
DRAWN_CHARTS = """() => [...document.querySelectorAll('.dashboard-widget-box')].filter((widget) => {
	const island = widget.querySelector('.frappe-ui-chart .frappe-island');
	const drawing = island && island.shadowRoot && island.shadowRoot.querySelector('svg');
	return drawing && drawing.querySelector('path, rect');
}).map((widget) => widget.querySelector('.widget-title').textContent.trim())"""

failures: list[str] = []
notices: list[str] = []


def annotate(level: str, title: str, message: str) -> None:
	message = message.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
	print(f"::{level} title={title}::{message[:3500]}", flush=True)


def fail(title: str, message: str) -> None:
	failures.append(f"{title}: {message}")
	print(f"FAIL  {title}: {message}", flush=True)


def note(title: str, message: str) -> None:
	notices.append(f"{title}: {message}")
	print(f"NOTE  {title}: {message}", flush=True)


def emit_grouped(level: str, title: str, items: list[str], limit: int = 8) -> None:
	"""GitHub keeps only 10 annotations per level and step, so pack results into chunks."""
	chunks, current = [], ""
	for item in items:
		entry = "- " + item[:1200] + "\n"
		if current and len(current) + len(entry) > 3200:
			chunks.append(current)
			current = ""
		current += entry
	if current:
		chunks.append(current)
	for index, chunk in enumerate(chunks[:limit], start=1):
		annotate(level, f"{title} ({index}/{min(len(chunks), limit)})", chunk)


def wait_for_desk(page: Page, timeout: int = 60000) -> None:
	page.wait_for_function(
		"() => window.frappe && frappe.boot && frappe.router && document.readyState === 'complete'",
		timeout=timeout,
	)


def dismiss_tour(page: Page) -> None:
	"""Close the map's guided tour if it opened over the page.

	The archive map starts Frappe's UI tour once per user. The tour is wanted in the app, but a
	driver overlay in the middle of a readiness check hides what the check is looking at, so the
	check closes it first. Closing it also records it as seen, which keeps the screenshots stable.
	"""
	try:
		close = page.locator(".driver-close-btn")
		if close.count():
			close.first.click(timeout=2000)
			page.wait_for_timeout(300)
		return
	except Exception:
		pass
	try:
		page.evaluate(
			"""() => {
				const tour = window.frappe && frappe.ui && frappe.ui.currentTourInstance;
				if (tour && tour.driver) tour.driver.reset(true);
			}"""
		)
	except Exception:
		pass


def goto(page: Page, route: str, dismiss: bool = True) -> None:
	response = page.goto(f"{BASE}{route}", wait_until="domcontentloaded")
	if response and response.status >= 400:
		try:
			text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", response.text())).strip()
		except Exception:
			text = ""
		raise RuntimeError(f"HTTP {response.status} for {route}: {text[:1000]}")
	wait_for_desk(page)
	page.wait_for_timeout(1500)
	if dismiss:
		dismiss_tour(page)


def shot(page: Page, name: str) -> None:
	page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)


def map_state(page: Page) -> dict:
	return page.evaluate(
		"""() => {
			const c = document.querySelectorAll('.leaflet-container');
			const markers = document.querySelectorAll(
				'.leaflet-marker-icon, .leaflet-overlay-pane path.leaflet-interactive, .marker-cluster'
			);
			return {containers: c.length, markers: markers.length};
		}"""
	)


def add_legacy_places(page: Page) -> None:
	"""Exercise the retained legacy map lists without treating them as Siraj-owned geography."""
	page.evaluate(
		"""async () => {
			const [dataset] = await frappe.db.get_list('Geo Dataset', {limit: 1});
			const place = {dataset: dataset.name, latitude: '36.1915', longitude: '44.0120'};
			const [area] = await frappe.db.get_list('Geo Admin Area', {filters: {dataset: dataset.name, code: 'SMOKE'}, limit: 1});
			if (!area) await frappe.xcall('frappe.client.insert', {
				doc: {doctype: 'Geo Admin Area', code: 'SMOKE', label: 'Smoke area', level: 1, ...place}
			});
			const [gazetteer] = await frappe.db.get_list('Geo Gazetteer Place', {filters: {dataset: dataset.name, place_code: 'SMOKE'}, limit: 1});
			if (!gazetteer) await frappe.xcall('frappe.client.insert', {
				doc: {doctype: 'Geo Gazetteer Place', place_code: 'SMOKE', place_name: 'Smoke place', ...place}
			});
		}"""
	)


def panel_check(page: Page) -> None:
	"""The floating checklist on the workspace: what it says, and the controls around it."""
	goto(page, "/desk/camera-archive-management")
	try:
		# What the panel itself decides from: the route it belongs on and the site's switch. When
		# the card is missing, this is the difference between "wrong page" and "wrong setting".
		seen = None
		seen = page.evaluate(
			"""() => ({
				route: frappe.get_route_str(),
				segments: frappe.get_route(),
				onboarding: frappe.boot.sysdefaults?.enable_onboarding,
				mounted: Boolean(document.querySelector(".cam-onboarding")),
			})"""
		)
		note("Onboarding panel boot", json.dumps(seen, ensure_ascii=False))
		page.wait_for_selector(".cam-onboarding-card", timeout=20000)
		title = page.locator(".cam-onboarding-title").inner_text().strip()
		count = page.locator(".cam-onboarding-count").inner_text().strip()
		rows = page.locator(".cam-onboarding-step").count()
		next_row = page.locator('.cam-onboarding-step[aria-current="step"]')
		next_title = next_row.locator(".cam-onboarding-step-title").inner_text() if next_row.count() else ""
		start_label = next_row.locator(".cam-onboarding-start").inner_text() if next_row.count() else ""
		note(
			"Onboarding panel",
			json.dumps(
				{
					"title": title,
					"count": count,
					"steps": rows,
					"next": next_title,
					"start": start_label,
				},
				ensure_ascii=False,
			),
		)
		if rows != 16:
			fail("Onboarding panel", f"the checklist shows {rows} steps, the onboarding has 16")
		if not next_row.count():
			fail("Onboarding panel", "no open step is marked as the next one")
		elif not start_label:
			fail("Onboarding panel", "the next step has no Start Step button")
		shot(page, "06a-onboarding-panel")

		# Collapse keeps the header, close leaves a pill, and the pill brings the card back.
		page.locator(".cam-onboarding-collapse").click(timeout=5000)
		page.wait_for_timeout(300)
		if page.locator(".cam-onboarding-scroll").is_visible():
			fail("Onboarding panel", "collapse left the step list open")
		if not page.locator(".cam-onboarding-head").is_visible():
			fail("Onboarding panel", "collapse took the header with it")
		page.locator(".cam-onboarding-collapse").click(timeout=5000)
		page.wait_for_timeout(300)
		if not page.locator(".cam-onboarding-scroll").is_visible():
			fail("Onboarding panel", "opening it again did not bring the steps back")
		page.locator(".cam-onboarding-close").click(timeout=5000)
		page.wait_for_selector(".cam-onboarding-pill", state="visible", timeout=5000)
		if page.locator(".cam-onboarding-card").is_visible():
			fail("Onboarding panel", "close left the card open")
		page.locator(".cam-onboarding-pill").click(timeout=5000)
		page.wait_for_selector(".cam-onboarding-card", state="visible", timeout=5000)
		note("Onboarding panel", "collapse, close and the way back all work")
	except Exception as exc:
		fail("Onboarding panel", f"{type(exc).__name__}: {exc} (page said {seen})")


def onboarding_checks(page: Page) -> None:
	"""The setup checklist: the corner panel, its controls, and the map's guided tour.

	Onboarding is a site setting that a fresh CI site has not turned on, so the check enables it
	for these visits and puts the setting back afterwards. Nothing about either may leave the
	site: steps are records and the tour is Frappe's own driver, and the request monitor fails the
	run on any other host anyway.
	"""
	original = None
	try:
		# What the desk reads is the boot's system defaults, not the single's column: a setting
		# written only to the single leaves every page reporting the old value. Both are written,
		# so the server side and the page agree on what this run is looking at.
		original = page.evaluate("() => frappe.boot.sysdefaults?.enable_onboarding")
		set_onboarding(1)
		# Frappe starts no tour at all when `navigator.webdriver` is set, which is exactly what a
		# headless browser reports: the check would fail on a guard meant to spare people from
		# tours nobody asked for. Reporting the browser as a person's is what lets the tour speak
		# for itself here; nothing else in the run depends on the flag.
		page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => false});")
		# No dismiss_tour here: the tour is what the check is looking at.
		goto(page, "/desk/camera-archive-map", dismiss=False)
		page.wait_for_selector("#driver-popover-item", timeout=30000)
		title = page.locator(".driver-popover-title").first.inner_text(timeout=5000)
		note("Map tour", f"opened on the map page, first step {title!r}")
		page.locator(".driver-close-btn").first.click(timeout=5000)
		page.wait_for_timeout(800)
		# Whether that button finishes the tour is Frappe's business, and in v16 its own Skip does
		# not always record one. What this app owns is that the tour is offered and reads: the
		# outcome is recorded rather than demanded, so a change in the framework shows up here as
		# information instead of a failure of this app.
		status = page.evaluate("() => frappe.boot.user.onboarding_status['Camera archive map tour'] || null")
		note("Map tour", f"after Skip the tour's status for this user is {status}")
		panel_check(page)
	except Exception as exc:
		fail("Map tour", f"{type(exc).__name__}: {exc}")
	finally:
		shot(page, "06b-map-tour")
		if original is not None:
			try:
				set_onboarding(int(original or 0))
			except Exception:
				pass


def set_onboarding(value: int) -> None:
	"""Write the onboarding switch where both the server and the desk read it."""
	_bench(
		"execute",
		"frappe.db.set_single_value",
		"--args",
		f'["System Settings", "enable_onboarding", {value}]',
	)
	_bench("execute", "frappe.db.set_default", "--args", f'["enable_onboarding", {value}]')
	_bench("execute", "frappe.clear_cache")


def check_map(page: Page, route: str, name: str, min_markers: int = 1) -> None:
	try:
		goto(page, route)
		page.wait_for_selector(".leaflet-container", timeout=30000)
		page.wait_for_function(
			"""(min) => document.querySelectorAll(
				'.leaflet-marker-icon, .leaflet-overlay-pane path.leaflet-interactive, .marker-cluster'
			).length >= min""",
			arg=min_markers,
			timeout=30000,
		)
		page.wait_for_selector(".cam-basemap-status", timeout=15000)
		dismiss_tour(page)
		state = map_state(page)
		state["basemap"] = page.locator(".cam-basemap-status").last.get_attribute("data-state")
		note(f"Map OK: {name}", f"{route} -> {json.dumps(state)}")
	except Exception as exc:
		state = map_state(page)
		fail(f"Map failed: {name}", f"{route} -> {json.dumps(state)}; {type(exc).__name__}: {exc}")
	finally:
		shot(page, name)


SIDEBAR_FILE = (
	Path(__file__).resolve().parents[2]
	/ "camera_archive_management"
	/ "camera_archive_management"
	/ "sidebar"
	/ "camera_archive_management"
	/ "camera_archive_management.json"
)


def check_sidebar(page: Page, name: str, expected: list[str]) -> None:
	"""The module's shipped sidebar is what the desk boots and draws, in order and translated."""
	try:
		page.wait_for_selector(".body-sidebar .sidebar-items .sidebar-item-label", timeout=30000)
		state = page.evaluate(
			"""() => ({
				boot: ((frappe.boot.module_sidebars || {})['Camera Archive Management'] || {items: []})
					.items.map(i => i.label),
				drawn: [...document.querySelectorAll('.body-sidebar .sidebar-items .sidebar-item-label')]
					.map(e => e.textContent.trim()).filter(Boolean),
			})"""
		)
	except Exception as exc:
		fail(f"Sidebar ({name})", f"{type(exc).__name__}: {exc}")
		return
	finally:
		shot(page, f"sidebar-{name}")
	missing = [label for label in expected if label not in state["drawn"]]
	if state["boot"] != expected:
		fail(f"Sidebar ({name})", f"boot payload {state['boot']} != shipped {expected}")
	elif missing:
		fail(f"Sidebar ({name})", f"not drawn: {missing}; drawn={state['drawn']}")
	else:
		note(f"Sidebar ({name})", json.dumps(state["boot"], ensure_ascii=False))


def run_pass(browser, label: str, checks, time_zone: str | None = None) -> None:
	context = browser.new_context(
		viewport={"width": 1440, "height": 900}, base_url=BASE, timezone_id=time_zone
	)
	page = context.new_page()
	outside: list[str] = []
	site_host = urlsplit(BASE).hostname

	def block(route) -> None:
		outside.append(f"{page.url} -> {route.request.url}")
		route.abort()

	# Nothing may leave the site. The requests are blocked too, so the pages must work without them.
	context.route(lambda url: url.startswith("http") and urlsplit(url).hostname != site_host, block)
	console_errors: list[str] = []
	page_errors: list[str] = []
	failed_requests: list[str] = []

	page.on(
		"console",
		lambda msg: (
			console_errors.append(f"{msg.text} @ {msg.location.get('url', '')}")
			if msg.type == "error" and not IGNORED_CONSOLE.search(f"{msg.text} {msg.location.get('url', '')}")
			else None
		),
	)
	page.on("pageerror", lambda err: page_errors.append(f"{err.name}: {err.message}\n{err.stack or ''}"))
	page.on(
		"response",
		lambda resp: (
			failed_requests.append(f"{resp.status} {resp.request.method} {resp.url}")
			if resp.status >= 400 and resp.url.startswith(BASE) and "socket.io" not in resp.url
			else None
		),
	)

	login = context.request.post(f"{BASE}/api/method/login", form={"usr": USER, "pwd": PASSWORD})
	if not login.ok:
		fail(f"[{label}] Login failed", f"{login.status} {login.text()[:500]}")
		context.close()
		return

	try:
		checks(page)
	except Exception as exc:
		fail(f"[{label}] Browser checks", f"{type(exc).__name__}: {exc}")

	if outside:
		fail(f"[{label}] Requests to other hosts ({len(outside)})", "\n".join(outside[:10]))
	else:
		note(f"[{label}] Requests to other hosts", "none")
	app_errors = [e for e in page_errors if "camera_archive" in e or "camera" in e.lower()]
	if app_errors:
		fail(f"[{label}] Uncaught JS errors from app code", "\n---\n".join(app_errors[:10]))
	if page_errors and not app_errors:
		note(f"[{label}] Uncaught JS errors (framework/other)", "\n---\n".join(page_errors[:10]))
	if console_errors:
		note(f"[{label}] Console errors ({len(console_errors)})", "\n".join(console_errors[:25]))
	if failed_requests:
		note(f"[{label}] HTTP >= 400 ({len(failed_requests)})", "\n".join(failed_requests[:25]))
	if not (page_errors or console_errors or failed_requests):
		note(f"[{label}] Clean", "no uncaught errors, console errors or failed same-origin requests")
	context.close()


def english_checks(page: Page) -> None:
	goto(page, "/desk")
	shot(page, "01-desk")
	entry = page.evaluate(
		"""() => {
			const e = (frappe.boot.app_data || []).find(a => a.app_name === 'camera_archive_management');
			return e ? {on_apps_screen: e.on_apps_screen, app_route: e.app_route, logo: e.app_logo_url,
				title: e.app_title, dock: (e.dock || []).map(d => `${d.link_type}:${d.link_to}`)} : null;
		}"""
	)
	if not entry or not entry.get("on_apps_screen"):
		fail("App switcher", f"camera_archive_management not on the apps screen: {entry}")
	else:
		logo = page.request.get(f"{BASE}{entry['logo']}") if entry.get("logo") else None
		note("App switcher", f"{entry}; logo HTTP {logo.status if logo else 'n/a'}")
		if not logo or logo.status != 200:
			fail("App logo", f"logo did not load: {entry.get('logo')}")
	if entry and "Sidebar:Camera Archive Management" not in (entry.get("dock") or []):
		fail("App dock", f"shipped dock entry missing from boot app_data: {entry.get('dock')}")
	navbar_logo = page.evaluate("() => (document.querySelector('.navbar-brand img') || {}).src || ''")
	note("Navbar logo (must stay the site/framework logo)", navbar_logo or "(none)")

	goto(page, "/desk/camera-archive-management")
	try:
		page.wait_for_selector(".number-widget-box", timeout=30000)
	except Exception as exc:
		fail("Workspace", f"number cards did not render: {exc}")
	try:
		page.wait_for_function(f"() => ({DRAWN_CHARTS})().length >= 5", timeout=30000)
	except PlaywrightTimeoutError:
		pass  # Reported below, with the number of charts that were drawn.
	counts = page.evaluate(
		f"""() => ({{
			number_cards: document.querySelectorAll('.number-widget-box').length,
			charts: document.querySelectorAll('.dashboard-widget-box').length,
			drawn_charts: ({DRAWN_CHARTS})(),
			shortcuts: document.querySelectorAll('.shortcut-widget-box').length,
		}})"""
	)
	shot(page, "02-workspace")
	note("Workspace widgets", json.dumps(counts))
	if counts["number_cards"] < 5:
		fail("Workspace number cards", f"expected 5, rendered {counts['number_cards']}")
	if counts["charts"] < 5:
		fail("Workspace charts", f"expected 5 chart blocks, rendered {counts['charts']}")
	if len(counts["drawn_charts"]) < 5:
		fail("Workspace chart content", f"expected 5 drawn charts, got {counts['drawn_charts']}")
	shipped = [row["label"] for row in json.loads(SIDEBAR_FILE.read_text(encoding="utf-8"))["items"]]
	check_sidebar(page, "en", shipped)

	# The Dock's Reference Catalogs entry must open its separate shipped shell and show every
	# direct DocType shortcut, not just exist as a database/Dock row.
	catalog_shell_slug = page.evaluate(
		"""() => Object.entries(frappe.router.shell_routes || {}).find(([, shell]) =>
			shell === 'Camera Reference Catalogs' || shell === 'Reference Catalogs'
		)?.[0] || null"""
	)
	if not catalog_shell_slug:
		fail(
			"Reference Catalogs sidebar",
			f"no route for Camera Reference Catalogs in {page.evaluate('() => frappe.router.shell_routes')}",
		)
	else:
		try:
			# A one-segment URL is the Page itself, not a shell route. Open the actual Dock entry
			# first, then load the Page under the shell prefix so Frappe keeps its sidebar selected.
			page.locator('.dock-item[aria-label="Reference Catalogs"]').click(timeout=15000)
			page.wait_for_function(
				"() => frappe.app.sidebar.current_module === 'Camera Reference Catalogs'", timeout=15000
			)
			goto(page, f"/desk/{catalog_shell_slug}/camera-reference-catalogs")
			page.wait_for_function(
				"() => frappe.app.sidebar.current_module === 'Camera Reference Catalogs'", timeout=15000
			)
			page.wait_for_selector(".body-sidebar .sidebar-items .sidebar-item-label", timeout=30000)
			catalog_labels = page.evaluate(
				"() => [...document.querySelectorAll('.body-sidebar .sidebar-items .sidebar-item-label')]"
				".map(e => e.textContent.trim()).filter(Boolean)"
			)
			catalog_targets = {
				"Camera Category",
				"Camera Account",
				"Country",
				"CAM Governorate",
				"CAM City",
				"CAM Street",
			}
			missing_catalogs = sorted(catalog_targets - set(catalog_labels))
			if missing_catalogs:
				fail("Reference Catalogs sidebar", f"missing {missing_catalogs}; drawn={catalog_labels}")
			else:
				note("Reference Catalogs sidebar", json.dumps(catalog_labels, ensure_ascii=False))
			page.wait_for_selector(".cam-reference-catalog-grid button", timeout=15000)
			page_catalogs = page.locator(".cam-reference-catalog-grid button").all_text_contents()
			page_targets = catalog_targets | {
				"Siraj Boundary Dataset",
				"Siraj Admin Boundary",
				"Siraj Gazetteer Place",
			}
			if len(page_catalogs) != len(page_targets) or set(page_catalogs) != page_targets:
				fail("Reference Catalogs page", f"expected {sorted(page_targets)}, rendered {page_catalogs}")
			else:
				note("Reference Catalogs page", json.dumps(page_catalogs, ensure_ascii=False))
		except Exception as exc:
			fail("Reference Catalogs sidebar", f"could not open shell {catalog_shell_slug}: {exc}")
	check_map(page, "/desk/camera/view/map", "03-camera-map")
	check_map(page, "/desk/motion-event/view/map", "04-motion-event-map")
	# The historical Geo Boundary list map delegates to Siraj's migrated Natural Earth boundaries.
	check_map(page, "/desk/geo-boundary/view/map", "05-geo-boundary-map")
	# Frappe gives these retained legacy lists Map views when they contain coordinates.
	add_legacy_places(page)
	check_map(page, "/desk/geo-admin-area/view/map", "05b-geo-admin-area-map")
	check_map(page, "/desk/geo-gazetteer-place/view/map", "05c-gazetteer-map")
	onboarding_checks(page)
	check_map(page, "/desk/camera-archive-map", "06-camera-archive-map")

	# Form -> Map switch exercises the lazy list.bundle.js path fixed in DEFECT-02.
	goto(page, "/desk/camera")
	first = page.evaluate("() => frappe.db.get_list('Camera', {limit: 1}).then(r => r[0] && r[0].name)")
	if first:
		goto(page, f"/desk/camera/{first}")
		shot(page, "07-camera-form")
		check_map(page, "/desk/camera/view/map", "08-camera-map-after-form")

	# The last two may be empty: the demo areas have no outline, and demo cameras are hidden by default.
	for report in (
		"Camera Coverage",
		"Geo Location Quality",
		"Vehicle Movement Timeline",
		"Coverage Gap Report",
		"Camera Data Quality",
	):
		name = "09-report-" + report.lower().replace(" ", "-")
		try:
			goto(page, f"/desk/query-report/{report}")
			page.wait_for_function(
				"() => frappe.query_report && frappe.query_report.data !== undefined", timeout=30000
			)
			page.wait_for_timeout(2500)
			rows = page.evaluate("() => (frappe.query_report.data || []).length")
			cols = page.evaluate("() => (frappe.query_report.columns || []).map(c => c.label)")
			duplicates = sorted({c for c in cols if cols.count(c) > 1})
			if duplicates:
				fail(f"Report: {report}", f"duplicate column labels {duplicates} in {cols}")
			elif rows < 1 and report not in ("Coverage Gap Report", "Camera Data Quality"):
				fail(f"Report: {report}", f"no rows on the demo dataset; columns={cols}")
			else:
				note(f"Report: {report}", f"rows={rows} columns={cols}")
		except Exception as exc:
			fail(f"Report: {report}", f"{type(exc).__name__}: {exc}")
		finally:
			shot(page, name)


def arabic_checks(page: Page) -> None:
	goto(page, "/desk/camera-archive-management")
	page.wait_for_timeout(3000)
	direction = page.evaluate(
		"() => ({dir: document.documentElement.dir || document.body.dir, rtl: frappe.utils.is_rtl()})"
	)
	shot(page, "10-workspace-ar")
	if not direction.get("rtl"):
		fail("Arabic RTL", f"frappe.utils.is_rtl() is false: {direction}")
	else:
		note("Arabic RTL", json.dumps(direction))
	try:
		page.wait_for_selector(".ce-header", timeout=30000)
		headings = [text.strip() for text in page.locator(".ce-header").all_text_contents()]
		wanted = ["تنقل سريع", "رؤى مباشرة"]
		if any(text not in headings for text in wanted):
			fail("Arabic workspace headings", f"expected {wanted}; rendered {headings}")
		else:
			note("Arabic workspace headings", json.dumps(headings, ensure_ascii=False))
	except Exception as exc:
		fail("Arabic workspace headings", f"{type(exc).__name__}: {exc}")
	# A smoke user with every permission gets the whole sidebar, so the order is the file's order
	# with each label translated; these two prove the translation reached the drawn sidebar.
	try:
		page.wait_for_selector(".body-sidebar .sidebar-items .sidebar-item-label", timeout=30000)
		drawn = page.evaluate(
			"() => [...document.querySelectorAll('.body-sidebar .sidebar-items .sidebar-item-label')]"
			".map(e => e.textContent.trim())"
		)
		wanted = [
			"الرئيسية",
			"العمليات",
			"الكاميرا",
			"حساب الكاميرا",
			"حدث الحركة",
			"مركبة مراقبة",
			"قضية حادث كاميرا",
		]
		if drawn != wanted:
			fail("Sidebar (ar)", f"expected {wanted}; drawn={drawn}")
		else:
			note("Sidebar (ar)", json.dumps(drawn, ensure_ascii=False))
	except Exception as exc:
		fail("Sidebar (ar)", f"{type(exc).__name__}: {exc}")
	check_map(page, "/desk/camera-archive-map", "11-camera-archive-map-ar")
	try:
		labels = page.locator(".cam-map-status option").evaluate_all(
			"options => Object.fromEntries(options.map(option => [option.value, option.textContent.trim()]))"
		)
		wanted = {"Active": "نشطة", "Inactive": "غير نشطة", "Maintenance": "صيانة"}
		if any(labels.get(key) != value for key, value in wanted.items()):
			fail("Arabic map statuses", f"expected {wanted}; rendered {labels}")
		else:
			note("Arabic map statuses", json.dumps(labels, ensure_ascii=False))
	except Exception as exc:
		fail("Arabic map statuses", f"{type(exc).__name__}: {exc}")
	try:
		goto(page, "/desk/query-report/Camera Coverage")
		page.wait_for_function(
			"() => frappe.query_report && frappe.query_report.columns && frappe.query_report.columns.length",
			timeout=30000,
		)
		labels = page.evaluate("() => frappe.query_report.columns.map(c => c.label)")
		expected = "المدينة"  # City
		if expected in labels:
			note("Arabic report labels", f"{labels}")
		else:
			fail("Arabic report labels", f"'{expected}' not in {labels}")
		options = page.locator('[data-fieldname="status"] select option').evaluate_all(
			"options => Object.fromEntries(options.map(option => [option.value, option.textContent.trim()]))"
		)
		wanted = {"Active": "نشطة", "Inactive": "غير نشطة", "Maintenance": "صيانة"}
		if any(options.get(key) != value for key, value in wanted.items()):
			fail("Arabic report statuses", f"expected {wanted}; rendered {options}")
		else:
			note("Arabic report statuses", json.dumps(options, ensure_ascii=False))
	except Exception as exc:
		fail("Arabic report labels", f"{type(exc).__name__}: {exc}")
	finally:
		shot(page, "12-report-camera-coverage-ar")
	try:
		first = page.evaluate("() => frappe.db.get_list('Camera', {limit: 1}).then(r => r[0] && r[0].name)")
		if not first:
			fail("Arabic Camera form", "no Camera record in the demo site")
		else:
			goto(page, f"/desk/camera/{first}")
			page.wait_for_selector('[data-fieldname="status"] select', state="attached", timeout=30000)
			options = page.locator('[data-fieldname="status"] select option').evaluate_all(
				"options => Object.fromEntries(options.map(option => [option.value, option.textContent.trim()]))"
			)
			wanted = {"Active": "نشطة", "Inactive": "غير نشطة", "Maintenance": "صيانة"}
			if any(options.get(key) != value for key, value in wanted.items()):
				fail("Arabic Camera form statuses", f"expected {wanted}; rendered {options}")
			else:
				note("Arabic Camera form statuses", json.dumps(options, ensure_ascii=False))
			label = page.locator('[data-fieldname="verified_by"] .control-label').first.text_content(
				timeout=10000
			)
			if (label or "").strip() != "تحقق منه":
				fail("Arabic Camera form labels", f"Verified By rendered {label!r}")
			else:
				note("Arabic Camera form labels", label.strip())
	except Exception as exc:
		fail("Arabic Camera form", f"{type(exc).__name__}: {exc}")
	finally:
		shot(page, "13-camera-form-ar")
	original = None
	try:
		original = page.evaluate("() => frappe.boot.sysdefaults?.enable_onboarding || 0")
		set_onboarding(1)
		goto(page, "/desk/camera-archive-management")
		page.wait_for_selector(".cam-onboarding-card", timeout=30000)
		title = page.locator(".cam-onboarding-title").inner_text().strip()
		if title != "تهيئة إدارة أرشيف الكاميرات":
			fail("Arabic onboarding title", f"rendered {title!r}")
		else:
			note("Arabic onboarding title", title)
		step = page.locator('.cam-onboarding-step[data-step="Review geographic settings"]')
		step.wait_for(state="visible", timeout=10000)
		if step.locator(".cam-onboarding-start").count() == 0:
			step.locator(".cam-onboarding-step-head").click(timeout=10000)
		action = step.locator(".cam-onboarding-start").inner_text(timeout=10000).strip()
		if action != "افتح الإعدادات الجغرافية":
			fail("Arabic onboarding action", f"rendered {action!r}")
		else:
			note("Arabic onboarding action", action)
		shot(page, "14-onboarding-ar")
	except Exception as exc:
		fail("Arabic onboarding", f"{type(exc).__name__}: {exc}")
	finally:
		if original is not None:
			try:
				set_onboarding(int(original))
			except (ValueError, subprocess.CalledProcessError) as exc:
				fail("Arabic onboarding cleanup", f"{type(exc).__name__}: {exc}")


def time_zone_checks(page: Page) -> None:
	"""Events are stored in site time, so the chart of the map has to end with the current day there."""
	try:
		goto(page, "/desk/camera-archive-map")
		page.wait_for_selector(".cam-map-activity-chart title", state="attached", timeout=30000)
		days = page.locator(".cam-map-activity-chart title").all_text_contents()
		today = page.evaluate("() => frappe.datetime.system_datetime().slice(0, 10)")
	except Exception as exc:
		fail("Map chart days", f"{type(exc).__name__}: {exc}")
		return
	if days[-1].startswith(today):
		note("Map chart days", f"the last day is {today}, as on the site")
	else:
		fail("Map chart days", f"the last bar is '{days[-1]}', but the site has {today}")


def _bench(*args: str) -> str:
	result = subprocess.run(
		["bench", "--site", SITE, *args], cwd=BENCH, check=True, capture_output=True, text=True
	)
	return result.stdout


def get_language() -> str | None:
	"""Current desk language of the smoke user, so a run against a real site restores it."""
	out = _bench("execute", "frappe.db.get_value", "--args", json.dumps(["User", USER, "language"]))
	lines = [line.strip() for line in out.splitlines() if line.strip()]
	if not lines:
		return None
	try:
		return json.loads(lines[-1])
	except json.JSONDecodeError:
		return lines[-1].strip('"')


def set_language(lang: str | None) -> None:
	_bench("execute", "frappe.db.set_value", "--args", json.dumps(["User", USER, "language", lang]))
	_bench("clear-cache")


def main() -> int:
	with sync_playwright() as pw:
		browser = pw.chromium.launch()
		original_language = get_language()
		try:
			if original_language not in (None, "", "en"):
				set_language("en")
			run_pass(browser, "en", english_checks)
			# These two are always one day apart, so one of them never has the date of the site.
			for time_zone in ("Pacific/Honolulu", "Pacific/Kiritimati"):
				run_pass(browser, time_zone, time_zone_checks, time_zone)
			set_language("ar")
			run_pass(browser, "ar", arabic_checks)
		finally:
			set_language(original_language or "en")
		browser.close()
	summary = f"{len(failures)} failure(s), {len(notices)} notice(s)"
	if failures:
		emit_grouped("error", "Browser smoke failures", failures)
	emit_grouped("notice", "Browser smoke results", notices)
	annotate("error" if failures else "notice", "Browser smoke summary", summary)
	(OUT / "summary.json").write_text(json.dumps({"failures": failures, "notices": notices}, indent=2))
	return 1 if failures else 0


if __name__ == "__main__":
	sys.exit(main())
