frappe.query_reports["Vehicle Activity Report"] = {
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
			fieldname: "vehicle",
			label: __("CAM Vehicle"),
			fieldtype: "Link",
			options: "CAM Vehicle",
		},
		{
			fieldname: "vehicle_type",
			label: __("Vehicle Type"),
			fieldtype: "Link",
			options: "Vehicle Type",
		},
		{
			fieldname: "status",
			context: "CAM Vehicle",
			label: __("Vehicle Status"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{ value: "Active", label: window.cam_translate("Active") },
				{ value: "Inactive", label: window.cam_translate("Inactive") },
			],
		},
	],
};
