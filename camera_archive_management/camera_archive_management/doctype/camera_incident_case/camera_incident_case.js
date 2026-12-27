frappe.ui.form.on("Camera Incident Case", {
	setup(frm) {
		frm.set_query("motion_event", "exhibits", () => ({ filters: { docstatus: ["<", 2] } }));
	},
	refresh(frm) {
		render_timeline(frm);
		if (frm.is_new()) return;
		if (frm.doc.legal_hold)
			frm.dashboard.set_headline(
				__("Legal hold: the exhibits of this case cannot be deleted."),
				"orange"
			);
		if (!frappe.model.can_export("Camera Incident Case")) return;
		const geo = window.cam_geo;
		const group = __("Export");
		frm.add_custom_button(
			__("Bundle with checksums (ZIP)"),
			() => geo.download("cases.export_case", { case: frm.doc.name }),
			group
		);
		frm.add_custom_button(
			__("Report to print or save as PDF"),
			async () => {
				const report = await geo.call("cases.case_report", { case: frm.doc.name });
				const page = new DOMParser().parseFromString(report.html, "text/html");
				const body = document.createElement("div");
				body.append(...page.body.children);
				geo.print_html(frm.doc.name, body);
			},
			group
		);
	},
});

async function render_timeline(frm) {
	const wrapper = frm.fields_dict.case_timeline?.$wrapper?.get(0);
	const geo = window.cam_geo;
	if (!wrapper || !geo) return;
	wrapper.replaceChildren();
	if (frm.is_new() || !(frm.doc.exhibits || []).length) {
		wrapper.append(
			geo.el("p", {
				class: "text-muted",
				text: __(
					"Add events or cameras below. Saved exhibits appear here in order of time."
				),
			})
		);
		return;
	}
	const data = await geo.call("cases.case_timeline", { case: frm.doc.name });
	if (data.case !== frm.doc.name) return;
	wrapper.replaceChildren(
		geo.el(
			"ol",
			{ class: "cam-geo-timeline" },
			...data.entries.map((entry) => {
				const event = entry.event || {};
				const facts = [
					event.motion_type && geo.display_value("motion_type", event.motion_type),
					event.camera_name_snapshot || entry.camera,
					event.address_snapshot,
					event.vehicle,
					event.subject_description,
					event.confidence && geo.display_value("confidence", event.confidence),
				];
				return geo.el(
					"li",
					{ class: entry.cancelled ? "is-cancelled" : "" },
					geo.el("strong", {
						text: `${entry.exhibit_label} · ${
							entry.detected_at
								? frappe.datetime.str_to_user(String(entry.detected_at))
								: __("Camera")
						}`,
					}),
					entry.cancelled && geo.el("em", { text: ` ${__("Cancelled")}` }),
					geo.el("div", { text: facts.filter(Boolean).join(" · ") }),
					entry.note && geo.el("div", { class: "text-muted", text: entry.note })
				);
			})
		)
	);
}
