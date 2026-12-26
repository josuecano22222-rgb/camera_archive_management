frappe.query_reports["Coverage Gap Report"] = {
	filters: [
		{
			fieldname: "boundary",
			label: __("Siraj Boundary"),
			fieldtype: "Link",
			options: "Admin Boundary",
			get_query: () =>
				"camera_archive_management.camera_archive_management.report.coverage_gap_report.coverage_gap_report.boundary_query",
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
