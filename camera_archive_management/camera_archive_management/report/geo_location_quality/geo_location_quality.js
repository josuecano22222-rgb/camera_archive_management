frappe.query_reports["Geo Location Quality"] = {
	filters: [
		{
			fieldname: "camera_area",
			label: __("Camera Area"),
			fieldtype: "Link",
			options: "Camera Area",
		},
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: "\nActive\nInactive\nMaintenance",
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
			label: __("Only Missing Admin Area"),
			fieldtype: "Check",
			default: 0,
		},
	],
};
