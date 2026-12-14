frappe.ui.form.on("CAM City", {
	setup(frm) {
		frm.set_query("governorate", () => {
			const filters = { is_active: 1 };
			if (frm.doc.country) filters.country = frm.doc.country;
			return { filters };
		});
	},
	async governorate(frm) {
		if (frm._camLocationSyncing || !frm.doc.governorate) return;
		const result = await frappe.db.get_value(
			"CAM Governorate",
			frm.doc.governorate,
			"country"
		);
		if (result?.message?.country) {
			frm._camLocationSyncing = true;
			try {
				await frm.set_value("country", result.message.country);
			} finally {
				frm._camLocationSyncing = false;
			}
		}
	},
	country(frm) {
		if (frm._camLocationSyncing || !frm.doc.governorate || !frm.doc.country) return;
		frappe.db.get_value("CAM Governorate", frm.doc.governorate, "country").then((result) => {
			if (result?.message?.country && result.message.country !== frm.doc.country) {
				frm._camLocationSyncing = true;
				frm.set_value("governorate", "").finally(() => {
					frm._camLocationSyncing = false;
				});
			}
		});
	},
});
