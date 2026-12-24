frappe.query_reports["Camera Data Quality"] = {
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
			default: "Active",
		},
		{
			fieldname: "problem",
			label: __("Problem"),
			fieldtype: "Select",
			options: [
				{ value: "", label: __("Any") },
				{ value: "position", label: __("No coordinates") },
				{ value: "view", label: __("No field of view") },
				{ value: "verified", label: __("Field of view not verified") },
				{ value: "photo", label: __("No photo") },
				{ value: "area", label: __("No area") },
				{ value: "serial", label: __("Serial number used twice") },
			],
		},
		{
			fieldname: "include_demo",
			label: __("Include Demo Records"),
			fieldtype: "Check",
		},
	],
};
