frappe.listview_settings["Camera Type"] = {
	formatters: {
		type_name: (value) =>
			frappe.utils.escape_html(
				window.cam_geo?.display_value?.("camera_type", value) ?? value ?? ""
			),
		description: (value, _df, doc) =>
			frappe.utils.escape_html(
				window.cam_geo?.reference_description?.(
					"Camera Type",
					doc?.type_name || doc?.name,
					value
				) ??
					value ??
					""
			),
	},
};
