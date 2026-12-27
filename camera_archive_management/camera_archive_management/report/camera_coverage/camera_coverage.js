frappe.query_reports["Camera Coverage"] = {
	filters: [
		{
			fieldname: "group_by",
			label: __("Group By"),
			fieldtype: "Select",
			options: "City\nCamera Type\nStatus\nLookup Source",
			default: "City",
			reqd: 1,
		},
		{
			fieldname: "camera_area",
			label: __("City"),
			fieldtype: "Link",
			options: "CAM City",
		},
		{
			fieldname: "camera_type",
			label: __("Camera Type"),
			fieldtype: "Link",
			options: "Camera Type",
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
