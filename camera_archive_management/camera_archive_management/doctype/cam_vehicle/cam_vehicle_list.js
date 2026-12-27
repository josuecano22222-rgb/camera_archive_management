frappe.listview_settings["CAM Vehicle"] = {
	formatters: {
		vehicle_type: (value, df) => window.cam_geo.reference_link("vehicle_type", value, df),
	},
};
