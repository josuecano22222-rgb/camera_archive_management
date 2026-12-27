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
const layer = (url, options) => ({ url, options, handlers: {}, on(event, callback) { (this.handlers[event] ||= []).push(callback); return this; }, fire(event, data) { this.handlers[event]?.forEach(callback => callback(data)); }, getTileUrl(coords) { return url.replace('{z}', coords.z).replace('{x}', coords.x).replace('{y}', coords.y); }, addTo(map) { map.layers.push(this); if (url) requested.push(url); return this; } });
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
	fallback: { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }, { id: "local", minZoom: 0, maxZoom: 19, local: true }], default_layer: "standard", local: { id: "local", minZoom: 0, maxZoom: 19 }, fetch_enabled: false },
	failed: null,
	"siraj-early": { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: false },
	"siraj-late": { layers: [{ id: "standard", minZoom: 0, maxZoom: 19 }], local: null, fetch_enabled: false },
};
const frappe = {
	views: {}, ui: { form: {} }, provide() {},
	utils: { map_defaults: { image_path: "/x/" }, escape_html: (text) => text },
	dom: { get_unique_id: () => "map-1" },
	get_meta: (doctype) => { if (scenario === "siraj-late" && doctype !== "Location") throw new Error("metadata not ready"); return { module: doctype === "Location" ? "Assets" : "Camera Archive Management" }; },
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
		if (scenario === "fallback" && doctype === "Camera") {
			const base = view.map.layers.find(layer => layer.url?.includes('layer=standard'));
			base.fire('tileerror', {tile: {src: 'missing-1'}, coords: {z: 9, x: 305, y: 208}});
			base.fire('tileerror', {tile: {src: 'missing-2'}, coords: {z: 9, x: 306, y: 208}});
			assert.equal(view.map.layers.filter(layer => layer.url?.includes('layer=local')).length, 1);
			assert.equal(view.map.cam_local_fallback.options.zIndex, 1);
		}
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
  const failures = {on(event, callback) { handlers[event] = callback; return this; }, getTileUrl: layer.getTileUrl};
  context.window.cam_geo.monitor_tiles(failures, 'standard');
  handlers.tileerror({tile: {src: 'missing-1'}, coords}); assert.equal(timers.size, 1);
  handlers.tileerror({tile: {src: 'missing-2'}, coords: {z: 9, x: 306, y: 208}}); assert.equal(timers.size, 0);
  assert.equal(calls.length, 2, 'repeated HTTP errors must not poll a missing endpoint');
  const local = {on(event, callback) { handlers[event] = callback; return this; }, getTileUrl: layer.getTileUrl};
  context.window.cam_geo.monitor_tiles(local, 'local'); handlers.tileload({tile: image, coords}); assert.equal(timers.size, 0);
  assert.equal(calls.length, 2);
})().catch(error => { console.error(error); process.exit(1); });
"""


RUNTIME_HARNESS = r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const scripts = [], markers = [], tiles = [];
const native = { version: '1.2.0', Edit: { Marker: {} }, Marker: function () { this.hooks = native.Marker.hooks; this.hooks.forEach(hook => hook.call(this)); } };
native.Marker.hooks = [];
native.Marker.addInitHook = hook => native.Marker.hooks.push(hook);
const camera = {
  version: '1.9.4',
  map() { return {}; },
  layerGroup() { return { addTo() { return this; }, clearLayers() {}, remove() {} }; },
  divIcon(options) { return options; },
  marker(point) { assert.equal(window.L, native, 'Frappe Draw must retain its global runtime'); markers.push(point); return { addTo() { return this; }, on() { return this; } }; },
  tileLayer(url, options) { const layer = { url, options, addTo(map) { tiles.push({url, options, map}); return this; } }; return layer; },
};
const oldExport = { old: true };
const calls = [];
const element = (tag) => ({ tag, dataset: {}, setAttribute(name, value) { this[name] = value; }, getAttribute(name) { return this[name]; }, addEventListener(name, callback) { this['on' + name] = callback; }, append() {} });
const document = { createElement: element, querySelectorAll: () => [], head: { append(node) { if (node.tag === 'script') scripts.push(node); } } };
const frappe = { call({method, args}) { calls.push({method, args}); if (method.endsWith('.provider')) return Promise.reject(Object.assign(new Error('stale method'), {status: 417})); return Promise.resolve({message: {default_layer: 'standard', provider: {state: args.layer === 'hybrid' ? 'paused' : 'ready'}, local: {id: 'local', minZoom: 0, maxZoom: 19}}}); } };
const context = vm.createContext({document, frappe, __: value => value, setTimeout, clearTimeout});
context.window = context; context.L = native; context.leaflet = oldExport;
const window = context;
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const geo = window.cam_geo;
const map = { _container: {}, on() {}, off() {} };
(async () => {
  const first = geo.leaflet(), second = geo.leaflet(); assert.equal(first, second); assert.equal(scripts.length, 1);
  window.L = camera; window.leaflet = camera; scripts[0].onload();
  assert.equal(await first, camera); assert.equal(window.L, native); assert.equal(window.leaflet, oldExport);
  assert.equal(await geo.leaflet(), camera); assert.equal(scripts.length, 1);
  native.Marker.addInitHook(function () { assert.ok(window.L.Edit.Marker); }); new native.Marker();
  assert.deepEqual(Array.from(geo.coordinates('0', '0')), [0, 0]);
  assert.deepEqual(Array.from(geo.coordinates('52.5250000', '5.7180000')), [52.525, 5.718]);
  assert.deepEqual(Array.from(geo.coordinates('٥٢' + String.fromCodePoint(0x66b) + '٣٧', '۴' + String.fromCodePoint(0x66b) + '۹')), [52.37, 4.9]);
  for (const pair of [['', '0'], ['0', ''], [true, 0], [0, 181], [91, 0], ['12x', '4'], ['1e2', 0]]) assert.equal(geo.coordinates(...pair), null);
  const editor = new geo.ViewEditor(camera, map, {latitude: '0', longitude: '0', fov_enabled: 0}, {readonly: true});
  assert.deepEqual(Array.from(editor.point()), [0, 0]); assert.deepEqual(Array.from(markers[0]), [0, 0]);
  editor.set({latitude: '52.5250000', longitude: '5.7180000'}); assert.deepEqual(Array.from(markers[1]), [52.525, 5.718]);
  assert.equal((await geo.tile_provider('standard')).state, 'ready');
  assert.equal((await geo.tile_provider('hybrid')).state, 'paused');
  assert.equal((await geo.tile_provider('standard')).state, 'ready');
  assert.equal(calls.filter(call => call.method.endsWith('.provider')).length, 1);
  assert.equal(calls.filter(call => call.method.endsWith('.config') && call.args.layer === 'hybrid').length, 1);
  assert.equal(calls.filter(call => call.method.endsWith('.config') && call.args.layer === 'standard').length, 2, 'the selected provider is refreshed even when the default is requested');
  const fallback = geo.local_fallback(camera, map, {local: {id: 'local', minZoom: 0, maxZoom: 19}}, 'standard');
  assert.equal(geo.local_fallback(camera, map, {local: {id: 'local'}}, 'standard'), undefined);
  assert.equal(tiles.length, 1); assert.equal(tiles[0].options.zIndex, 1); assert.match(tiles[0].url, /layer=local/);
  assert.equal(geo.local_fallback(camera, map, {local: {id: 'local'}}, 'local'), undefined);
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

	def test_camera_leaflet_draw_coordinates_and_provider_fallback_coexist(self):
		done = subprocess.run(
			["node", "-e", RUNTIME_HARNESS, str(JS / "camera_geo_tools.js")],
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertEqual(done.returncode, 0, done.stderr)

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
		self.assertEqual(base["options"]["zIndex"], 2)
		self.assertEqual(overlay["options"]["zIndex"], 3)
		self.assertTrue(
			all(
				url.startswith("/api/method/camera_archive_management.api.tiles.tile?")
				for url in result["urls"]
			)
		)

	def test_repeated_tile_errors_show_siraj_local_fallback_below_provider(self):
		result = self.run_maps("fallback")
		self.assertEqual(result["states"], ["cache"])
		base = next(tile for tile in result["tiles"] if "layer=standard" in tile["url"])
		local = next(tile for tile in result["tiles"] if "layer=local" in tile["url"])
		self.assertEqual(base["options"]["zIndex"], 2)
		self.assertEqual(local["options"]["zIndex"], 1)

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
