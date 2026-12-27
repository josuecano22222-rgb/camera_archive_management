"""Standalone regressions for the Camera form's shared location and coverage map."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "camera_archive_management" / "doctype" / "camera" / "camera.js"

HARNESS = r"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const handlers = {};
class Element {
  constructor() { this.children = []; this.listeners = {}; this.style = {}; this.isConnected = true; this.textContent = ""; this.className = ""; }
  set innerHTML(value) { this.markup = value; }
  get innerHTML() { return this.markup || ""; }
  append(child) { this.children.push(child); }
  prepend(child) { this.children.unshift(child); }
  replaceChildren(...children) { this.children = children; }
  querySelector(selector) { return this.selectors?.[selector] || null; }
  querySelectorAll() { return []; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  get() { return this; }
}
const maps = [], editors = [];
const L = { map() { const map = { setView() { return this; }, invalidateSize() {}, remove() { this.removed = true; } }; maps.push(map); return map; } };
class ViewEditor {
  constructor(L, map, values, options) { Object.assign(this, {map, values, options}); editors.push(this); }
  set(values) { this.values = {...this.values, ...values}; }
  fit() {}
  destroy() { this.destroyed = true; }
}
const window = { L, setTimeout() {}, cam_geo: { leaflet: () => Promise.resolve(L), coordinates(latitude, longitude) { if (latitude === null || longitude === null || latitude === "" || longitude === "") return null; const lat = Number(latitude), lon = Number(longitude); return Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lat, lon] : null; }, add_basemap() {}, ViewEditor, el: () => new Element(), position_input: () => new Element(), view_controls: () => ({ refresh() {} }) } };
const document = { createElement: () => new Element(), querySelector: () => ({}), querySelectorAll: () => [{href: "https://site.test/assets/camera_archive_management/vendor/leaflet/leaflet.css"}], head: new Element() };
const frappe = {
  ui: { form: { on(doctype, value) { handlers[doctype] = value; } } },
  db: { async get_value(doctype, name) {
    if (doctype === "CAM City") return {message: {country: "Netherlands", governorate: "Flevoland"}};
    if (doctype === "CAM Street") return {message: {country: "Netherlands", governorate: "Flevoland", city: "Dronten"}};
    return {message: {country: "Netherlands"}};
  } },
  async call({method, args}) {
    if (method.endsWith("resolve_coordinates")) return {message: {external_result: {display_name: "Dronten, Netherlands", address: {country: "Netherlands", country_code: "nl", state: "Flevoland", city: "Dronten", road: "Main Street"}}}};
    const rows = { Country: [{name: "Netherlands", country_name: "Netherlands", code: "nl"}], "CAM Governorate": [{name: "Flevoland", governorate_name: "Flevoland", country: "Netherlands"}], "CAM City": [{name: "Dronten", city_name: "Dronten", governorate: "Flevoland", country: "Netherlands"}], "CAM Street": [{name: "Main Street", street_name: "Main Street", city: "Dronten"}] };
    return {message: rows[args.doctype] || []};
  }
};
const context = vm.createContext({frappe, window, document, URL, __: (value) => value, console});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + "\nthis.api = {render_camera_location_picker, reverse_camera_location};", context);
const wrapper = new Element();
const field = { $wrapper: { get: () => wrapper } };
const frm = { fields_dict: {location_map_picker: field}, doc: {__islocal: 1, latitude: "0", longitude: "0"}, perm: [{write: 1}], is_read_only: () => false, wrapper: {get: () => new Element()}, async set_value(key, value) { if (typeof key === "string") this.doc[key] = value; else Object.assign(this.doc, key); } };
const originalQuery = wrapper.querySelector.bind(wrapper);
wrapper.querySelector = (selector) => selector === ".cam-camera-location-map" ? (wrapper.mapElement || null) : originalQuery(selector);
const originalAppend = wrapper.append.bind(wrapper);
wrapper.append = (host) => {
  originalAppend(host);
  const map = new Element(); map.className = "cam-camera-location-map"; wrapper.mapElement = map;
  const search = new Element(), button = new Element(), reverse = new Element(), status = new Element(), tools = new Element();
  host.selectors = {".cam-camera-location-map": map, ".cam-location-search": search, ".cam-location-search-button": button, ".cam-location-reverse-button": reverse, ".cam-location-status": status, ".cam-camera-location-tools": tools};
  frm.testHost = host;
};
(async () => {
  const camera = handlers.Camera;
  const queries = {};
  frm.set_query = (field, callback) => { queries[field] = callback; };
  camera.setup(frm);
  frm.doc.country = "Netherlands"; frm.doc.province = "Flevoland"; frm.doc.city = "Dronten";
  assert.deepEqual({...queries.province().filters}, {is_active: 1, country: "Netherlands"});
  assert.deepEqual({...queries.city().filters}, {is_active: 1, governorate: "Flevoland"});
  assert.deepEqual({...queries.street().filters}, {is_active: 1, city: "Dronten"});
  await camera.city(frm);
  assert.equal(frm.doc.province, "Flevoland");
  assert.equal(frm.doc.street, "");
  await camera.street(frm);
  frm.doc.street = "Main Street";
  await camera.street(frm);
  assert.equal(frm.doc.city, "Dronten");

  context.api.render_camera_location_picker(frm);
  await Promise.resolve(); await Promise.resolve();
  assert.equal(editors.length, 1);
  assert.equal(editors[0].options.reposition, true);
  assert.equal(editors[0].options.readonly, false);
  await editors[0].options.onchange({latitude: "0", longitude: "0"});
  assert.equal(frm.doc.location_source, "Manual map");
  await context.api.reverse_camera_location(frm, frm.testHost);
  assert.equal(frm.doc.address, "Dronten, Netherlands");
  assert.equal(frm.doc.city, "Dronten");
  assert.equal(frm.doc.street, "Main Street");
  assert.equal(frm.testHost.querySelector(".cam-location-status").textContent, "Dronten, Netherlands");

  wrapper.mapElement._camMap = maps[0];
  context.api.render_camera_location_picker(frm);
  assert.equal(editors[0].destroyed, true);
  assert.equal(maps[0].removed, true);
  await Promise.resolve(); await Promise.resolve();
  assert.equal(editors.length, 2);
  assert.equal(frm._camLocationMapGeneration, 2);
})().catch((error) => { console.error(error); process.exit(1); });
"""


class TestCameraFormMap(unittest.TestCase):
	@unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the Camera form map")
	def test_picker_hierarchy_reposition_and_reverse_lookup(self):
		result = subprocess.run(
			["node", "-e", HARNESS, str(SCRIPT)], capture_output=True, text=True, check=False
		)
		self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
	unittest.main()
