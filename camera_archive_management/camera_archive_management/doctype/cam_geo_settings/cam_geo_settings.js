frappe.ui.form.on("CAM Geo Settings", {
	refresh(frm) {
		frm.add_custom_button(
			__("Open Camera map"),
			() => frappe.set_route("camera-archive-map"),
			__("Spatial Tools")
		);
		if (frappe.perm.has_perm("Geo Settings", 0, "read"))
			frm.add_custom_button(
				__("Open Siraj Geo Settings"),
				() => frappe.set_route("Form", "Geo Settings", "Geo Settings"),
				__("Spatial Tools")
			);
		frm.set_intro(
			__(
				"Siraj Research owns geographic data, basemaps, providers, fetching and caches. Camera-only motion and verification settings remain here. Legacy geographic settings are preserved read-only."
			),
			"blue"
		);
	},
});
