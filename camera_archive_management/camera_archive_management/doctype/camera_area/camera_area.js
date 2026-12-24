frappe.ui.form.on("Camera Area", {
	setup(frm) {
		frm.set_query("default_governorate", () => ({
			filters: frm.doc.default_country ? { country: frm.doc.default_country } : {},
		}));
		frm.set_query("default_city", () => ({
			filters: frm.doc.default_governorate
				? { governorate: frm.doc.default_governorate }
				: {},
		}));
	},
	refresh(frm) {
		render_area_editor(frm);
		if (frm.is_new()) return;
		frm.add_custom_button(
			__("Open map"),
			() => {
				frappe.route_options = { area: frm.doc.name, view: "camera" };
				frappe.set_route("camera-archive-map");
			},
			__("Camera Archive")
		);
	},
	geo_boundary: render_area_editor,
});

// Draws the outline and the coverage targets. The form stores them with its own Save button.
function render_area_editor(frm) {
	const wrapper = frm.fields_dict.area_editor?.$wrapper?.get(0);
	const geo = window.cam_geo;
	if (!wrapper || !geo) return;
	frm._cam_area_map?.remove();
	frm._cam_area_map = null;
	const can_write = Boolean(frm.perm[0]?.write);
	const canvas = geo.el("div", { class: "cam-geo-map" });
	const status = geo.el("p", { class: "text-muted small", "aria-live": "polite" });
	const tools = geo.el("div", { class: "cam-geo-buttons" });
	wrapper.replaceChildren(status, tools, canvas);

	const start = async () => {
		const L = await geo.leaflet();
		if (frm._cam_area_map || !canvas.isConnected) return;
		const map = (frm._cam_area_map = L.map(canvas).setView([20, 0], 2));
		geo.add_basemap(L, map);
		const targets = L.layerGroup().addTo(map);
		let adding = false;
		const editor = new geo.PolygonEditor(L, map, {
			onchange: (geometry) => {
				frm.set_value("area_geometry", geometry ? JSON.stringify(geometry) : "");
				tell();
			},
		});
		editor.readonly = !can_write;
		const tell = () => {
			status.textContent = editor.drawing
				? __("Click the corners of the area, then choose Finish polygon.")
				: adding
				? __("Click the place that a camera must see.")
				: frm.doc.area_geometry
				? __("This outline is used instead of the linked boundary.")
				: frm.doc.geo_boundary
				? __("The linked boundary is used. Draw an outline to replace it.")
				: __("Draw an outline to measure how much of the area the cameras see.");
			finish.hidden = undo.hidden = !editor.drawing;
		};
		const draw_targets = () => {
			targets.clearLayers();
			(frm.doc.coverage_targets || []).forEach((row) => {
				const place = [geo.number(row.latitude), geo.number(row.longitude)];
				if (place.includes(null)) return;
				const marker = L.marker(place, {
					draggable: can_write,
					icon: L.divIcon({ className: "cam-geo-target", iconSize: [18, 18] }),
				})
					.bindTooltip(
						geo.el("span", {
							text: `${__(row.target_type || "")} ${row.description || ""}`.trim(),
						})
					)
					.addTo(targets);
				marker.on("dragend", () => {
					const point = marker.getLatLng();
					frappe.model.set_value(row.doctype, row.name, {
						latitude: point.lat.toFixed(7),
						longitude: point.lng.toFixed(7),
					});
				});
			});
		};
		const finish = geo.button(__("Finish polygon"), () => editor.finish(), { primary: true });
		const undo = geo.button(__("Undo corner"), () => editor.undo());
		if (can_write) {
			tools.append(
				geo.button(__("Draw outline"), () => {
					adding = false;
					editor.start();
					tell();
				}),
				undo,
				finish,
				geo.button(__("Remove outline"), () => {
					editor.set_geometry(null);
					editor.changed();
				}),
				geo.button(__("Add coverage target"), () => {
					adding = true;
					tell();
				})
			);
		}
		map.on("click", (event) => {
			if (!adding || editor.drawing) return;
			adding = false;
			frm.add_child("coverage_targets", {
				target_type: "Gate",
				priority: "Medium",
				latitude: event.latlng.lat.toFixed(7),
				longitude: event.latlng.lng.toFixed(7),
			});
			frm.refresh_field("coverage_targets");
			frm.dirty();
			draw_targets();
			tell();
		});
		let shape = null;
		try {
			shape = JSON.parse(frm.doc.area_geometry || "null");
		} catch (_error) {
			status.textContent = __("The stored outline cannot be read.");
		}
		const parts = shape?.type === "MultiPolygon" ? shape.coordinates.length : 1;
		let outline = shape;
		if (shape && parts === 1 && window.cam_fov.lat_lngs(shape)[0].length === 1)
			editor.set_geometry(shape);
		else {
			// Shown as it is: more than one part, holes, or the boundary that is linked.
			if (!shape && !frm.is_new())
				outline = (await geo.call("fov.area_shape", { area: frm.doc.name })).outline;
			if (outline)
				L.geoJSON(outline, {
					style: { color: "#7c3aed", weight: 2, dashArray: "8 5", fillOpacity: 0.05 },
					interactive: false,
				}).addTo(map);
		}
		draw_targets();
		tell();
		if (outline) map.fitBounds(L.geoJSON(outline).getBounds().pad(0.1));
		else if (targets.getLayers().length) map.setView(targets.getLayers()[0].getLatLng(), 16);
	};
	// The map is on a tab that is closed at first.
	new IntersectionObserver((entries) => {
		if (!entries.some((entry) => entry.isIntersecting)) return;
		if (frm._cam_area_map) frm._cam_area_map.invalidateSize();
		else
			start().catch((error) => {
				status.textContent = error.message;
			});
	}).observe(canvas);
}
