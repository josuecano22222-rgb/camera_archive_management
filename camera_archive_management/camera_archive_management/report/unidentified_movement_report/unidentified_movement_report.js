frappe.query_reports["Unidentified Movement Report"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_days(frappe.datetime.get_today(), -30),
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
		{
			fieldname: "camera",
			label: __("Camera"),
			fieldtype: "Link",
			options: "Camera",
		},
		{
			fieldname: "motion_type",
			label: __("Movement Type"),
			fieldtype: "Select",
			options: "\nEntry\nExit",
		},
		{
			fieldname: "camera_area",
			label: __("Camera Area"),
			fieldtype: "Link",
			options: "Camera Area",
		},
	],
};
