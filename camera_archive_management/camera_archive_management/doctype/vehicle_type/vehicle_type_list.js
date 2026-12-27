frappe.listview_settings["Vehicle Type"] = {
	formatters: {
		type_name: (value) =>
			frappe.utils.escape_html(
				window.cam_geo?.display_value?.("vehicle_type", value) ?? value ?? ""
			),
		description: (value, _df, doc) =>
			frappe.utils.escape_html(
				window.cam_geo?.reference_description?.(
					"Vehicle Type",
					doc?.type_name || doc?.name,
					value
				) ??
					value ??
					""
			),
	},
};
