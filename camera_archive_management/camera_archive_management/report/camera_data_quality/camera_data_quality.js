frappe.query_reports["Camera Data Quality"] = {
	filters: [
		{
			fieldname: "camera_area",
			label: __("City"),
			fieldtype: "Link",
			options: "CAM City",
		},
		{
			fieldname: "status",
			context: "Camera",
			label: __("Status"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{ value: "Active", label: window.cam_translate("Active") },
				{ value: "Inactive", label: window.cam_translate("Inactive") },
				{ value: "Maintenance", label: window.cam_translate("Maintenance") },
			],
			default: "Active",
		},
		{
			fieldname: "problem",
			label: __("Problem"),
			fieldtype: "Select",
			options: [
				{ value: "", label: __("Any") },
				{ value: "position", label: __("No coordinates") },
				{ value: "view", label: __("No field of view") },
				{ value: "verified", label: __("Field of view not verified") },
				{ value: "photo", label: __("No photo") },
				{ value: "area", label: __("No city") },
				{ value: "serial", label: __("Serial number used twice") },
			],
		},
		{
			fieldname: "include_demo",
			label: __("Include Demo Records"),
			fieldtype: "Check",
		},
	],
};
