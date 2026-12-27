// Frappe draws the Map view of a list and the Geolocation field with tiles of OpenStreetMap. The
// address of a tile says which place is on the screen, so an outside service would learn where the
// cameras are. For the DocTypes of this app, both get the basemaps of this app, and the layers of
// Frappe are never made. Other apps on the site keep the maps of Frappe.
(function () {
	const MODULE = "Camera Archive Management";
	const MAP_DOCTYPES = new Set([
		"Camera",
		"Motion Event",
		"Geo Boundary",
		"Geo Admin Area",
		"Geo Gazetteer Place",
	]);
	const is_ours = (doctype) => {
		if (!doctype) return false;
		if (MAP_DOCTYPES.has(doctype)) return true;
		try {
			return frappe.get_meta(doctype)?.module === MODULE;
		} catch (_) {
			return false;
		}
	};
	const camera_maps = new WeakSet();

	// Frappe loads its list code when somebody opens a list. The change must be in place before
	// the first map is made: a later change comes after the first tiles were already requested.
	function when_defined(owner, name, change) {
		let value = owner[name];
		if (value) change(value);
		Object.defineProperty(owner, name, {
			configurable: true,
			enumerable: true,
			get: () => value,
			set(next) {
				value = next;
				if (next) change(next);
			},
		});
	}

	function make_map(id) {
		const L = window.L;
		L.Icon.Default.imagePath = frappe.utils.map_defaults.image_path;
		const map = L.map(id).setView([20, 0], 2);
		map.cam_leaflet = L;
		camera_maps.add(map);
		// Siraj 2.14 removes streetLayer without checking it. Also tolerate a missing
		// layer if another app or an older Desk build replaces setup_map after ours.
		const remove = map.removeLayer;
		map.removeLayer = function (layer) {
			if (!layer) return this;
			return remove.call(this, layer);
		};
		window.cam_geo.add_basemap(L, map);
		return map;
	}

	// Siraj 2.14's MapView wrapper removes Frappe's street layer and attaches its own basemap.
	// Camera's basemap is already installed through the Camera-reader facade; attaching Siraj's
	// browser controller a second time would call Place-protected endpoints directly.
	when_defined(window, "SirajBasemap", (basemap) => {
		if (basemap.__cam_facade || typeof basemap.attach !== "function") return;
		const original = basemap.attach;
		basemap.attach = function (map) {
			if (!camera_maps.has(map)) return original.apply(this, arguments);
			return {
				control() {
					return { addTo: () => {} };
				},
			};
		};
		basemap.__cam_facade = true;
	});

	frappe.provide("frappe.views");
	when_defined(frappe.views, "MapView", (view) => {
		const prototype = view.prototype;
		if (!prototype || prototype.__cam_offline_map_patch) return;
		const original = prototype.setup_map;
		prototype.setup_map = function () {
			if (!is_ours(this.doctype)) return original.apply(this, arguments);
			this.map_id = frappe.dom.get_unique_id();
			this.$result.html(`<div id="${this.map_id}" class="map-view-container"></div>`);
			this.map = make_map(this.map_id);
			// Siraj unconditionally removes Frappe's street layer, even when Camera supplied the map.
			// A real but empty layer satisfies that contract without requesting outside tiles.
			this.streetLayer = window.L.layerGroup().addTo(this.map);
			this.bind_leaflet_locate_control();
		};
		prototype.__cam_offline_map_patch = true;
	});

	frappe.provide("frappe.ui.form");
	when_defined(frappe.ui.form, "ControlGeolocation", (control) => {
		const prototype = control.prototype;
		if (!prototype || prototype.__cam_offline_map_patch) return;
		const { bind_leaflet_map, bind_leaflet_layers_control } = prototype;
		const owner = (control) => control.frm?.doctype || control.doctype;
		prototype.bind_leaflet_map = function () {
			if (!is_ours(owner(this))) return bind_leaflet_map.apply(this, arguments);
			this.map = make_map(this.map_id);
			this.editableLayers = new window.L.FeatureGroup();
		};
		prototype.bind_leaflet_layers_control = function () {
			if (!is_ours(owner(this))) return bind_leaflet_layers_control.apply(this, arguments);
		};
		prototype.__cam_offline_map_patch = true;
	});
})();
