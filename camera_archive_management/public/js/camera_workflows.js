// Dialogs for entering and handing out records: camera wizard, CSV import, movement entry, cases,
// identity cards and photo notes. Each dialog shows what it will do before it saves.
(function () {
	const __ = window.cam_translate || globalThis.__ || ((value) => value);
	const geo = () => window.cam_geo;
	const el = (...args) => geo().el(...args);
	const button = (...args) => geo().button(...args);
	const call = (...args) => geo().call(...args);
	const alert = (message, indicator = "orange") => frappe.show_alert({ message, indicator });
	const PRIORITY = "\nLow\nMedium\nHigh\nCritical";

	// --- camera wizard ------------------------------------------------------------------------

	const STEPS = () => [
		[__("Identity"), ["identity"]],
		[__("Location"), ["place"]],
		[__("Coverage"), []],
		[__("Details and photos"), ["details"]],
		[__("Review"), ["review"]],
	];

	// What two cameras of the same kind share. Names, numbers, places and secrets stay out.
	const SIMILAR = [
		"camera_type",
		"camera_category",
		"account",
		"configuration_type",
		"importance",
		"country",
		"province",
		"city",
		"street",
		"fov_enabled",
		"fov_shape",
		"bearing_deg",
		"horizontal_fov_deg",
		"view_range_m",
		"near_range_m",
		"mount_type",
		"mount_height_m",
		"tilt_deg",
		"indoor_outdoor",
		"sensor_size",
		"focal_length_mm",
		"resolution_px",
	];
	const VIEW = [
		"fov_enabled",
		"fov_shape",
		"bearing_deg",
		"horizontal_fov_deg",
		"view_range_m",
		"near_range_m",
		"fov_geometry",
		"fov_source",
	];

	async function similar(name) {
		const source = await frappe.db.get_doc("Camera", name);
		const defaults = {};
		for (const field of SIMILAR) if (source[field]) defaults[field] = source[field];
		if (defaults.fov_shape === "Polygon") {
			// A drawn shape belongs to one place.
			for (const field of VIEW) delete defaults[field];
		}
		if (defaults.fov_enabled) defaults.fov_source = "Estimated";
		open({ defaults, title: __("Camera like {0}", [source.camera_name || name]) });
	}

	function open({ defaults = {}, title, onsaved } = {}) {
		const view = {
			latitude: defaults.latitude || "",
			longitude: defaults.longitude || "",
			fov_enabled: defaults.fov_enabled ?? 0,
			fov_shape: "Wedge",
			bearing_deg: 0,
			horizontal_fov_deg: 60,
			view_range_m: 0,
			near_range_m: 0,
		};
		for (const field of VIEW) if (defaults[field] !== undefined) view[field] = defaults[field];
		let step = 0;
		let map;
		let leaflet;
		let editor;
		let controls;
		let fitted = false;
		const side = el("div", { class: "cam-geo-controls", hidden: true });
		let location_source = defaults.location_source || "";
		const link = (fieldname, label, options, more = {}) => ({
			fieldname,
			label,
			fieldtype: "Link",
			options,
			default: defaults[fieldname],
			...more,
		});
		const column = { fieldtype: "Column Break" };
		const section = (fieldname) => ({ fieldtype: "Section Break", fieldname });
		const dialog = new frappe.ui.Dialog({
			title: title || __("New camera"),
			size: "extra-large",
			fields: [
				{ fieldtype: "HTML", fieldname: "steps" },
				section("identity"),
				{ fieldname: "camera_name", label: __("Camera Name"), fieldtype: "Data" },
				{ fieldname: "serial_number", label: __("Serial Number"), fieldtype: "Data" },
				{
					fieldname: "registration_code",
					label: __("Registration Code (ID)"),
					fieldtype: "Data",
				},
				{
					fieldname: "status",
					label: __("Status"),
					fieldtype: "Select",
					options: "Active\nInactive\nMaintenance",
					default: "Active",
				},
				column,
				link("camera_type", __("Type"), "Camera Type"),
				link("account", __("Account"), "Camera Account"),
				{
					fieldname: "importance",
					label: __("Priority"),
					fieldtype: "Select",
					options: PRIORITY,
					default: defaults.importance,
				},
				section("place"),
				link("country", __("Country"), "Country"),
				link("province", __("Governorate"), "CAM Governorate"),
				link("city", __("City"), "CAM City", { onchange: () => area_defaults() }),
				link("street", __("Street"), "CAM Street"),
				column,
				{ fieldname: "paste", fieldtype: "HTML" },
				{
					fieldname: "latitude",
					label: __("Latitude"),
					fieldtype: "Data",
					default: view.latitude,
					onchange: () => typed_position(),
				},
				{
					fieldname: "longitude",
					label: __("Longitude"),
					fieldtype: "Data",
					default: view.longitude,
					onchange: () => typed_position(),
				},
				{
					fieldname: "location_accuracy_m",
					label: __("Location Accuracy (m)"),
					fieldtype: "Float",
				},
				{ fieldname: "address", label: __("Street Address"), fieldtype: "Small Text" },
				section("details"),
				{
					fieldname: "mount_type",
					label: __("Mount Type"),
					fieldtype: "Select",
					options: "\nWall\nPole\nCeiling",
					default: defaults.mount_type,
				},
				{
					fieldname: "mount_height_m",
					label: __("Mount Height (m)"),
					fieldtype: "Float",
					default: defaults.mount_height_m,
				},
				{
					fieldname: "indoor_outdoor",
					label: __("Indoor / Outdoor"),
					fieldtype: "Select",
					options: "\nIndoor\nOutdoor",
					default: defaults.indoor_outdoor,
				},
				{
					fieldname: "installation_date",
					label: __("Installation Date"),
					fieldtype: "Date",
				},
				column,
				{
					fieldname: "description",
					label: __("Description"),
					fieldtype: "Text",
				},
				{ fieldname: "photos", fieldtype: "HTML" },
				section("review"),
				{ fieldname: "summary", fieldtype: "HTML" },
				section("map"),
				{ fieldname: "map", fieldtype: "HTML" },
			],
			primary_action_label: __("Next"),
			primary_action: () => (step === STEPS().length - 1 ? save() : go(step + 1)),
			secondary_action_label: __("Back"),
			secondary_action: () => step && go(step - 1),
		});
		const html = (field) => dialog.fields_dict[field].$wrapper.get(0);
		const photos = el("input", { type: "file", accept: "image/*", multiple: true });
		html("photos").append(geo().labelled(__("Photos"), photos));
		html("paste").append(
			geo().position_input((position) => {
				location_source = "GPS entry";
				dialog.set_values({
					latitude: String(position.latitude),
					longitude: String(position.longitude),
				});
				typed_position();
				editor?.fit();
			})
		);

		// The administrative city fills its ancestors; no operational zone is needed.
		async function area_defaults() {
			const area = dialog.get_value("city");
			if (!area) return;
			const shape = await call("fov.area_shape", { area });
			for (const [field, value] of Object.entries(shape.defaults)) {
				if (!value) continue;
				if (field === "view_range_m") {
					if (!Number(editor?.values.view_range_m ?? view.view_range_m)) {
						view.view_range_m = value;
						editor?.set({ view_range_m: value });
					}
				} else if (!dialog.get_value(field)) await dialog.set_value(field, value);
			}
			if (shape.outline && map) {
				const outline = leaflet
					.geoJSON(shape.outline, {
						style: { color: "#7c3aed", weight: 2, dashArray: "8 5", fill: false },
						interactive: false,
					})
					.addTo(map);
				if (!editor.point() && step === 1) map.fitBounds(outline.getBounds());
			}
		}

		function typed_position() {
			if (!editor) return;
			const latitude = dialog.get_value("latitude");
			const longitude = dialog.get_value("longitude");
			if (latitude === editor.values.latitude && longitude === editor.values.longitude)
				return;
			editor.set({ latitude, longitude });
			controls.refresh();
		}

		// A hidden map has no size, so its first position waits until the step is open.
		function show_map() {
			if (!map || (step !== 1 && step !== 2)) return;
			map.invalidateSize();
			if (!fitted && editor.point()) editor.fit();
			fitted = true;
		}

		async function make_map() {
			leaflet = await geo().leaflet();
			const L = leaflet;

			const canvas = el("div", { class: "cam-geo-map" });
			html("map").append(el("div", { class: "cam-geo-form-editor" }, canvas, side));
			map = L.map(canvas).setView([20, 0], 2);
			geo().add_basemap(L, map);
			editor = new (geo().ViewEditor)(L, map, view, {
				onchange: (changes) => {
					if ("latitude" in changes) {
						location_source = "Manual map";
						dialog.set_values({
							latitude: changes.latitude,
							longitude: changes.longitude,
						});
					}
					if (VIEW.some((field) => field in changes && field !== "fov_source"))
						editor.values.fov_source = changes.fov_source || "Manual";
				},
			});
			controls = geo().view_controls(editor, side);
			show_map();
			area_defaults();
		}

		function go(next) {
			if (step === 0 && next > 0 && !dialog.get_value("camera_name")?.trim())
				return alert(__("Enter a camera name."));
			if (step === 2 && next > 2 && editor?.polygon.drawing && !editor.polygon.finish())
				return;
			step = next;
			STEPS().forEach(([, sections], index) => {
				for (const name of sections)
					dialog.fields_dict[name].wrapper.toggle?.(index === step);
			});
			const on_map = step === 1 || step === 2;
			dialog.fields_dict.map.$wrapper.closest(".form-section").toggle(on_map);
			geo().refill(
				html("steps"),
				el(
					"ol",
					{ class: "cam-geo-steps" },
					...STEPS().map(([label], index) =>
						el("li", {
							text: label,
							class: index === step ? "is-current" : index < step ? "is-done" : "",
							"aria-current": index === step ? "step" : null,
						})
					)
				)
			);
			dialog
				.get_primary_btn()
				.text(step === STEPS().length - 1 ? __("Create camera") : __("Next"));
			dialog.get_secondary_btn().prop("disabled", !step);
			side.hidden = step !== 2;
			side.parentElement?.classList.toggle("is-wide", step !== 2);
			if (on_map) window.setTimeout(show_map, 50);
			if (step === STEPS().length - 1) review();
		}

		function document_values() {
			const values = dialog.get_values(true) || {};
			const doc = { ...defaults, doctype: "Camera" };
			for (const [field, value] of Object.entries(values))
				if (value !== undefined && value !== null) doc[field] = value;
			for (const field of ["steps", "paste", "photos", "summary", "map"]) delete doc[field];
			doc.camera_name = (doc.camera_name || "").trim();
			for (const field of VIEW) doc[field] = editor.values[field] ?? null;
			if (!Number(doc.fov_enabled)) for (const field of VIEW) delete doc[field];
			else if (doc.fov_shape !== "Polygon") delete doc.fov_geometry;
			if (doc.latitude && location_source) doc.location_source = location_source;
			return doc;
		}

		async function review() {
			const doc = document_values();
			const host = html("summary");
			geo().refill(host, el("p", { class: "text-muted", text: __("Checking…") }));
			const hints = await call("fov.possible_duplicates", {
				camera_name: doc.camera_name,
				serial_number: doc.serial_number || undefined,
				latitude: doc.latitude || undefined,
				longitude: doc.longitude || undefined,
				area: doc.city || undefined,
			}).catch(() => []);
			const line = (label, value) =>
				value ? el("tr", {}, el("th", { text: label }), el("td", { text: value })) : null;
			geo().refill(
				host,
				...hints.map((hint) =>
					el("div", {
						class: `alert ${hint.blocks ? "alert-danger" : "alert-warning"}`,
						text: hint.message,
					})
				),
				!doc.latitude &&
					el("div", {
						class: "alert alert-warning",
						text: __("Without coordinates this camera is not on the map."),
					}),
				el(
					"table",
					{ class: "table table-sm" },
					line(__("Camera Name"), doc.camera_name),
					line(__("Serial Number"), doc.serial_number),
					line(__("Registration Code (ID)"), doc.registration_code),
					line(__("Type"), geo().display_value("camera_type", doc.camera_type)),
					line(__("Account"), doc.account),
					line(__("Priority"), geo().display_value("importance", doc.importance)),
					line(__("City"), doc.city),
					line(
						__("Coordinates"),
						doc.latitude && doc.longitude && `${doc.latitude}, ${doc.longitude}`
					),
					line(__("Street Address"), doc.address),
					line(
						__("Field of View"),
						doc.fov_enabled ? geo().describe(doc) : __("Not recorded")
					),
					line(__("Mount Type"), geo().display_value("mount_type", doc.mount_type)),
					line(__("Photos"), photos.files.length ? String(photos.files.length) : "")
				)
			);
			dialog.get_primary_btn().prop(
				"disabled",
				hints.some((hint) => hint.blocks)
			);
		}

		async function save() {
			dialog.get_primary_btn().prop("disabled", true);
			let saved;
			try {
				const response = await frappe.call({
					method: "frappe.client.insert",
					args: { doc: document_values() },
					type: "POST",
					freeze: true,
				});
				saved = response.message;
			} catch (_error) {
				dialog.get_primary_btn().prop("disabled", false);
				return;
			}
			try {
				await add_photos(saved, [...photos.files]);
			} catch (error) {
				frappe.msgprint({
					title: __("Photos"),
					message: frappe.utils.escape_html(
						`${__("The camera is saved, but a photo could not be added.")} ${
							error.message || ""
						}`
					),
					indicator: "orange",
				});
			}
			dialog.hide();
			alert(
				__("Camera {0} created.", [frappe.utils.escape_html(saved.camera_name)]),
				"green"
			);
			if (onsaved) onsaved(saved);
			else frappe.set_route("Form", "Camera", saved.name);
		}

		dialog.$wrapper.addClass("cam-geo-dialog");
		dialog.$wrapper.on("hidden.bs.modal", () => {
			editor?.destroy();
			map?.remove();
			map = null;
		});
		dialog.show();
		go(0);
		make_map().catch((error) => {
			geo().refill(html("map"), el("p", { class: "text-muted", text: error.message }));
		});
		return dialog;
	}

	async function upload(file, doctype, docname) {
		const form = new FormData();
		form.append("file", file, file.name);
		form.append("is_private", "1");
		form.append("doctype", doctype);
		form.append("docname", docname);
		const response = await fetch("/api/method/upload_file", {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" },
			body: form,
		});
		if (!response.ok) throw new Error(`${file.name}: ${response.status}`);
		return (await response.json()).message;
	}

	async function add_photos(camera, files) {
		if (!files.length) return;
		const gallery = JSON.parse(camera.camera_photos_json || "[]");
		for (const file of files) {
			const stored = await upload(file, "Camera", camera.name);
			gallery.push({
				url: stored.file_url,
				caption: file.name.replace(/\.[^.]+$/, ""),
				description: "",
				is_primary: gallery.length === 0,
				sort_order: gallery.length,
			});
		}
		await frappe.call({
			method: "frappe.client.set_value",
			type: "POST",
			args: {
				doctype: "Camera",
				name: camera.name,
				fieldname: { camera_photos_json: JSON.stringify(gallery) },
			},
		});
	}

	// --- identity card ------------------------------------------------------------------------

	async function print_card(name) {
		const card = await call("camera_table.camera_card", { camera: name });
		const code = el("img", {
			class: "qr",
			alt: __("QR code of the camera record"),
			src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(card.qr_svg)}`,
		});
		return geo().print_html(
			card.name,
			el(
				"div",
				{ class: "card" },
				el(
					"div",
					{},
					el("h2", { text: card.name }),
					el(
						"table",
						{},
						...card.facts.map((fact) =>
							el(
								"tr",
								{},
								el("th", { text: fact.label }),
								el("td", { text: fact.value })
							)
						)
					)
				),
				el("div", {}, code, el("small", { text: card.url, dir: "ltr" }))
			),
			{
				style: ".card{display:flex;gap:16px;border:2px solid #172033;border-radius:8px;padding:12px;max-width:170mm}.card>div:first-child{flex:1}h2{margin:0 0 8px}.qr{width:42mm;height:42mm;display:block}small{font-size:8px;word-break:break-all;display:block;width:42mm}",
			}
		);
	}

	// --- CSV import ---------------------------------------------------------------------------

	const IMPORTS = {
		Camera: {
			title: () => __("Import cameras from CSV"),
			preview: "camera_table.preview_camera_import",
			run: "camera_table.import_cameras",
			template: "camera_table.camera_import_template",
		},
		"Motion Event": {
			title: () => __("Import events from CSV"),
			preview: "events.preview_event_import",
			run: "events.import_events",
			template: "events.event_import_template",
		},
	};

	function csv_import(doctype, onsaved) {
		const methods = IMPORTS[doctype];
		let content = "";
		let mapping = null;
		const dialog = new frappe.ui.Dialog({
			title: methods.title(),
			size: "extra-large",
			fields: [
				{ fieldname: "file", fieldtype: "HTML" },
				{
					fieldname: "date_order",
					fieldtype: "Select",
					label: __("Dates in the file"),
					options: [
						{ value: "YMD", label: __("Year-month-day (2026-01-31)") },
						{ value: "DMY", label: __("Day-month-year (31/01/2026)") },
						{ value: "MDY", label: __("Month-day-year (01/31/2026)") },
					],
					default: "YMD",
					onchange: () => content && preview(),
				},
				{
					fieldname: "skip_errors",
					fieldtype: "Check",
					label: __("Skip rows with errors"),
				},
				...(doctype === "Motion Event"
					? [
							{
								fieldname: "submit",
								fieldtype: "Check",
								label: __("Submit the events after they are saved"),
							},
					  ]
					: []),
				{ fieldname: "result", fieldtype: "HTML" },
			],
			primary_action_label: __("Import"),
			async primary_action(values) {
				if (!content) return alert(__("Choose a CSV file."));
				const done = await call(
					methods.run,
					{
						content,
						mapping: JSON.stringify(mapping),
						date_order: values.date_order,
						skip_errors: values.skip_errors ? 1 : 0,
						...(doctype === "Motion Event" ? { submit: values.submit ? 1 : 0 } : {}),
					},
					"POST",
					{ freeze: true }
				);
				dialog.hide();
				frappe.msgprint({
					title: __("Import finished"),
					message: __("{0} records added, {1} rows skipped.", [
						done.created,
						done.skipped,
					]),
					indicator: "green",
				});
				onsaved?.(done);
			},
		});
		const file = el("input", {
			type: "file",
			accept: ".csv,text/csv",
			onchange: async () => {
				if (!file.files.length) return;
				const buffer = await file.files[0].arrayBuffer();
				try {
					content = new TextDecoder("utf-8", { fatal: true }).decode(buffer);
				} catch (_error) {
					content = "";
					return alert(__("Save the file as UTF-8 text first."), "red");
				}
				mapping = null;
				preview();
			},
		});
		dialog.fields_dict.file.$wrapper.append(
			el(
				"div",
				{ class: "cam-geo-buttons" },
				file,
				button(__("Download template"), () => geo().download(methods.template))
			),
			el("p", {
				class: "text-muted small",
				text: __("The file is checked first. Existing records are never changed."),
			})
		);

		async function preview() {
			const host = dialog.fields_dict.result.$wrapper.get(0);
			const data = await call(
				methods.preview,
				{
					content,
					mapping: mapping ? JSON.stringify(mapping) : undefined,
					date_order: dialog.get_value("date_order"),
				},
				"POST"
			);
			mapping = data.mapping;
			dialog.get_primary_btn().prop("disabled", !data.ready);
			const fields = [
				["", __("Do not import")],
				...data.fields.map((row) => [row.value, row.label]),
			];
			const labels = Object.fromEntries(data.fields.map((row) => [row.value, row.label]));
			const used = Object.values(mapping);
			geo().refill(
				host,
				el("p", {
					class: "cam-geo-import-total",
					text: __("{0} rows: {1} ready, {2} with errors, {3} already present", [
						data.total,
						data.ready,
						data.with_errors,
						data.duplicates,
					]),
				}),
				data.missing.length > 0 &&
					el("div", {
						class: "alert alert-danger",
						text: __("Choose a column for: {0}", [
							data.missing.map((field) => labels[field] || field).join(", "),
						]),
					}),
				el(
					"div",
					{ class: "cam-geo-mapping" },
					...data.header.map((column) =>
						geo().labelled(
							column,
							geo().select(fields, mapping[column] || "", (value) => {
								mapping = { ...mapping, [column]: value };
								preview();
							})
						)
					)
				),
				el(
					"div",
					{ class: "cam-geo-table" },
					el(
						"table",
						{ class: "table table-sm" },
						el(
							"thead",
							{},
							el(
								"tr",
								{},
								el("th", { text: __("Line") }),
								el("th", { text: __("Result") }),
								...used.map((field) => el("th", { text: labels[field] || field }))
							)
						),
						el(
							"tbody",
							{},
							...data.rows.map((row) =>
								el(
									"tr",
									{
										class: row.errors.length
											? "is-error"
											: row.duplicate
											? "is-skipped"
											: "",
									},
									el("td", { text: row.line }),
									el("td", {
										text: row.errors.length
											? row.errors.join(" ")
											: row.duplicate
											? __("Already present, will be skipped")
											: (row.warnings || []).join(" ") || __("Ready"),
									}),
									...used.map((field) =>
										el("td", { text: row.values[field] ?? "" })
									)
								)
							)
						)
					)
				),
				data.total > data.rows.length &&
					el("p", {
						class: "text-muted small",
						text: __("The first {0} rows are shown.", [data.rows.length]),
					})
			);
		}
		dialog.show();
		dialog.get_primary_btn().prop("disabled", true);
		return dialog;
	}

	// --- several events at once ---------------------------------------------------------------

	function sequence_dialog({ camera, onsaved } = {}) {
		const now = frappe.datetime.now_datetime();
		const dialog = new frappe.ui.Dialog({
			title: __("Log a sequence of events"),
			size: "large",
			fields: [
				{
					fieldname: "vehicle",
					fieldtype: "Link",
					options: "CAM Vehicle",
					label: __("Vehicle"),
				},
				{ fieldname: "vehicle_color", fieldtype: "Data", label: __("Vehicle Color") },
				{ fieldname: "person_count", fieldtype: "Int", label: __("Person Count") },
				{ fieldtype: "Column Break" },
				{
					fieldname: "subject_description",
					fieldtype: "Small Text",
					label: __("Subject Description"),
				},
				{
					fieldname: "confidence",
					fieldtype: "Select",
					options: "Certain\nProbable\nUncertain",
					default: "Certain",
					label: __("Confidence"),
				},
				{
					fieldname: "track_id",
					fieldtype: "Data",
					label: __("Track ID"),
					description: __("Leave empty to give this movement a new track ID."),
				},
				{ fieldtype: "Section Break" },
				{
					fieldname: "events",
					fieldtype: "Table",
					label: __("One row for each camera, in any order"),
					reqd: 1,
					data: [{ camera, detected_at: now, motion_type: "Entry" }],
					fields: [
						{
							fieldname: "camera",
							fieldtype: "Link",
							options: "Camera",
							label: __("Camera"),
							in_list_view: 1,
							reqd: 1,
						},
						{
							fieldname: "detected_at",
							fieldtype: "Datetime",
							label: __("Detected At"),
							in_list_view: 1,
							reqd: 1,
							default: now,
						},
						{
							fieldname: "motion_type",
							fieldtype: "Select",
							options: "Entry\nExit",
							label: __("Motion Type"),
							in_list_view: 1,
							reqd: 1,
							default: "Entry",
						},
						{
							fieldname: "notes",
							fieldtype: "Small Text",
							label: __("Notes"),
							in_list_view: 1,
						},
					],
				},
			],
			primary_action_label: __("Save events"),
			async primary_action(values) {
				const shared = {};
				for (const field of [
					"vehicle",
					"vehicle_color",
					"person_count",
					"subject_description",
					"confidence",
				])
					if (values[field]) shared[field] = values[field];
				const events = (values.events || []).map((row) => ({
					...shared,
					camera: row.camera,
					detected_at: row.detected_at,
					motion_type: row.motion_type,
					notes: row.notes || "",
				}));
				if (!events.length) return alert(__("Add at least one event."));
				const done = await call(
					"events.create_sequence",
					{ events: JSON.stringify(events), track_id: values.track_id || undefined },
					"POST",
					{ freeze: true }
				);
				dialog.hide();
				alert(__("{0} events saved as drafts.", [done.events.length]), "green");
				if (onsaved) onsaved(done);
				else if (done.track_id)
					frappe.set_route("List", "Motion Event", { track_id: done.track_id });
			},
		});
		dialog.show();
		return dialog;
	}

	function track_dialog(names, onsaved) {
		const dialog = new frappe.ui.Dialog({
			title: __("Group {0} events", [names.length]),
			fields: [
				{
					fieldname: "track_id",
					fieldtype: "Data",
					label: __("Track ID"),
					description: __("Leave empty to give this movement a new track ID."),
				},
				{
					fieldname: "remove",
					fieldtype: "Check",
					label: __("Take them out of their track"),
				},
			],
			primary_action_label: __("Save"),
			async primary_action(values) {
				const done = await call(
					"events.set_track",
					{
						events: JSON.stringify(names),
						track_id: values.track_id || undefined,
						remove: values.remove ? 1 : 0,
					},
					"POST"
				);
				dialog.hide();
				alert(
					done.track_id
						? __("Track {0}: {1} events", [
								frappe.utils.escape_html(done.track_id),
								done.events,
						  ])
						: __("The events are no longer in a track."),
					"green"
				);
				onsaved?.(done);
			},
		});
		dialog.show();
	}

	function case_dialog({ events = [], cameras = [] }) {
		const dialog = new frappe.ui.Dialog({
			title: __("Add to case"),
			fields: [
				{
					fieldname: "case",
					fieldtype: "Link",
					options: "Camera Incident Case",
					label: __("Case"),
					reqd: 1,
					get_query: () => ({ filters: { is_archived: 0 } }),
				},
			],
			primary_action_label: __("Add"),
			async primary_action(values) {
				const done = await call(
					"cases.add_exhibits",
					{
						case: values.case,
						events: JSON.stringify(events),
						cameras: JSON.stringify(cameras),
					},
					"POST"
				);
				dialog.hide();
				alert(
					done.added
						? __("{0} exhibits added.", [done.added])
						: __("Everything was in this case already."),
					"green"
				);
			},
		});
		dialog.show();
	}

	// --- where next, comparison ---------------------------------------------------------------

	function suggestions(data) {
		if (!data.suggestions.length)
			return [el("p", { text: __("No active camera is within reach of this event.") })];
		const time = (value) => frappe.datetime.str_to_user(String(value).slice(0, 19));
		return [
			el("p", {
				class: "text-muted small",
				text:
					data.direction_deg === null
						? __(
								"Direction of travel unknown: the event has no earlier event in its track."
						  )
						: `${__("Direction of travel")}: ${data.direction_deg}° ${__(
								window.cam_fov.compass(data.direction_deg)
						  )}`,
			}),
			...data.suggestions.map((row, index) =>
				el(
					"details",
					{ class: "cam-geo-result", open: index === 0 },
					el(
						"summary",
						{},
						el("a", {
							href: "#",
							text: `${index + 1}. ${row.label}`,
							onclick: (event) => {
								event.preventDefault();
								frappe.set_route("Form", "Camera", row.camera);
							},
						}),
						el("span", { class: "cam-geo-score", text: row.score })
					),
					el("div", {
						class: "small",
						text: `${geo().distance_text(row.distance_m)} · ${__(
							"look from {0} to {1}",
							[time(row.look_from), time(row.look_until)]
						)}`,
					}),
					row.event &&
						el(
							"div",
							{ class: "small" },
							button(`${row.event.name} · ${time(row.event.detected_at)}`, () =>
								frappe.set_route("Form", "Motion Event", row.event.name)
							)
						),
					window.cam_map_tools.reasons_list(row.reasons)
				)
			),
			el("p", {
				class: "text-muted small",
				text: __(
					"This is a suggestion from distance, direction and time. It is no evidence."
				),
			}),
		];
	}

	async function compare_dialog(names) {
		const data = await call("fov.compare_cameras", { cameras: JSON.stringify(names) });
		const labels = Object.fromEntries(
			data.cameras.map((row) => [row.name, row.label || row.name])
		);
		const plain = (value) => {
			// Frappe formats some values as HTML.
			const holder = new DOMParser().parseFromString(String(value ?? ""), "text/html");
			return holder.body.textContent.trim();
		};
		const dialog = new frappe.ui.Dialog({
			title: __("Compare cameras"),
			size: "extra-large",
			fields: [{ fieldname: "body", fieldtype: "HTML" }],
		});
		dialog.fields_dict.body.$wrapper.append(
			el(
				"div",
				{ class: "cam-geo-table" },
				el(
					"table",
					{ class: "table table-sm" },
					el(
						"thead",
						{},
						el(
							"tr",
							{},
							el("th"),
							...data.cameras.map((row) => el("th", { text: row.label || row.name }))
						)
					),
					el(
						"tbody",
						{},
						...data.rows.map((row) => {
							const values = row.values.map(plain);
							return el(
								"tr",
								{ class: new Set(values).size > 1 ? "is-different" : "" },
								el("th", { text: row.label }),
								...values.map((value) => el("td", { text: value || "—" }))
							);
						})
					)
				)
			),
			...data.pairs.map((pair) =>
				el("p", {
					text: __("{0} and {1} see {2} together ({3}% of the first view)", [
						labels[pair.cameras[0]],
						labels[pair.cameras[1]],
						geo().area_text(pair.shared_m2),
						pair.share_of_first_pct,
					]),
				})
			)
		);
		dialog.show();
	}

	// --- notes on a photo ---------------------------------------------------------------------

	// Draws on a copy. The original photo is never changed.
	async function annotate(camera, photo, onsaved) {
		const image = new Image();
		image.src = photo.url;
		try {
			await image.decode();
		} catch (_error) {
			return alert(__("This browser cannot show the photo."), "red");
		}
		const scale = Math.min(1, 2400 / Math.max(image.naturalWidth, image.naturalHeight));
		const canvas = el("canvas", {
			width: Math.round(image.naturalWidth * scale),
			height: Math.round(image.naturalHeight * scale),
			class: "cam-geo-annotate",
		});
		const context = canvas.getContext("2d");
		const unit = Math.max(2, canvas.width / 300);
		const marks = [];
		let tool = "arrow";
		let active = null;
		const draw = () => {
			context.drawImage(image, 0, 0, canvas.width, canvas.height);
			for (const mark of active ? [...marks, active] : marks) {
				context.strokeStyle = context.fillStyle = mark.color;
				context.lineWidth = unit;
				context.lineCap = "round";
				const [[x1, y1]] = mark.points;
				const [x2, y2] = mark.points[mark.points.length - 1];
				if (mark.tool === "text") {
					context.font = `bold ${unit * 9}px sans-serif`;
					context.lineWidth = unit;
					context.strokeStyle = "#fff";
					context.strokeText(mark.text, x1, y1);
					context.fillText(mark.text, x1, y1);
					continue;
				}
				context.beginPath();
				if (mark.tool === "box") context.rect(x1, y1, x2 - x1, y2 - y1);
				else {
					context.moveTo(x1, y1);
					for (const [x, y] of mark.tool === "pen" ? mark.points : [[x2, y2]])
						context.lineTo(x, y);
				}
				if (mark.tool === "arrow") {
					const angle = Math.atan2(y2 - y1, x2 - x1);
					for (const turn of [-0.5, 0.5]) {
						context.moveTo(x2, y2);
						context.lineTo(
							x2 - unit * 7 * Math.cos(angle + turn),
							y2 - unit * 7 * Math.sin(angle + turn)
						);
					}
				}
				context.stroke();
			}
		};
		const place = (event) => {
			const box = canvas.getBoundingClientRect();
			return [
				((event.clientX - box.left) / box.width) * canvas.width,
				((event.clientY - box.top) / box.height) * canvas.height,
			];
		};
		canvas.addEventListener("pointerdown", (event) => {
			const mark = { tool, color: color.value, points: [place(event)] };
			if (tool === "text") {
				if (!words.value.trim()) return alert(__("Type the text first."));
				marks.push({ ...mark, text: words.value.trim() });
				return draw();
			}
			canvas.setPointerCapture(event.pointerId);
			active = mark;
		});
		canvas.addEventListener("pointermove", (event) => {
			if (!active) return;
			if (active.tool === "pen") active.points.push(place(event));
			else active.points[1] = place(event);
			draw();
		});
		canvas.addEventListener("pointerup", () => {
			if (active?.points.length > 1) marks.push(active);
			active = null;
			draw();
		});
		const color = el("input", { type: "color", value: "#e11d48", "aria-label": __("Color") });
		const words = el("input", { class: "form-control input-xs", placeholder: __("Text") });
		const kind = geo().select(
			[
				["arrow", __("Arrow")],
				["box", __("Box")],
				["pen", __("Free line")],
				["text", __("Text")],
			],
			tool,
			(value) => {
				tool = value;
				words.hidden = value !== "text";
			}
		);
		words.hidden = true;
		const dialog = new frappe.ui.Dialog({
			title: __("Notes on the photo"),
			size: "extra-large",
			fields: [{ fieldname: "body", fieldtype: "HTML" }],
			primary_action_label: __("Save as a new photo"),
			async primary_action() {
				if (!marks.length) return alert(__("Draw something first."));
				const blob = await new Promise((resolve) =>
					canvas.toBlob(resolve, "image/jpeg", 0.92)
				);
				const name = `${(photo.caption || "photo").replace(
					/[^\p{L}\p{N}_-]+/gu,
					"-"
				)}-notes.jpg`;
				const stored = await upload(
					new File([blob], name, { type: "image/jpeg" }),
					"Camera",
					camera
				);
				dialog.hide();
				onsaved({
					url: stored.file_url,
					caption: `${photo.caption || ""} (${__("with notes")})`.trim(),
				});
			},
		});
		dialog.fields_dict.body.$wrapper.append(
			el(
				"div",
				{ class: "cam-geo-buttons" },
				kind,
				color,
				words,
				button(__("Undo"), () => {
					marks.pop();
					draw();
				})
			),
			canvas
		);
		draw();
		dialog.show();
	}

	window.cam_camera_wizard = { open, similar, print_card, annotate };
	window.cam_event_tools = {
		csv_import,
		sequence_dialog,
		track_dialog,
		case_dialog,
		compare_dialog,
		suggestions,
	};
})();
