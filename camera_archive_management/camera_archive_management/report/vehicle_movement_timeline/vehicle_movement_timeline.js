const cam_timeline_translate = window.cam_translate || globalThis.__ || ((value) => value);

frappe.query_reports["Vehicle Movement Timeline"] = {
	filters: [
		{
			fieldname: "start_date",
			label: cam_timeline_translate("Start Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_days(frappe.datetime.get_today(), -30),
		},
		{
			fieldname: "end_date",
			label: cam_timeline_translate("End Date"),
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
