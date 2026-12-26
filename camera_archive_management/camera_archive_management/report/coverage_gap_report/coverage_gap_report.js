frappe.query_reports["Coverage Gap Report"] = {
	filters: [
		{
			fieldname: "boundary",
			label: __("Siraj Boundary"),
			fieldtype: "Link",
			options: "Admin Boundary",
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
