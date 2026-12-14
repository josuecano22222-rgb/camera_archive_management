frappe.ui.form.on("CAM Street", {
	setup(frm) {
		frm.set_query("city", () => {
			const filters = { is_active: 1 };
			if (frm.doc.country) filters.country = frm.doc.country;
			if (frm.doc.governorate) filters.governorate = frm.doc.governorate;
			return { filters };
		});
	},
	async city(frm) {
		if (frm._camLocationSyncing || !frm.doc.city) return;
		const result = await frappe.db.get_value("CAM City", frm.doc.city, [
			"country",
			"governorate",
		]);
		if (!result?.message) return;
		frm._camLocationSyncing = true;
		try {
			await frm.set_value({
				country: result.message.country,
				governorate: result.message.governorate,
			});
		} finally {
			frm._camLocationSyncing = false;
		}
	},
	country(frm) {
		if (frm._camLocationSyncing || !frm.doc.city || !frm.doc.country) return;
		frappe.db.get_value("CAM City", frm.doc.city, "country").then((result) => {
			if (result?.message?.country && result.message.country !== frm.doc.country) {
				frm._camLocationSyncing = true;
				frm.set_value({ governorate: "", city: "" }).finally(() => {
					frm._camLocationSyncing = false;
				});
			}
		});
	},
	governorate(frm) {
		if (frm._camLocationSyncing || !frm.doc.city || !frm.doc.governorate) return;
		frappe.db.get_value("CAM City", frm.doc.city, "governorate").then((result) => {
			if (
				result?.message?.governorate &&
				result.message.governorate !== frm.doc.governorate
			) {
				frm._camLocationSyncing = true;
				frm.set_value("city", "").finally(() => {
					frm._camLocationSyncing = false;
				});
			}
		});
	},
});
