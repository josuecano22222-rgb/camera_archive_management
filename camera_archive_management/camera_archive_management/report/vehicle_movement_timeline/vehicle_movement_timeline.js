frappe.query_reports["Vehicle Movement Timeline"] = {
	filters: [
		{
			fieldname: "start_date",
			label: __("Start Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_days(frappe.datetime.get_today(), -30),
		},
		{
			fieldname: "end_date",
			label: __("End Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
		{
			fieldname: "vehicle",
			label: __("Vehicle"),
			fieldtype: "Link",
			options: "CAM Vehicle",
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
