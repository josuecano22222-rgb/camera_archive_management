frappe.ui.form.on("Motion Event", {
	refresh(frm) {
		// The map leaves out cancelled movements, so it has nothing to show for one.
		if (!frm.is_new() && frm.doc.docstatus < 2) {
			frm.add_custom_button(
				__("Show movement on map"),
				() => {
					frappe.route_options = { event: frm.doc.name, view: "movement" };
					frappe.set_route("camera-archive-map");
				},
				__("Camera Archive")
			);
		}
		inherit_camera_importance(frm);
		show_event_vehicle(frm);
		show_camera_place(frm);
		show_recent_vehicles(frm);
		if (!frm.is_new()) add_event_actions(frm);
	},
	camera(frm) {
		inherit_camera_importance(frm);
		show_camera_place(frm);
		show_recent_vehicles(frm);
	},
	importance(frm) {
		frm.__cam_importance_request = (frm.__cam_importance_request || 0) + 1;
		frm.__cam_importance_inherited = false;
	},
	vehicle(frm) {
		show_event_vehicle(frm);
	},
	after_save(frm) {
		if (!frm.doc.docstatus) show_nearby_camera_alert(frm);
	},
	on_submit(frm) {
		show_nearby_camera_alert(frm);
	},
});

// The place comes from the camera and is stored with the event when it is saved.
async function show_camera_place(frm) {
	const camera = frm.doc.camera;
	const field = frm.fields_dict.camera;
	if (!frm.is_new() || !camera) return field?.set_description("");
	const result = await frappe.db.get_value("Camera", camera, ["camera_name", "area", "address"]);
	if (frm.doc.camera !== camera) return;
	const { camera_name, area, address } = result?.message || {};
	const place = [camera_name, area, address].filter(Boolean).join(" · ");
	// Frappe reads a description as HTML.
	field.set_description(
		place ? frappe.utils.escape_html(`${__("Will be stored with the event")}: ${place}`) : ""
	);
}

async function show_recent_vehicles(frm) {
	const field = frm.fields_dict.vehicle;
	const geo = window.cam_geo;
	const wrapper = field?.$wrapper?.get(0);
	if (!wrapper || !geo) return;
	wrapper.querySelector(".cam-geo-recent")?.remove();
	if (!frm.is_new() || !frappe.model.can_read("CAM Vehicle")) return;
	const camera = frm.doc.camera;
	const rows = await geo.call("events.recent_vehicles", { camera: camera || undefined });
	if (frm.doc.camera !== camera || !rows.length) return;
	wrapper.querySelector(".cam-geo-recent")?.remove();
	wrapper.append(
		geo.el(
			"div",
			{ class: "cam-geo-buttons cam-geo-recent" },
			geo.el("span", { class: "text-muted small", text: __("Recent:") }),
			...rows
				.slice(0, 6)
				.map((row) =>
					geo.button(row.vehicle_number || row.vehicle_name || row.name, () =>
						frm.set_value("vehicle", row.name)
					)
				)
		)
	);
}

function add_event_actions(frm) {
	const group = __("Camera Archive");
	const copy = (motion_type) =>
		frappe.new_doc("Motion Event", {
			camera: frm.doc.camera,
			motion_type,
			vehicle: frm.doc.vehicle,
			vehicle_color: frm.doc.vehicle_color,
			person_count: frm.doc.person_count,
			subject_description: frm.doc.subject_description,
			importance: frm.doc.importance,
			track_id: frm.doc.track_id,
			detected_at: frappe.datetime.now_datetime(),
		});
	if (frappe.model.can_create("Motion Event")) {
		frm.add_custom_button(__("Duplicate"), () => copy(frm.doc.motion_type), group);
		frm.add_custom_button(
			__("Opposite event"),
			() => copy(frm.doc.motion_type === "Entry" ? "Exit" : "Entry"),
			group
		);
	}
	if (frm.doc.docstatus === 2) return;
	frm.add_custom_button(
		__("Where next?"),
		async () => {
			const data = await window.cam_geo.call("events.next_cameras", { event: frm.doc.name });
			const dialog = new frappe.ui.Dialog({
				title: __("Cameras to check next"),
				fields: [{ fieldname: "body", fieldtype: "HTML" }],
			});
			dialog.fields_dict.body.$wrapper.append(...window.cam_event_tools.suggestions(data));
			dialog.show();
		},
		group
	);
	if (frappe.model.can_write("Camera Incident Case"))
		frm.add_custom_button(
			__("Add to case"),
			() => window.cam_event_tools.case_dialog({ events: [frm.doc.name] }),
			group
		);
}

