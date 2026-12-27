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
			label: __("City"),
			fieldtype: "Link",
			options: "CAM City",
		},
		{
			fieldname: "status",
			context: "Camera",
			label: __("Camera Status"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{ value: "Active", label: window.cam_translate("Active") },
				{ value: "Inactive", label: window.cam_translate("Inactive") },
				{ value: "Maintenance", label: window.cam_translate("Maintenance") },
			],
		},
	],
};
