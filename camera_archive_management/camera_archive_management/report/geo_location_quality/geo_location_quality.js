frappe.query_reports["Geo Location Quality"] = {
	filters: [
		{
			fieldname: "camera_area",
			label: __("City"),
			fieldtype: "Link",
			options: "CAM City",
		},
		{
			fieldname: "status",
			context: "Camera",
			label: __("Status"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{ value: "Active", label: window.cam_translate("Active") },
				{ value: "Inactive", label: window.cam_translate("Inactive") },
				{ value: "Maintenance", label: window.cam_translate("Maintenance") },
			],
		},
		{
			fieldname: "lookup_source",
			label: __("Lookup Source / Provenance"),
			fieldtype: "Data",
		},
		{
			fieldname: "only_ambiguous",
			label: __("Only Ambiguous"),
			fieldtype: "Check",
			default: 0,
		},
		{
			fieldname: "only_missing_coordinates",
			label: __("Only Missing Coordinates"),
			fieldtype: "Check",
			default: 0,
		},
		{
			fieldname: "only_missing_admin_area",
			label: __("Only Missing Siraj Boundary"),
			fieldtype: "Check",
			default: 0,
		},
	],
};
