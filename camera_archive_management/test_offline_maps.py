"""No map of this app may ask another host for its images: the tile address tells where the cameras are."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
JS = APP_ROOT / "public" / "js"

# Frappe v16 as far as it matters here: the class that starts OpenStreetMap at once, and the control.
HARNESS = r"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const [tools, offline, scenario] = process.argv.slice(1);
const OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const element = () => ({ dataset: {}, style: {}, append() {}, setAttribute() {}, addEventListener() {}, textContent: "" });
const requested = [], sirajCalls = [], removed = [];
const layer = (url, options) => ({ url, options, handlers: {}, on(event, callback) { this.handlers[event] = callback; return this; }, fire(event, data) { this.handlers[event]?.(data); }, getTileUrl(coords) { return `${url}&z=${coords.z}&x=${coords.x}&y=${coords.y}`; }, addTo(map) { map.layers.push(this); if (url) requested.push(url); return this; } });
const L = {
	Icon: { Default: {} }, FeatureGroup: class {},
	map: () => ({ _container: {}, layers: [], setView() { return this; }, removeLayer(layer) { if (!layer) throw new Error("missing street layer"); removed.push(layer); const index = this.layers.indexOf(layer); if (index >= 0) this.layers.splice(index, 1); } }),
	layerGroup: () => layer(), tileLayer: layer,
	GridLayer: { extend: () => class { addTo(map) { map.layers.push(this); return this; } } },
	control: Object.assign(
		() => ({ addTo(map) { this.box = this.onAdd(); map.badge = this.box.dataset.state; return this; }, getContainer() { return this.box; }, remove() {} }),
		{ scale: () => layer() }
	),
};
const configs = {
	local: { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: false },
	none: { layers: [], local: null, fetch_enabled: false },
	cache: { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: false },
	external: { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: true },
	both: { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: true },
	hybrid: { layers: [{ id: "hybrid", minZoom: 0, maxZoom: 19, maxNativeZoom: 12, overlay: true, overlayMaxNativeZoom: 10 }], default_layer: "hybrid", local: null, fetch_enabled: false },
	drawn: { layers: [{ id: "local", minZoom: 0, maxZoom: 19, local: true }], default_layer: "local", local: { id: "local" }, fetch_enabled: false },
	failed: null,
	"siraj-early": { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: false },
	"siraj-late": { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: false },
};
const frappe = {
	views: {}, ui: { form: {} }, provide() {},
	utils: { map_defaults: { image_path: "/x/" }, escape_html: (text) => text },
	dom: { get_unique_id: () => "map-1" },
	get_meta: (doctype) => ({ module: doctype === "Location" ? "Assets" : "Camera Archive Management" }),
	call: () => configs[scenario] ? Promise.resolve({ message: configs[scenario] }) : Promise.reject(new Error("offline")),
};
const window = { L, location: { origin: "https://site.test" } };
const context = vm.createContext({ frappe, window, L, console, document: { createElement: element }, __: (text) => text, setTimeout, clearTimeout });
function sirajBasemap() {
	window.SirajBasemap = { attach(map) { sirajCalls.push(map); return { control() { return { addTo() {} }; } }; } };
}
function sirajWrap() {
	const original = frappe.views.MapView.prototype.setup_map;
	frappe.views.MapView.prototype.setup_map = function () {
		original.apply(this, arguments);
		this.map.removeLayer(this.streetLayer);
		window.SirajBasemap.attach(this.map).control().addTo(this.map);
	};
}
class MapView {
	constructor(doctype) { this.doctype = doctype; this.$result = { html() {} }; }
	setup_map() { this.map = L.map(); this.streetLayer = L.tileLayer(OSM).addTo(this.map); }
	bind_leaflet_locate_control() { this.located = true; }
}
if (scenario === "siraj-early") { sirajBasemap(); frappe.views.MapView = MapView; sirajWrap(); }
for (const file of [tools, offline]) vm.runInContext(fs.readFileSync(file, "utf8"), context);

// Frappe defines both classes later, when somebody opens a list or a form.
if (scenario !== "siraj-early") frappe.views.MapView = MapView;
if (scenario === "siraj-late") { sirajBasemap(); sirajWrap(); }
frappe.ui.form.ControlGeolocation = class {
	constructor(doctype) { this.frm = { doctype }; }
	bind_leaflet_map() { this.map = L.map(); this.streetLayer = L.tileLayer(OSM).addTo(this.map); }
	bind_leaflet_layers_control() { this.layers_control = [this.streetLayer]; }
};
(async () => {
	const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
	const states = [];
	const tiles = [];
	for (const doctype of ["Camera", "Motion Event", "Geo Boundary", "Geo Admin Area", "Geo Gazetteer Place"]) {
		const view = new frappe.views.MapView(doctype);
		view.setup_map();
		await settle();
		assert.ok(view.located, "the locate button of Frappe stays");
		states.push(view.map.badge);
		tiles.push(...view.map.layers.filter((layer) => layer.url));
	}
	const control = new frappe.ui.form.ControlGeolocation("Camera");
	control.bind_leaflet_map();
	control.bind_leaflet_layers_control();
	await settle();
	assert.ok(control.editableLayers, "the drawing tools need their layer");
	assert.equal(control.layers_control, undefined);
	states.push(control.map.badge);
	const ours = [...requested];
	if (scenario.startsWith("siraj-")) assert.equal(sirajCalls.length, 0, "Camera's basemap facade must not call Siraj's Place-protected basemap");
	// A DocType of another app keeps what Frappe gives it.
	new frappe.views.MapView("Location").setup_map();
	assert.equal(requested.at(-1), OSM);
	if (scenario.startsWith("siraj-")) assert.equal(sirajCalls.length, 1, "Siraj still handles other DocTypes");
	console.log(JSON.stringify({ states: [...new Set(states)], urls: [...new Set(ours)], tiles: tiles.map(({url, options}) => ({url, options})), sirajCalls: sirajCalls.length, removed: removed.length }));
})().catch((error) => { console.error(error); process.exit(1); });
"""


