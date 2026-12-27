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
			context: "Motion Event",
			label: __("Movement Type"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{ value: "Entry", label: window.cam_translate("Entry") },
				{ value: "Exit", label: window.cam_translate("Exit") },
			],
		},
		{
			fieldname: "camera_area",
			label: __("City"),
			fieldtype: "Link",
			options: "CAM City",
		},
	],
};
