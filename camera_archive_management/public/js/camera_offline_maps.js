// Frappe draws the Map view of a list and the Geolocation field with tiles of OpenStreetMap. The
// address of a tile says which place is on the screen, so an outside service would learn where the
// cameras are. For the DocTypes of this app, both get the basemaps of this app, and the layers of
// Frappe are never made. Other apps on the site keep the maps of Frappe.
(function () {
	const MODULE = "Camera Archive Management";
	const is_ours = (doctype) => Boolean(doctype) && frappe.get_meta(doctype)?.module === MODULE;

	// Frappe loads its list code when somebody opens a list. The change must be in place before
	// the first map is made: a later change comes after the first tiles were already requested.
	function when_defined(owner, name, change) {
		let value = owner[name];
		if (value) change(value.prototype);
		Object.defineProperty(owner, name, {
			configurable: true,
			enumerable: true,
			get: () => value,
			set(next) {
				value = next;
				if (next) change(next.prototype);
			},
		});
	}

	function make_map(id) {
		window.L.Icon.Default.imagePath = frappe.utils.map_defaults.image_path;
		const map = window.L.map(id).setView([20, 0], 2);
		window.cam_geo.add_basemap(window.L, map);
		return map;
	}

	frappe.provide("frappe.views");
	when_defined(frappe.views, "MapView", (prototype) => {
		const original = prototype.setup_map;
		prototype.setup_map = function () {
			if (!is_ours(this.doctype)) return original.apply(this, arguments);
			this.map_id = frappe.dom.get_unique_id();
			this.$result.html(`<div id="${this.map_id}" class="map-view-container"></div>`);
			this.map = make_map(this.map_id);
			this.bind_leaflet_locate_control();
		};
	});

	frappe.provide("frappe.ui.form");
	when_defined(frappe.ui.form, "ControlGeolocation", (prototype) => {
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
	});
})();