async function inherit_camera_importance(frm) {
	if (!frm.is_new() || !frm.doc.camera) return;
	if (frm.doc.importance && !frm.__cam_importance_inherited) return;
	const existingImportance = frm.doc.importance;
	const cameraName = frm.doc.camera;
	const request = (frm.__cam_importance_request || 0) + 1;
	frm.__cam_importance_request = request;
	try {
		const result = await frappe.db.get_value("Camera", cameraName, "importance");
		const configuredDefault = await frappe.db.get_single_value(
			"CAM Geo Settings",
			"default_motion_importance"
		);
		if (frm.doc.camera !== cameraName || frm.__cam_importance_request !== request) return;
		if (frm.doc.importance !== existingImportance && !frm.__cam_importance_inherited) return;
		const importance = result?.message?.importance || configuredDefault || "Medium";
		if (frm.doc.importance !== importance) await frm.set_value("importance", importance);
		frm.__cam_importance_inherited = true;
	} catch (_error) {
		// The server remains authoritative when an operator saves the event.
	}
}

function show_nearby_camera_alert(frm) {
	const rows = (Array.isArray(frm.doc.nearby_cameras) ? frm.doc.nearby_cameras : []).filter(
		(row) => row.camera
	);
	if (!rows.length) return;

	const phase = frm.doc.docstatus === 1 ? __("submitted") : __("saved");
	const signature = `${frm.doc.docstatus}:${rows
		.map((row) => `${row.camera}:${row.note || ""}`)
		.join("|")}`;
	if (frm.__camNearbyCameraAlerted === signature) return;
	frm.__camNearbyCameraAlerted = signature;

	const list = rows.slice(0, 8).map((row) => {
		const camera = frappe.utils.escape_html(row.camera);
		const relationship = String(row.note || "").startsWith("Configured connection")
			? __("configured camera connection")
			: __("within the configured nearby-camera radius");
		const details = [relationship];
		if (row.distance_m !== null && row.distance_m !== undefined && row.distance_m !== "") {
			const distance = Number(row.distance_m);
			if (Number.isFinite(distance)) details.push(`${distance.toFixed(1)} m`);
		}
		if (row.bearing_compass) details.push(frappe.utils.escape_html(row.bearing_compass));
		if (row.area) details.push(__("area: {0}", [frappe.utils.escape_html(row.area)]));
		return `<li><strong>${camera}</strong> — ${details.join(" · ")}</li>`;
	});
	if (rows.length > list.length) {
		list.push(`<li>${__("and {0} more camera(s)", [rows.length - list.length])}</li>`);
	}

	frappe.msgprint({
		title: __("Nearby camera alert"),
		message: `<p>${__("Movement {0}. Other camera coverage is available for this location:", [
			phase,
		])}</p><ul>${list.join("")}</ul>`,
		indicator: "orange",
	});
}

async function show_event_vehicle(frm) {
	const host = frm.fields_dict.vehicle_visual?.$wrapper;
	if (!host) return;
	host.empty();
	if (!frm.doc.vehicle) return;
	try {
		const vehicle = await frappe.db.get_doc("CAM Vehicle", frm.doc.vehicle);
		let image = vehicle.vehicle_image;
		if (!image && vehicle.vehicle_type) {
			const result = await frappe.db.get_value(
				"Vehicle Type",
				vehicle.vehicle_type,
				"vehicle_type_image"
			);
			image = result?.message?.vehicle_type_image;
		}
		if (image && /^\/(?:private\/)?files\//.test(image)) {
			const img = document.createElement("img");
			img.src = image;
			img.alt = vehicle.vehicle_name || __("Vehicle movement icon");
			img.className = "cam-vehicle-preview";
			host.append(img);
		} else {
			const fallback = document.createElement("div");
			fallback.className = "cam-vehicle-preview-fallback cam-map-user-location-point";
			fallback.setAttribute("aria-label", __("No user-configured vehicle image"));
			host.append(fallback);
		}
	} catch (error) {
		const fallback = document.createElement("div");
		fallback.className = "cam-vehicle-preview-fallback cam-map-user-location-point";
		fallback.setAttribute("aria-label", __("Vehicle image unavailable"));
		host.append(fallback);
	}
}
