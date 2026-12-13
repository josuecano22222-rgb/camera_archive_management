frappe.query_reports["Camera Fleet Summary"] = {
	filters: [
		{
			fieldname: "group_by",
			label: __("Group By"),
			fieldtype: "Select",
			options: "Camera Area\nCamera Type\nStatus",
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
	],
};