MONITOR_HARNESS = r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
let next = 0, provider = {state: 'ready'}; const timers = new Map(), calls = [], handlers = {};
const timer = (callback) => { const id = ++next; timers.set(id, callback); return id; };
const context = vm.createContext({ window: {}, frappe: { call({method, args}) { calls.push({method, args}); return Promise.resolve({message: provider}); } }, document: {}, __: text => text, setTimeout: timer, clearTimeout: id => timers.delete(id) });
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const layer = { on(event, callback) { handlers[event] = callback; return this; }, getTileUrl(coords) { return `/tile?z=${coords.z}&x=${coords.x}&y=${coords.y}`; } };
const coords = {z: 9, x: 305, y: 208}; const image = {naturalWidth: 510, src: 'initial'}; const states = [];
const runTimer = async () => { const [id, callback] = [...timers][0]; timers.delete(id); await callback(); };
(async () => {
  context.window.cam_geo.monitor_tiles(layer, 'standard', value => states.push(value));
  handlers.tileload({tile: image, coords}); assert.deepEqual(states, [true]);
  await runTimer(); assert.equal(calls.length, 1); assert.equal(calls[0].args.layer, 'standard'); assert.match(image.src, /cam_retry=/);
  image.naturalWidth = 256; handlers.tileload({tile: image, coords}); assert.deepEqual(states, [true, false]);
  image.naturalWidth = 510; handlers.tileload({tile: image, coords});
  provider = {state: 'disabled'}; await runTimer(); assert.equal(timers.size, 0);
  handlers.remove(); assert.equal(timers.size, 0);
  const local = {on(event, callback) { handlers[event] = callback; return this; }, getTileUrl: layer.getTileUrl};
  context.window.cam_geo.monitor_tiles(local, 'local'); handlers.tileload({tile: image, coords}); assert.equal(timers.size, 0);
  assert.equal(calls.length, 2);
})().catch(error => { console.error(error); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to run the browser code")
class TestFrappeMapsStayLocal(unittest.TestCase):
	def run_maps(self, scenario):
		done = subprocess.run(
			[
				"node",
				"-e",
				HARNESS,
				str(JS / "camera_geo_tools.js"),
				str(JS / "camera_offline_maps.js"),
				scenario,
			],
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertEqual(done.returncode, 0, done.stderr)
		return json.loads(done.stdout)

	def test_siraj_cache_is_used_even_when_provider_is_enabled(self):
		for scenario, state in (("local", "cache"), ("both", "external")):
			result = self.run_maps(scenario)
			self.assertEqual(result["states"], [state])
			self.assertEqual(len(result["urls"]), 1)
			self.assertRegex(result["urls"][0], r"^/api/method/camera_archive_management\.api\.tiles\.tile\?")

	def test_siraj_substitutes_retry_only_when_provider_allows_recovery(self):
		done = subprocess.run(
			["node", "-e", MONITOR_HARNESS, str(JS / "camera_geo_tools.js")],
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertEqual(done.returncode, 0, done.stderr)

	def test_explicit_siraj_local_layer_is_named_and_never_external(self):
		result = self.run_maps("drawn")
		self.assertEqual(result["states"], ["local"])
		self.assertTrue(all("layer=local" in url for url in result["urls"]))

	def test_without_images_the_map_is_a_grid(self):
		for scenario in ("none", "failed"):
			result = self.run_maps(scenario)
			self.assertEqual(
				{key: result[key] for key in ("states", "urls")}, {"states": ["none"], "urls": []}
			)

	def test_hybrid_overlay_uses_siraj_cap_and_camera_facade(self):
		result = self.run_maps("hybrid")
		self.assertEqual(result["states"], ["cache"])
		self.assertEqual(len(result["urls"]), 2)
		base = next(tile for tile in result["tiles"] if "variant=base" in tile["url"])
		overlay = next(tile for tile in result["tiles"] if "variant=overlay" in tile["url"])
		self.assertEqual(base["options"]["maxNativeZoom"], 12)
		self.assertEqual(overlay["options"]["maxNativeZoom"], 10)
		self.assertEqual(overlay["options"]["pane"], "overlayPane")
		self.assertTrue(
			all(
				url.startswith("/api/method/camera_archive_management.api.tiles.tile?")
				for url in result["urls"]
			)
		)

	def test_shared_cache_and_provider_go_through_this_server_and_are_named(self):
		for scenario in ("cache", "external"):
			result = self.run_maps(scenario)
			self.assertEqual(result["states"], [scenario])
			self.assertRegex(result["urls"][0], r"^/api/method/camera_archive_management\.api\.tiles\.tile\?")

	def test_siraj_can_wrap_map_view_before_or_after_camera(self):
		for scenario in ("siraj-early", "siraj-late"):
			with self.subTest(scenario=scenario):
				result = self.run_maps(scenario)
				self.assertEqual(result["states"], ["cache"])
				self.assertEqual(result["sirajCalls"], 1)
				self.assertEqual(result["removed"], 1 if scenario == "siraj-early" else 6)
				self.assertTrue(
					all(
						url.startswith("/api/method/camera_archive_management.api.tiles.tile?")
						for url in result["urls"]
					)
				)


class TestMapSources(unittest.TestCase):
	def test_no_browser_file_names_a_tile_host(self):
		tile_url = re.compile(r"https?://[^\s\"'`]*(?:\{[zxy]\}|tile|arcgis|mapbox|stadia)", re.I)
		scripts = [
			path for path in APP_ROOT.rglob("*.js") if not {"vendor", "node_modules"} & set(path.parts)
		]
		self.assertGreater(len(scripts), 20)
		self.assertEqual([str(p) for p in scripts if tile_url.search(p.read_text(encoding="utf-8"))], [])


if __name__ == "__main__":
	unittest.main()
