frappe.query_reports["Camera Coverage"] = {
	filters: [
		{
			fieldname: "group_by",
			label: __("Group By"),
			fieldtype: "Select",
			options: "Camera Area\nCamera Type\nStatus\nLookup Source",
			default: "Camera Area",
			reqd: 1,
		},
		{
			fieldname: "camera_area",
			label: __("Camera Area"),
			fieldtype: "Link",
			options: "Camera Area",
		},
		{
			fieldname: "camera_type",
			label: __("Camera Type"),
			fieldtype: "Link",
			options: "Camera Type",
		},
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: "\nActive\nInactive\nMaintenance",
		},
		{
			fieldname: "lookup_source",
			label: __("Lookup Source"),
			fieldtype: "Data",
		},
		{
			fieldname: "only_missing_coordinates",
			label: __("Only Missing Coordinates"),
			fieldtype: "Check",
		},
	],
};
