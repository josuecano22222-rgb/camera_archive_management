frappe.query_reports["Camera Activity Report"] = {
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
			fieldname: "camera_area",
			label: __("Camera Area"),
			fieldtype: "Link",
			options: "Camera Area",
		},
		{
			fieldname: "status",
			label: __("Camera Status"),
			fieldtype: "Select",
			options: "\nActive\nInactive\nMaintenance",
		},
	],
};
