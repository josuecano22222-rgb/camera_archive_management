frappe.query_reports["Coverage Gap Report"] = {
	filters: [
		{
			fieldname: "camera_area",
			label: __("Camera Area"),
			fieldtype: "Link",
			options: "Camera Area",
		},
		{
			fieldname: "only_gaps",
			label: __("Only Gaps"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "include_demo",
			label: __("Include Demo Records"),
			fieldtype: "Check",
		},
	],
};
