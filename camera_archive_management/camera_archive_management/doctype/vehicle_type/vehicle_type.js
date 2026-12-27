// Copyright (c) 2026, Camera Archive Management and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vehicle Type", {
	refresh(frm) {
		window.cam_geo?.reference_form?.(frm);
	},
	description(frm) {
		window.cam_geo?.reference_form?.(frm);
	},
	type_name(frm) {
		window.cam_geo?.reference_form?.(frm);
	},
});
