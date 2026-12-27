// Coverage and analysis tools of the Camera Archive Map. The map page calls the functions of
// window.cam_map_tools at fixed points; everything here reads data, and saves only on a button.
(function () {
	const __ = window.cam_translate || globalThis.__ || ((value) => value);
	const geo = () => window.cam_geo;
	const fov = () => window.cam_fov;
	const el = (...args) => geo().el(...args);
	const button = (...args) => geo().button(...args);
	const call = (...args) => geo().call(...args);
	const text = (value) => (value === null || value === undefined ? "" : String(value));
	const PRIORITIES = ["Low", "Medium", "High", "Critical"];
	const CLUSTER_PIXELS = 40;
	const LABEL_LIMIT = 150;
	const OVERLAP_COLORS = [
		[13, 148, 136, 90],
		[234, 179, 8, 130],
		[249, 115, 22, 150],
		[220, 38, 38, 170],
	];
	const FACTORS = () => ({
		distance: __("Distance"),
		off_center: __("Away from the center of the picture"),
		all_around: __("No main direction"),
		status: __("Status"),
		confidence: __("Confidence of the view"),
		verified: __("Verified"),
		direction: __("Direction of travel"),
		facing: __("Camera faces the route"),
		linked: __("Connected camera"),
		time_gap: __("Time since the event"),
	});
	const MISSES = () => ({
		too_far: __("too far away"),
		too_close: __("too close to the camera"),
		other_direction: __("the camera looks in another direction"),
		blind_sector: __("inside a blind sector"),
		outside_drawn_view: __("outside the drawn view"),
	});

	// --- setup --------------------------------------------------------------------------------

	function initialize(page, L) {
		const host = page.main.get(0);
		if (page.cam_tools && host.querySelector(".cam-geo-toolbar")) return;
		const tools = {
			L,
			views: [],
			fov: L.layerGroup().addTo(page.cam_map),
			clusters: L.layerGroup().addTo(page.cam_map),
			result: L.featureGroup().addTo(page.cam_map),
			scenario: [],
			compare: new Set(),
			markers: [],
			settings: { fov: true, overlap: false, labels: false, group: true, opacity: 25 },
		};
		page.cam_tools = tools;
		L.control.scale({ imperial: false }).addTo(page.cam_map);
		build_toolbar(page, host);
		tools.panel = el("section", {
			class: "cam-geo-panel",
			hidden: true,
			"aria-live": "polite",
		});
		host.querySelector(".cam-map-sidebar").prepend(tools.panel);
		let timer;
		page.cam_map.on("moveend zoomend resize", () => {
			window.clearTimeout(timer);
			timer = window.setTimeout(() => {
				group_cameras(page);
				load_views(page);
			}, 200);
		});
		page.cam_map.on("movestart zoomstart", () => tools.canvas && (tools.canvas.hidden = true));
		load_saved_views(page, true);
	}

	function build_toolbar(page, host) {
		const tools = page.cam_tools;
		const { settings } = tools;
		const toggle = (key, label, changed) => {
			const input = el("input", {
				type: "checkbox",
				checked: settings[key],
				"data-cam-setting": key,
				onchange: () => {
					settings[key] = input.checked;
					changed();
				},
			});
			return el("label", {}, input, ` ${label}`);
		};
		const opacity = el("input", {
			type: "range",
			min: "5",
			max: "80",
			value: String(settings.opacity),
			class: "cam-geo-opacity",
			"aria-label": __("Opacity of the views"),
			oninput: () => {
				settings.opacity = Number(opacity.value);
				draw_views(page);
			},
		});
		const reload = () => {
			page.cam_map_user_navigated = true;
			page.cam_reload();
		};
		tools.inputs = {
			camera_type: link_control("Camera Type", __("Camera Type"), reload),
			account: link_control("Camera Account", __("Account"), reload),
			importance: geo().select(
				[["", __("All priorities")], ...PRIORITIES.map((key) => [key, __(key)])],
				"",
				reload
			),
			fov_state: geo().select(
				[
					["", __("All cameras")],
					["has", __("With field of view")],
					["missing", __("Without field of view")],
					["unverified", __("Not verified")],
				],
				"",
				reload
			),
		};
		const search = el("input", {
			type: "search",
			class: "form-control input-xs cam-geo-search",
			placeholder: __("Find a camera or coordinates"),
			"aria-label": __("Find a camera or coordinates"),
			onkeydown: (event) => event.key === "Enter" && find(page, search.value),
		});
		tools.saved = geo().select([["", __("Saved views")]], "", (name) => {
			const view = tools.saved_views?.find((row) => row.name === name);
			if (view) apply_view(page, view.view_state);
		});
		const may = (doctype, action) => frappe.model[`can_${action}`]?.(doctype);
		const exports = geo().select(
			[
				["", __("Export or print")],
				["png", __("Picture (PNG)")],
				["print", __("Print or PDF")],
				...(may("Camera", "export")
					? [
							["csv", __("Cameras as CSV")],
							["json", __("Cameras as JSON")],
							["geojson", __("Cameras as GeoJSON")],
					  ]
					: []),
			],
			"",
			(format) => {
				exports.value = "";
				if (format === "png" || format === "print") export_map(page, format);
				else if (format)
					geo().download("camera_table.export_cameras", {
						file_format: format,
						...camera_args(page),
					});
			}
		);
		const row = (...children) => el("div", { class: "cam-map-toolgroup" }, ...children);
		host.querySelector(".cam-map-toolbox").after(
			el(
				"div",
				{
					class: "cam-map-toolbox cam-geo-toolbar",
					role: "toolbar",
					"aria-label": __("Coverage and analysis"),
				},
				row(
					toggle("fov", __("Fields of view"), () => load_views(page)),
					toggle("overlap", __("Overlap"), () => load_views(page)),
					opacity,
					toggle("labels", __("Camera names"), () => group_cameras(page)),
					toggle("group", __("Group cameras"), () => group_cameras(page))
				),
				row(
					tools.inputs.camera_type.element,
					tools.inputs.account.element,
					tools.inputs.importance,
					tools.inputs.fov_state,
					search
				),
				row(
					button(__("Who sees a point?"), () =>
						wait_for_point(page, __("Click the point on the map."), (latlng) =>
							who_sees(page, latlng)
						)
					),
					button(__("Area coverage"), () => coverage_panel(page)),
					button(__("Plan a camera"), () => plan_camera(page)),
					button(__("Find events"), () => events_panel(page)),
					button(__("Compare"), () => compare_panel(page)),
					may("Camera", "create") &&
						button(
							__("New camera"),
							() => window.cam_camera_wizard.open({ onsaved: () => reload() }),
							{ primary: true }
						),
					tools.saved,
					button(__("Save this view"), () => save_view(page)),
					exports
				),
				connection_badge(),
				el("span", { class: "cam-geo-note text-muted", "aria-live": "polite" })
			)
		);
	}

	// The app needs its own server only, so this says whether that server answers.
	function connection_badge() {
		const badge = el("span", {
			class: "cam-geo-offline",
			role: "status",
			hidden: navigator.onLine,
			text: __("No connection. The map shows what was loaded last."),
		});
		window.addEventListener("online", () => (badge.hidden = true));
		window.addEventListener("offline", () => (badge.hidden = false));
		return badge;
	}

	function link_control(doctype, label, changed) {
		const element = el("div", { class: "cam-geo-link" });
		const control = frappe.ui.form.make_control({
			parent: element,
			df: { fieldtype: "Link", fieldname: "value", options: doctype, placeholder: label },
			only_input: true,
			render_input: true,
		});
		control.$input.attr("aria-label", label);
		control.$input.on("change awesomplete-selectcomplete", () => {
			const value = control.get_value() || "";
			if (value === element.dataset.value) return;
			element.dataset.value = value;
			changed();
		});
		return {
			element,
			get value() {
				return control.get_value() || "";
			},
			set value(value) {
				element.dataset.value = value || "";
				control.set_input(value || "");
			},
		};
	}

	// Filters that the server also knows. The page adds them to its own request.
	function filters(page) {
		const result = {};
		for (const [key, input] of Object.entries(page.cam_tools?.inputs || {}))
			if (input.value) result[key] = input.value;
		return result;
	}

	function camera_args(page) {
		const options = page.cam_map_options || {};
		return {
			camera: options.camera || undefined,
			camera_status: options.camera_status || undefined,
			area: options.area || undefined,
			include_demo: include_demo(page),
			...filters(page),
		};
	}

	function include_demo(page) {
		return page.main.get(0).querySelector(".cam-map-include-demo").checked ? 1 : 0;
	}

	function note(page, message) {
		page.main.get(0).querySelector(".cam-geo-note").textContent = message || "";
	}

	function panel(page, title, ...children) {
		const { panel: host } = page.cam_tools;
		host.hidden = false;
		host.replaceChildren(
			el(
				"header",
				{ class: "cam-geo-panel-head" },
				el("strong", { text: title }),
				button("×", () => close_panel(page), { title: __("Close") })
			),
			...children.filter(Boolean)
		);
		host.scrollIntoView({ block: "nearest" });
		return host;
	}

	function close_panel(page) {
		const tools = page.cam_tools;
		stop_editing(page);
		tools.waiting = null;
		tools.panel.hidden = true;
		tools.panel.replaceChildren();
		tools.result.clearLayers();
	}

	function camera_link(name, label) {
		return el("a", {
			href: `/desk/camera/${encodeURIComponent(name)}`,
			text: label || name,
			onclick: (event) => {
				if (event.ctrlKey || event.metaKey) return;
				event.preventDefault();
				frappe.set_route("Form", "Camera", name);
			},
		});
	}

	function reasons_list(reasons) {
		return el(
			"ul",
			{ class: "cam-geo-reasons" },
			...reasons.map((reason) =>
				el("li", {
					text: `${FACTORS()[reason.factor] || reason.factor}: +${reason.points}${
						reason.value === null || reason.value === undefined
							? ""
							: ` (${reason_value(reason)})`
					}`,
				})
			)
		);
	}

	function reason_value({ factor, value }) {
		if (factor === "distance") return geo().distance_text(Number(value));
		if (["off_center", "direction", "facing"].includes(factor)) return `${value}°`;
		if (factor === "time_gap") return __("{0} minutes", [Math.round(value / 60)]);
		if (factor === "status") return geo().display_value("status", text(value));
		if (factor === "confidence") return geo().display_value("fov_confidence", text(value));
		return text(value);
	}

	// --- clicks -------------------------------------------------------------------------------

	function wait_for_point(page, message, action) {
		stop_editing(page);
		page.cam_tools.waiting = action;
		note(page, message);
	}

	// True when a tool used the click, so that the page does nothing else with it.
	function handle_click(page, latlng) {
		const tools = page.cam_tools;
		if (!tools) return false;
		if (tools.editor) return true;
		if (!tools.waiting) return false;
		const action = tools.waiting;
		tools.waiting = null;
		note(page, "");
		action(latlng);
		return true;
	}

	// --- camera markers: groups and names -----------------------------------------------------

	function on_render(page) {
		const tools = page.cam_tools;
		if (!tools) return;
		tools.markers = page.cam_camera_markers.getLayers();
		group_cameras(page);
		load_views(page);
		focus_area(page);
	}

	// Cameras that would cover each other become one circle with their number.
	function group_cameras(page) {
		const { L, markers, clusters, settings } = page.cam_tools;
		const map = page.cam_map;
		clusters.clearLayers();
		const groups = [];
		const bounds = map.getBounds().pad(0.3);
		for (const marker of markers) {
			const place = marker.getLatLng();
			const near = settings.group && bounds.contains(place);
			const pixel = near && map.project(place, map.getZoom());
			const group =
				near &&
				groups.find((row) => row.pixel && row.pixel.distanceTo(pixel) < CLUSTER_PIXELS);
			if (group) group.markers.push(marker);
			else groups.push({ pixel, markers: [marker] });
		}
		const single = new Set();
		for (const { markers: group } of groups) {
			if (group.length === 1) {
				single.add(group[0]);
				continue;
			}
			const area = L.latLngBounds(group.map((marker) => marker.getLatLng()));
			const circle = L.marker(area.getCenter(), {
				icon: L.divIcon({
					className: "cam-geo-cluster",
					html: `<span>${group.length}</span>`,
					iconSize: [40, 40],
				}),
				title: __("{0} cameras", [group.length]),
			}).addTo(clusters);
			circle.cam_cluster_size = group.length;
			circle.on("click", (event) => {
				L.DomEvent.stop(event);
				if (area.getNorthEast().distanceTo(area.getSouthWest()) > 3 && map.getZoom() < 21)
					map.fitBounds(area.pad(0.3), { maxZoom: 21 });
				else show_group(page, group);
			});
		}
		const names = settings.labels && single.size <= LABEL_LIMIT;
		for (const marker of markers) {
			const shown = single.has(marker);
			if (shown && !page.cam_camera_markers.hasLayer(marker))
				page.cam_camera_markers.addLayer(marker);
			if (!shown && page.cam_camera_markers.hasLayer(marker))
				page.cam_camera_markers.removeLayer(marker);
			marker.unbindTooltip();
			if (names && shown)
				marker.bindTooltip(
					el("span", { text: camera_label(page, marker.cam_record_name) }),
					{
						permanent: true,
						direction: "bottom",
						offset: [0, 6],
						className: "cam-geo-label",
					}
				);
		}
		if (settings.labels && single.size > LABEL_LIMIT)
			note(page, __("Zoom in to see the names of the cameras."));
		const show = page.main.get(0).querySelector(".cam-map-show-cameras").checked;
		if (show !== map.hasLayer(clusters)) show ? clusters.addTo(map) : clusters.remove();
	}

	function camera_row(page, name) {
		return page.cam_current_map_data?.cameras?.find((row) => row.name === name);
	}

	function camera_label(page, name) {
		return camera_row(page, name)?.label || name;
	}

	function show_group(page, group) {
		panel(
			page,
			__("{0} cameras at this place", [group.length]),
			el(
				"div",
				{ class: "cam-geo-list" },
				...group.map((marker) =>
					el("button", {
						type: "button",
						class: "cam-geo-item",
						text: camera_label(page, marker.cam_record_name),
						onclick: () => camera_panel(page, marker.cam_record_name),
					})
				)
			)
		);
	}

	// --- views and overlap --------------------------------------------------------------------

	async function load_views(page) {
		const tools = page.cam_tools;
		const { settings } = tools;
		const request = (tools.request = (tools.request || 0) + 1);
		if (!settings.fov && !settings.overlap) {
			tools.views = [];
			draw_views(page);
			return;
		}
		const bounds = page.cam_map.getBounds();
		try {
			const data = await call("fov.map_views", {
				bbox: [
					bounds.getWest(),
					bounds.getSouth(),
					bounds.getEast(),
					bounds.getNorth(),
				].join(","),
				zoom: page.cam_map.getZoom(),
				...camera_args(page),
			});
			if (request !== tools.request) return;
			tools.views = data.views;
			note(
				page,
				data.truncated
					? __("Only the first {0} fields of view are shown. Zoom in to see the rest.", [
							data.limit,
					  ])
					: data.too_small
					? __("Zoom in to see {0} more fields of view.", [data.too_small])
					: ""
			);
		} catch (_error) {
			// Without the server the last loaded views stay on the map.
			if (request !== tools.request) return;
			note(
				page,
				__("The fields of view could not be updated. Showing the last loaded ones.")
			);
		}
		draw_views(page);
	}

	function draw_views(page) {
		const tools = page.cam_tools;
		const { L, settings } = tools;
		tools.fov.clearLayers();
		if (settings.fov) {
			for (const view of tools.views) {
				const selected = tools.selected === view.name;
				const shape = L.polygon(fov().lat_lngs(view.geometry), {
					color: geo().STATUS_COLOR[view.status] || "#64748b",
					weight: selected ? 4 : 1.5,
					// A dashed line: nobody checked this view lately.
					dashArray: view.verified ? null : "6 5",
					fillOpacity: (settings.opacity / 100) * (selected ? 1.4 : 1),
				}).addTo(tools.fov);
				shape.bindTooltip(
					el("span", {
						text: `${view.label} · ${geo().describe({
							fov_shape: view.shape,
							...view,
						})}${view.verified ? "" : ` · ${__("not verified")}`}`,
					}),
					{ sticky: true }
				);
				shape.on("click", (event) => {
					if (handle_click(page, event.latlng) || page.cam_tool_mode) return;
					L.DomEvent.stop(event);
					camera_panel(page, view.name);
				});
				if (selected) shape.bringToFront();
			}
		}
		draw_overlap(page);
	}

	// Counts the views on each pixel. The red channel of a hidden canvas is the counter.
	function draw_overlap(page) {
		const tools = page.cam_tools;
		const map = page.cam_map;
		if (!tools.settings.overlap) {
			tools.canvas?.remove();
			tools.canvas = null;
			return;
		}
		if (!tools.canvas) {
			const pane = map.getPane("cam-overlap") || map.createPane("cam-overlap");
			pane.style.zIndex = 450;
			pane.style.pointerEvents = "none";
			tools.canvas = el("canvas", { class: "cam-geo-overlap" });
			pane.append(tools.canvas);
		}
		const { canvas, L } = tools;
		const size = map.getSize();
		canvas.width = size.x;
		canvas.height = size.y;
		canvas.hidden = false;
		L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([0, 0]));
		const context = canvas.getContext("2d", { willReadFrequently: true });
		context.globalCompositeOperation = "lighter";
		context.fillStyle = "rgb(16,0,0)";
		for (const view of tools.views) {
			context.beginPath();
			for (const rings of fov().lat_lngs(view.geometry))
				for (const ring of rings) trace(context, map, ring);
			context.fill("evenodd");
		}
		const image = context.getImageData(0, 0, size.x, size.y);
		const { data } = image;
		for (let index = 0; index < data.length; index += 4) {
			const count = Math.round(data[index] / 16);
			if (!count) {
				data[index + 3] = 0;
				continue;
			}
			data.set(OVERLAP_COLORS[Math.min(count, 4) - 1], index);
		}
		context.putImageData(image, 0, 0);
	}

	function trace(context, map, ring) {
		ring.forEach((place, index) => {
			const point = map.latLngToContainerPoint(place);
			if (index) context.lineTo(point.x, point.y);
			else context.moveTo(point.x, point.y);
		});
		context.closePath();
	}

	// --- one camera ---------------------------------------------------------------------------

	function on_select(page, camera) {
		const tools = page.cam_tools;
		if (!tools || tools.editor || !camera) return;
		camera_panel(page, camera.name);
	}

	async function camera_panel(page, name) {
		const tools = page.cam_tools;
		if (tools.editor) return;
		tools.selected = name;
		draw_views(page);
		const view = await call("fov.camera_view", { camera: name });
		if (tools.selected !== name || tools.editor) return;
		const { values } = view;
		const missing = view.missing.map((row) => `${row.label} (${row.weight}%)`).join(", ");
		const fact = (label, value) =>
			value ? el("div", {}, el("dt", { text: label }), el("dd", { text: value })) : null;
		panel(
			page,
			view.label || name,
			el(
				"dl",
				{ class: "cam-geo-dl" },
				fact(
					__("Field of view"),
					values.fov_enabled ? geo().describe(values) : __("Not recorded")
				),
				fact(
					__("Last verified on"),
					view.last_verified_on
						? `${frappe.datetime.str_to_user(view.last_verified_on)} · ${
								view.verified_by
						  }`
						: values.fov_enabled
						? __("Never")
						: ""
				),
				fact(__("Data completeness"), `${view.completeness}%`),
				fact(__("Still missing"), missing)
			),
			el(
				"div",
				{ class: "cam-geo-buttons" },
				view.can_write &&
					button(__("Edit view"), () => edit_view(page, view), { primary: true }),
				button(__("Open camera"), () => frappe.set_route("Form", "Camera", name)),
				frappe.model.can_create("Motion Event") &&
					button(__("Log event"), () =>
						frappe.new_doc("Motion Event", { camera: name })
					),
				frappe.model.can_create("Motion Event") &&
					button(__("Log sequence"), () =>
						window.cam_event_tools.sequence_dialog({ camera: name })
					),
				frappe.model.can_create("Camera") &&
					button(__("Similar camera"), () => window.cam_camera_wizard.similar(name)),
				button(__("Identity card"), () => window.cam_camera_wizard.print_card(name)),
				button(__("Compare"), () => {
					tools.compare.add(name);
					compare_panel(page);
				})
			)
		);
	}

	// --- change a view on the map -------------------------------------------------------------

	function edit_view(page, view) {
		const tools = page.cam_tools;
		stop_editing(page);
		tools.fov.remove();
		const editor = new (geo().ViewEditor)(tools.L, page.cam_map, view.values, {
			onchange: (changes) => {
				tools.changes = { ...tools.changes, ...changes };
				if ("latitude" in changes) tools.changes.location_source = "Manual map";
				save.disabled = false;
			},
		});
		tools.editor = editor;
		tools.changes = {};
		const controls = el("div", { class: "cam-geo-controls" });
		geo().view_controls(editor, controls, { presets: () => view.presets });
		const choice = (field, options) =>
			geo().select(
				[["", "—"], ...options.map((key) => [key, geo().display_value(field, key)])],
				view.values[field],
				(v) => {
					tools.changes[field] = v;
					save.disabled = false;
				}
			);
		const verified = el("input", {
			type: "checkbox",
			onchange: () => {
				save.disabled = false;
			},
		});
		const save = button(
			__("Save"),
			async () => {
				if (editor.polygon.drawing && !editor.polygon.finish()) return;
				save.disabled = true;
				try {
					const saved = await call(
						"fov.save_view",
						{
							camera: view.name,
							values: JSON.stringify({
								...tools.changes,
								...(verified.checked ? { mark_verified: 1 } : {}),
							}),
							modified: view.modified,
						},
						"POST"
					);
					frappe.show_alert({ message: __("View saved."), indicator: "green" });
					stop_editing(page);
					page.cam_reload();
					camera_panel(page, saved.name);
				} catch (_error) {
					// Frappe has shown the reason. The changes stay in the editor.
					save.disabled = false;
				}
			},
			{ primary: true, disabled: true }
		);
		const body = panel(
			page,
			__("Edit view: {0}", [view.label || view.name]),
			el("p", {
				class: "text-muted small",
				text: __("Nothing is stored until you choose Save."),
			}),
			controls,
			geo().labelled(
				__("View Source"),
				choice("fov_source", ["Manual", "Estimated", "Surveyed", "Imported"])
			),
			geo().labelled(
				__("View Confidence"),
				choice("fov_confidence", ["Low", "Medium", "High"])
			),
			el(
				"label",
				{ class: "cam-geo-check" },
				verified,
				el("span", { text: __("I checked this view today") })
			),
			el(
				"div",
				{ class: "cam-geo-buttons" },
				save,
				button(__("Cancel"), () => {
					stop_editing(page);
					camera_panel(page, view.name);
				})
			)
		);
		body.classList.add("is-editing");
		editor.fit();
	}

	function stop_editing(page) {
		const tools = page.cam_tools;
		tools.editor?.destroy();
		tools.editor = null;
		tools.panel.classList.remove("is-editing");
		if (!page.cam_map.hasLayer(tools.fov)) tools.fov.addTo(page.cam_map);
	}

	// --- who sees this point ------------------------------------------------------------------

	async function who_sees(page, latlng) {
		const { L, result } = page.cam_tools;
		const data = await call("fov.cameras_seeing_point", {
			latitude: latlng.lat.toFixed(7),
			longitude: latlng.lng.toFixed(7),
			include_demo: include_demo(page),
		});
		stop_editing(page);
		result.clearLayers();
		L.circleMarker(latlng, { radius: 7, color: "#be123c", fillOpacity: 0.7 }).addTo(result);
		for (const camera of data.cameras)
			L.polyline([[Number(camera.latitude), Number(camera.longitude)], latlng], {
				color: "#be123c",
				weight: 2,
				dashArray: "4 4",
				interactive: false,
			}).addTo(result);
		const place = (row) =>
			`${geo().distance_text(row.distance_m)} · ${geo().display_value(
				"compass",
				row.compass
			)} · ${geo().display_value("status", row.status)}`;
		panel(
			page,
			data.cameras.length
				? __("Cameras that see this point: {0}", [data.cameras.length])
				: __("No camera sees this point"),
			el("p", {
				class: "text-muted small",
				dir: "ltr",
				text: `${latlng.lat.toFixed(6)}, ${latlng.lng.toFixed(6)}`,
			}),
			...data.cameras.map((row, index) =>
				el(
					"details",
					{ class: "cam-geo-result", open: index === 0 },
					el(
						"summary",
						{},
						camera_link(row.name, row.label),
						el("span", { class: "cam-geo-score", text: row.score })
					),
					el("div", { class: "small", text: place(row) }),
					reasons_list(row.reasons)
				)
			),
			data.missing.length ? el("h5", { text: __("Close by, but not in view") }) : null,
			...data.missing.map((row) =>
				el(
					"div",
					{ class: "cam-geo-result small" },
					camera_link(row.name, row.label),
					` — ${MISSES()[row.reason]} · ${place(row)}`
				)
			),
			el("p", {
				class: "text-muted small",
				text: __("Walls, trees and light are not known. Check a view on the spot."),
			}),
			button(__("Plan a camera here"), () => plan_camera(page, latlng))
		);
	}

	// --- areas --------------------------------------------------------------------------------

	async function focus_area(page) {
		const tools = page.cam_tools;
		const area = page.cam_map_options?.area || "";
		if (area === (tools.area || "")) return;
		tools.area = area;
		tools.outline?.remove();
		tools.outline = null;
		if (!area) return;
		const shape = await call("fov.area_shape", { area });
		const keep = tools.keep_position;
		tools.keep_position = false;
		if (tools.area !== area || !shape.outline) return;
		tools.outline = tools.L.geoJSON(shape.outline, {
			style: { color: "#7c3aed", weight: 2, dashArray: "8 5", fill: false },
			interactive: false,
		}).addTo(page.cam_map);
		if (!keep) page.cam_map.fitBounds(tools.outline.getBounds().pad(0.05));
	}

	function coverage_panel(page) {
		const tools = page.cam_tools;
		stop_editing(page);
		const area = link_control("CAM City", __("City"), () => {});
		const boundary = link_control("Admin Boundary", __("Siraj Boundary"), () => {});
		area.value = page.cam_map_options?.area || tools.coverage?.area || "";
		const body = el("div");
		const run = async () => {
			if (!area.value && !boundary.value) {
				frappe.show_alert({
					message: __("Choose a city or a Siraj boundary."),
					indicator: "orange",
				});
				return;
			}
			tools.coverage = area.value ? { area: area.value } : { boundary: boundary.value };
			body.replaceChildren(el("p", { class: "text-muted", text: __("Measuring…") }));
			await measure(page, body);
		};
		panel(
			page,
			__("Area coverage"),
			area.element,
			boundary.element,
			el("div", { class: "cam-geo-buttons" }, button(__("Measure"), run, { primary: true })),
			body
		);
		if (area.value) run();
	}

	async function measure(page, body) {
		const tools = page.cam_tools;
		const { L, result } = tools;
		let data;
		try {
			data = await call(
				"fov.area_coverage",
				{
					...tools.coverage,
					scenario: JSON.stringify(tools.scenario),
					include_demo: include_demo(page),
				},
				"POST"
			);
		} catch (_error) {
			body.replaceChildren(el("p", { text: __("The coverage could not be measured.") }));
			return;
		}
		result.clearLayers();
		const outline = L.geoJSON(data.outline, {
			style: { color: "#7c3aed", weight: 2, fill: false },
			interactive: false,
		}).addTo(result);
		for (const [west, south, east, north] of data.gaps)
			L.rectangle(
				[
					[south, west],
					[north, east],
				],
				{ stroke: false, fillColor: "#dc2626", fillOpacity: 0.35, interactive: false }
			).addTo(result);
		draw_scenario(page);
		for (const target of data.targets) {
			if (target.state === "no_position") continue;
			L.circleMarker([Number(target.latitude), Number(target.longitude)], {
				radius: 7,
				color: target.state === "seen" ? "#15803d" : "#dc2626",
				fillOpacity: 0.8,
			})
				.bindTooltip(
					el("span", {
						text: `${geo().display_value("target_type", target.target_type)} ${
							target.description
						}`.trim(),
					})
				)
				.addTo(result);
		}
		page.cam_map.fitBounds(outline.getBounds().pad(0.1));
		const before = data.without_scenario;
		const line = (label, value) =>
			el("div", {}, el("dt", { text: label }), el("dd", { text: value }));
		const states = {
			seen: __("covered"),
			gap: __("not covered"),
			no_position: __("no position"),
		};
		geo().refill(
			body,
			el("div", { class: "cam-geo-big", text: `${data.covered_pct}%` }),
			before &&
				el("p", {
					class: "text-muted",
					text: __("{0}% without the planned cameras", [before.covered_pct]),
				}),
			el(
				"dl",
				{ class: "cam-geo-dl" },
				line(__("Seen by two or more cameras"), `${data.overlap_pct}%`),
				line(__("Not covered"), geo().area_text(data.uncovered_m2)),
				line(__("Area"), geo().area_text(data.area_m2)),
				line(__("Checked every"), geo().distance_text(data.cell_m))
			),
			data.coarse &&
				el("p", {
					class: "text-warning small",
					text: __(
						"This area is large for the size of the views. Measure a smaller area."
					),
				}),
			data.truncated &&
				el("p", {
					class: "text-warning small",
					text: __("Too many cameras reach this area. Some are left out."),
				}),
			data.targets.length ? el("h5", { text: __("Coverage targets") }) : null,
			...data.targets.map((target) =>
				el("div", {
					class: `cam-geo-result small cam-geo-target-${target.state}`,
					text: `${geo().display_value("target_type", target.target_type)} ${
						target.description
					} — ${states[target.state]}${
						target.seen_by.length ? ` (${target.seen_by.length})` : ""
					}`,
				})
			),
			data.cameras.length ? el("h5", { text: __("Cameras") }) : null,
			...data.cameras
				.slice(0, 30)
				.map((row) =>
					el(
						"div",
						{ class: "cam-geo-result small" },
						row.scenario ? row.label : camera_link(row.name, row.label),
						` — ${row.covered_pct}% · ${__("only this camera: {0}%", [row.only_pct])}`
					)
				),
			el("p", {
				class: "text-muted small",
				text: `${__("Only active cameras count. Red is what no camera sees.")} ${__(
					"Walls, trees and light are not known. Check a view on the spot."
				)}`,
			})
		);
	}

	// --- cameras that do not exist yet --------------------------------------------------------

	function draw_scenario(page) {
		const { L, result, scenario } = page.cam_tools;
		for (const values of scenario) {
			const geometry = fov().from_values(values);
			if (geometry)
				L.polygon(fov().lat_lngs(geometry), {
					color: "#7c3aed",
					dashArray: "3 5",
					fillOpacity: 0.2,
					interactive: false,
				}).addTo(result);
		}
	}

	function plan_camera(page, latlng) {
		const tools = page.cam_tools;
		stop_editing(page);
		tools.result.clearLayers();
		draw_scenario(page);
		const bounds = page.cam_map.getBounds();
		const width = bounds.getSouthWest().distanceTo(bounds.getSouthEast());
		const editor = new (geo().ViewEditor)(
			tools.L,
			page.cam_map,
			{
				latitude: latlng ? latlng.lat.toFixed(7) : "",
				longitude: latlng ? latlng.lng.toFixed(7) : "",
				fov_enabled: 1,
				fov_shape: "Wedge",
				bearing_deg: 0,
				horizontal_fov_deg: 60,
				// Large enough on the screen to take hold of the handles.
				view_range_m: Math.round(Math.max(10, Math.min(200, width / 8))),
				near_range_m: 0,
			},
			{}
		);
		tools.editor = editor;
		const body = el("div", { class: "cam-geo-controls" });
		geo().view_controls(editor, body);
		const values = () => {
			if (!editor.point()) {
				frappe.show_alert({
					message: __("Place the camera on the map first."),
					indicator: "orange",
				});
				return null;
			}
			const { latitude, longitude, fov_shape, fov_geometry } = editor.values;
			const { bearing_deg, horizontal_fov_deg, view_range_m, near_range_m } = editor.values;
			return {
				latitude,
				longitude,
				fov_enabled: 1,
				fov_shape,
				fov_geometry: fov_shape === "Polygon" ? fov_geometry : null,
				bearing_deg,
				horizontal_fov_deg,
				view_range_m,
				near_range_m,
			};
		};
		panel(
			page,
			__("Plan a camera"),
			el("p", {
				class: "text-muted small",
				text: __("This camera is only on your screen. It is not saved."),
			}),
			body,
			el(
				"div",
				{ class: "cam-geo-buttons" },
				button(
					__("Test in an area"),
					() => {
						const planned = values();
						if (!planned) return;
						tools.scenario.push(planned);
						coverage_panel(page);
					},
					{ primary: true }
				),
				frappe.model.can_create("Camera") &&
					button(__("Convert to camera"), () => {
						const planned = values();
						if (!planned) return;
						window.cam_camera_wizard.open({
							defaults: {
								...planned,
								location_source: "Manual map",
								fov_source: "Estimated",
							},
							onsaved: () => {
								stop_editing(page);
								page.cam_reload();
							},
						});
					}),
				tools.scenario.length > 0 &&
					button(__("Forget {0} planned cameras", [tools.scenario.length]), () => {
						tools.scenario = [];
						close_panel(page);
					})
			)
		);
		if (latlng) editor.fit();
	}

	// --- events -------------------------------------------------------------------------------

	function events_panel(page) {
		const tools = page.cam_tools;
		stop_editing(page);
		const host = page.main.get(0);
		const track = el("input", { class: "form-control input-xs", placeholder: __("Track ID") });
		const words = el("input", {
			class: "form-control input-xs",
			placeholder: __("Words in the description or notes"),
		});
		const inside = el("input", { type: "checkbox", checked: true });
		const list = el("div", { class: "cam-geo-list" });
		const chosen = new Set();
		const run = async () => {
			const bounds = page.cam_map.getBounds();
			const time = (selector) =>
				host.querySelector(selector).value.replace("T", " ") || undefined;
			const data = await call("events.search_events", {
				start: time(".cam-map-from"),
				end: time(".cam-map-to"),
				area: page.cam_map_options?.area || undefined,
				camera: page.cam_map_options?.camera || undefined,
				vehicle: page.cam_map_options?.vehicle || undefined,
				track_id: track.value.trim() || undefined,
				text: words.value.trim() || undefined,
				bbox: inside.checked
					? [
							bounds.getWest(),
							bounds.getSouth(),
							bounds.getEast(),
							bounds.getNorth(),
					  ].join(",")
					: undefined,
				include_demo: include_demo(page),
			});
			chosen.clear();
			show_events(page, list, data, chosen);
		};
		const need = (action) => () => {
			if (!chosen.size)
				frappe.show_alert({
					message: __("Choose at least one event."),
					indicator: "orange",
				});
			else action([...chosen]);
		};
		tools.search_events = run;
		panel(
			page,
			__("Find events"),
			el("p", {
				class: "text-muted small",
				text: __("Uses the dates, area, camera and vehicle above the map."),
			}),
			track,
			words,
			el(
				"label",
				{ class: "cam-geo-check" },
				inside,
				el("span", { text: __("Only in this section of the map") })
			),
			el(
				"div",
				{ class: "cam-geo-buttons" },
				button(__("Search"), run, { primary: true }),
				frappe.model.can_write("Motion Event") &&
					button(
						__("Group as one track"),
						need((names) => window.cam_event_tools.track_dialog(names, run))
					),
				frappe.model.can_write("Camera Incident Case") &&
					button(
						__("Add to case"),
						need((names) => window.cam_event_tools.case_dialog({ events: names }))
					)
			),
			list
		);
		run();
	}

	function event_time(event) {
		return frappe.datetime.str_to_user(String(event.detected_at).slice(0, 19));
	}

	function show_events(page, list, data, chosen) {
		const { L, result } = page.cam_tools;
		result.clearLayers();
		const tracks = new Map();
		const rows = data.events.map((event) => {
			const place = [Number(event.latitude_snapshot), Number(event.longitude_snapshot)];
			const known = event.latitude_snapshot && place.every(Number.isFinite);
			if (known) {
				L.circleMarker(place, { radius: 6, color: "#ea580c", fillOpacity: 0.8 })
					.bindTooltip(el("span", { text: `${event_time(event)} · ${event.name}` }))
					.addTo(result);
				if (event.track_id) {
					if (!tracks.has(event.track_id)) tracks.set(event.track_id, []);
					tracks.get(event.track_id).push(place);
				}
			}
			const check = el("input", {
				type: "checkbox",
				"aria-label": __("Choose {0}", [event.name]),
				onchange: () =>
					check.checked ? chosen.add(event.name) : chosen.delete(event.name),
			});
			return el(
				"div",
				{ class: "cam-geo-result small" },
				check,
				el(
					"div",
					{},
					el("a", {
						href: "#",
						text: `${event_time(event)} · ${geo().display_value(
							"motion_type",
							event.motion_type
						)}`,
						onclick: (click) => {
							click.preventDefault();
							frappe.set_route("Form", "Motion Event", event.name);
						},
					}),
					el("div", {
						text: [
							event.camera_name_snapshot || event.camera,
							event.vehicle,
							event.vehicle_color,
							event.subject_description,
							event.track_id,
						]
							.filter(Boolean)
							.join(" · "),
					}),
					known && button(__("Where next?"), () => next_cameras(page, event.name))
				)
			);
		});
		for (const points of tracks.values())
			if (points.length > 1)
				L.polyline(points, { color: "#ea580c", weight: 3, interactive: false }).addTo(
					result
				);
		list.replaceChildren(
			el("p", {
				class: "text-muted small",
				text: data.truncated
					? __("Only the newest {0} events are shown.", [data.limit])
					: __("{0} events", [data.events.length]),
			}),
			...rows
		);
	}

	async function next_cameras(page, event) {
		const { L, result } = page.cam_tools;
		const kind = geo().select(
			[
				["", __("Vehicle or person: from the event")],
				["vehicle", __("Vehicle")],
				["person", __("Person")],
			],
			""
		);
		const body = el("div");
		const run = async () => {
			const data = await call("events.next_cameras", {
				event,
				kind: kind.value || undefined,
			});
			result.clearLayers();
			data.suggestions.forEach((row, index) =>
				L.circleMarker([Number(row.latitude), Number(row.longitude)], {
					radius: Math.max(6, 13 - index),
					color: "#7c3aed",
					fillOpacity: 0.5,
				})
					.bindTooltip(el("span", { text: `${index + 1}. ${row.label}` }))
					.addTo(result)
			);
			if (data.suggestions.length) page.cam_map.fitBounds(result.getBounds().pad(0.2));
			body.replaceChildren(...window.cam_event_tools.suggestions(data));
		};
		kind.addEventListener("change", run);
		panel(page, __("Cameras to check next"), kind, body);
		await run();
	}

	// --- comparison ---------------------------------------------------------------------------

	function compare_panel(page) {
		stop_editing(page);
		const { compare } = page.cam_tools;
		const add = link_control("Camera", __("Add a camera"), () => {
			if (!add.value) return;
			compare.add(add.value);
			compare_panel(page);
		});
		panel(
			page,
			__("Compare cameras"),
			el("p", { class: "text-muted small", text: __("Choose two to four cameras.") }),
			...[...compare].map((name) =>
				el(
					"div",
					{ class: "cam-geo-result small" },
					el("span", { text: camera_label(page, name) }),
					button(
						"×",
						() => {
							compare.delete(name);
							compare_panel(page);
						},
						{ title: __("Remove") }
					)
				)
			),
			compare.size < 4 && add.element,
			button(__("Compare"), () => window.cam_event_tools.compare_dialog([...compare]), {
				primary: true,
				disabled: compare.size < 2,
			})
		);
	}

	// --- search -------------------------------------------------------------------------------

	async function find(page, query) {
		const words = query.trim().toLowerCase();
		if (!words) return;
		const found = (page.cam_current_map_data?.cameras || []).filter((row) =>
			[
				row.name,
				row.label,
				row.serial_number,
				row.registration_code,
				row.camera_number,
			].some((value) => text(value).toLowerCase().includes(words))
		);
		const go = (row) => {
			page.cam_map.setView([Number(row.latitude), Number(row.longitude)], 18);
			camera_panel(page, row.name);
		};
		if (found.length === 1) return go(found[0]);
		if (found.length) {
			panel(
				page,
				__("{0} cameras found", [found.length]),
				el(
					"div",
					{ class: "cam-geo-list" },
					...found.slice(0, 50).map((row) =>
						el("button", {
							type: "button",
							class: "cam-geo-item",
							text: row.label || row.name,
							onclick: () => go(row),
						})
					)
				)
			);
			return;
		}
		if (!/\d/.test(words)) {
			frappe.show_alert({ message: __("No loaded camera matches."), indicator: "orange" });
			return;
		}
		const place = await call("fov.parse_position", { text: query });
		const latlng = page.cam_leaflet.latLng(Number(place.latitude), Number(place.longitude));
		page.cam_map.setView(latlng, 17);
		who_sees(page, latlng);
	}

	// --- saved views --------------------------------------------------------------------------

	async function load_saved_views(page, first = false) {
		const tools = page.cam_tools;
		try {
			tools.saved_views = await call("map_views.list_views");
		} catch (_error) {
			return;
		}
		tools.saved.replaceChildren(
			el("option", { value: "", text: __("Saved views") }),
			...tools.saved_views.map((row) =>
				el("option", {
					value: row.name,
					text: row.is_default ? `★ ${row.view_name}` : row.view_name,
				})
			)
		);
		const preferred = tools.saved_views.find((row) => row.is_default);
		// A link to a certain record or filter wins from the usual view.
		const plain = (frappe.get_route() || []).length < 2 && !page.cam_map_options?.camera;
		if (first && preferred && plain) apply_view(page, preferred.view_state);
	}

	function save_view(page) {
		const tools = page.cam_tools;
		const dialog = new frappe.ui.Dialog({
			title: __("Save this view"),
			fields: [
				{ fieldname: "view_name", fieldtype: "Data", label: __("Name"), reqd: 1 },
				{
					fieldname: "is_default",
					fieldtype: "Check",
					label: __("Open the map with this view"),
				},
				{ fieldname: "saved", fieldtype: "HTML" },
			],
			primary_action_label: __("Save"),
			async primary_action(values) {
				await call(
					"map_views.save_view",
					{ ...values, view_state: JSON.stringify(read_view(page)) },
					"POST"
				);
				dialog.hide();
				load_saved_views(page);
			},
		});
		dialog.show();
		dialog.fields_dict.saved.$wrapper.empty().append(
			...(tools.saved_views || []).map((row) =>
				el(
					"div",
					{ class: "cam-geo-result small" },
					el("span", { text: row.view_name }),
					button(__("Delete"), async () => {
						await call("map_views.delete_view", { name: row.name }, "POST");
						dialog.hide();
						load_saved_views(page);
					})
				)
			)
		);
	}

	function read_view(page) {
		const center = page.cam_map.getCenter();
		return {
			version: 1,
			center: [geo().round(center.lat, 6), geo().round(center.lng, 6)],
			zoom: page.cam_map.getZoom(),
			mode: page.cam_map_mode,
			basemap: page.main.get(0).querySelector(".cam-map-layer").value,
			settings: { ...page.cam_tools.settings },
			filters: {
				...filters(page),
				camera_status: page.cam_map_options?.camera_status || "",
				area: page.cam_map_options?.area || "",
				include_demo: include_demo(page),
			},
		};
	}

	function apply_view(page, state) {
		const tools = page.cam_tools;
		const host = page.main.get(0);
		const saved = state.filters || {};
		Object.assign(tools.settings, state.settings);
		for (const [key, value] of Object.entries(tools.settings)) {
			const input = host.querySelector(`[data-cam-setting="${key}"]`);
			if (input) input.checked = value;
		}
		host.querySelector(".cam-geo-opacity").value = tools.settings.opacity;
		for (const [key, input] of Object.entries(tools.inputs)) input.value = saved[key] || "";
		host.querySelector(".cam-map-status").value = saved.camera_status || "";
		host.querySelector(".cam-map-include-demo").checked = Boolean(saved.include_demo);
		page.cam_set_link("area", saved.area || "");
		tools.area = "";
		tools.keep_position = Boolean(saved.area);
		const basemap = host.querySelector(".cam-map-layer");
		if ([...basemap.options].some((option) => option.value === state.basemap))
			basemap.value = state.basemap;
		if (state.mode) host.querySelector(".cam-map-mode").value = state.mode;
		page.cam_map_user_navigated = true;
		if (Array.isArray(state.center)) page.cam_map.setView(state.center, state.zoom);
		page.cam_reload();
	}

	// --- picture and print --------------------------------------------------------------------

	// Draws what the map shows again on one canvas, with everything that explains the picture.
	async function draw_picture(page) {
		const map = page.cam_map;
		const tools = page.cam_tools;
		const { L } = tools;
		const size = map.getSize();
		const scale = 2;
		const lines = picture_lines(page);
		const head = 34;
		const foot = 22 * lines.length + 14;
		const canvas = el("canvas", {
			width: size.x * scale,
			height: (size.y + head + foot) * scale,
		});
		const context = canvas.getContext("2d");
		context.scale(scale, scale);
		context.fillStyle = "#fff";
		context.fillRect(0, 0, size.x, size.y + head + foot);
		context.fillStyle = "#172033";
		context.font = "bold 17px sans-serif";
		context.fillText(__("Camera Archive Map"), 10, 23);
		context.save();
		context.translate(0, head);
		context.beginPath();
		context.rect(0, 0, size.x, size.y);
		context.clip();
		const frame = map.getContainer().getBoundingClientRect();
		for (const tile of map.getPane("tilePane").querySelectorAll("img, canvas")) {
			const box = tile.getBoundingClientRect();
			if (tile.tagName === "IMG" && (!tile.complete || !tile.naturalWidth)) continue;
			context.drawImage(
				tile,
				box.left - frame.left,
				box.top - frame.top,
				box.width,
				box.height
			);
		}
		if (tools.canvas) context.drawImage(tools.canvas, 0, 0);
		map.eachLayer((layer) => layer instanceof L.Path && draw_path(context, map, L, layer));
		draw_markers(context, page, L);
		draw_north_and_scale(context, map, size);
		context.restore();
		context.fillStyle = "#172033";
		context.font = "13px sans-serif";
		lines.forEach((line, index) => {
			let x = 10;
			const y = head + size.y + 20 + index * 22;
			for (const [color, label] of line) {
				if (color) {
					context.fillStyle = color;
					context.fillRect(x, y - 10, 12, 12);
					x += 17;
				}
				context.fillStyle = "#172033";
				context.fillText(label, x, y, size.x - x);
				x += context.measureText(label).width + 16;
			}
		});
		return canvas;
	}

	function picture_lines(page) {
		const { settings, views } = page.cam_tools;
		const lines = [];
		const status = Object.entries(geo().STATUS_COLOR).map(([key, color]) => [color, __(key)]);
		status.push(["#ea580c", __("Events")]);
		if (settings.fov && views.some((view) => !view.verified))
			status.push([null, __("Dashed line: view not verified")]);
		lines.push(status);
		if (settings.overlap)
			lines.push([
				[null, __("Cameras that see the same place:")],
				...["1", "2", "3", "4+"].map((label, index) => [
					`rgb(${OVERLAP_COLORS[index].slice(0, 3).join(",")})`,
					label,
				]),
			]);
		const active = page.main.get(0).querySelector(".cam-map-filter-note").textContent;
		const extra = Object.entries(filters(page)).map(([key, value]) => {
			if (key === "fov_state")
				return (
					{
						has: __("With field of view"),
						missing: __("Without field of view"),
						unverified: __("Not verified"),
					}[value] || value
				);
			return geo().display_value(key, value);
		});
		lines.push([[null, [active, ...extra].filter(Boolean).join(" · ")]]);
		const attribution = page.cam_map.attributionControl?.getContainer()?.textContent || "";
		lines.push([
			[
				null,
				`${frappe.datetime.now_datetime()} · ${
					frappe.session.user_fullname || ""
				} · WGS 84 · ${attribution}`,
			],
		]);
		return lines;
	}

	function draw_path(context, map, L, layer) {
		const { options } = layer;
		context.beginPath();
		if (layer instanceof L.CircleMarker) {
			const point = map.latLngToContainerPoint(layer.getLatLng());
			context.arc(point.x, point.y, layer.getRadius(), 0, 2 * Math.PI);
		} else if (layer.getLatLngs) {
			const draw = (points) => {
				if (!points.length) return;
				if (Array.isArray(points[0])) points.forEach(draw);
				else
					points.forEach((place, index) => {
						const point = map.latLngToContainerPoint(place);
						if (index) context.lineTo(point.x, point.y);
						else context.moveTo(point.x, point.y);
					});
				if (layer instanceof L.Polygon && !Array.isArray(points[0])) context.closePath();
			};
			draw(layer.getLatLngs());
		} else return;
		if (options.fill) {
			context.globalAlpha = Math.min(1, options.fillOpacity);
			context.fillStyle = options.fillColor || options.color;
			context.fill("evenodd");
		}
		if (options.stroke) {
			context.globalAlpha = options.opacity;
			context.strokeStyle = options.color;
			context.lineWidth = options.weight;
			context.setLineDash(
				(options.dashArray || "").split(/[ ,]+/).map(Number).filter(Boolean)
			);
			context.stroke();
		}
		context.setLineDash([]);
		context.globalAlpha = 1;
	}

	function draw_markers(context, page, L) {
		const map = page.cam_map;
		const { settings } = page.cam_tools;
		const draw = (marker, color, radius, label) => {
			const point = map.latLngToContainerPoint(marker.getLatLng());
			context.beginPath();
			context.arc(point.x, point.y, radius, 0, 2 * Math.PI);
			context.fillStyle = color;
			context.fill();
			context.lineWidth = 2;
			context.strokeStyle = "#fff";
			context.stroke();
			if (!label) return;
			context.font = "bold 12px sans-serif";
			context.lineWidth = 3;
			context.strokeText(label, point.x + radius + 3, point.y + 4);
			context.fillStyle = "#172033";
			context.fillText(label, point.x + radius + 3, point.y + 4);
		};
		map.eachLayer((layer) => {
			if (!(layer instanceof L.Marker)) return;
			if (layer.cam_cluster_size) draw(layer, "#334155", 15, String(layer.cam_cluster_size));
			else if (page.cam_camera_markers.hasLayer(layer)) {
				const camera = camera_row(page, layer.cam_record_name);
				draw(
					layer,
					geo().STATUS_COLOR[camera?.status] || "#64748b",
					8,
					settings.labels && camera?.label
				);
			} else if (page.cam_event_markers.hasLayer(layer)) draw(layer, "#ea580c", 6);
		});
	}

	function draw_north_and_scale(context, map, size) {
		context.fillStyle = "rgba(255,255,255,.85)";
		context.fillRect(size.x - 44, 8, 36, 50);
		context.fillStyle = "#172033";
		context.beginPath();
		context.moveTo(size.x - 26, 13);
		context.lineTo(size.x - 17, 38);
		context.lineTo(size.x - 26, 32);
		context.lineTo(size.x - 35, 38);
		context.fill();
		context.font = "bold 13px sans-serif";
		context.fillText("N", size.x - 31, 53);
		const middle = size.y / 2;
		const meters = map
			.containerPointToLatLng([0, middle])
			.distanceTo(map.containerPointToLatLng([100, middle]));
		const power = 10 ** Math.floor(Math.log10(meters));
		const length =
			[5, 2, 1].map((step) => step * power).find((step) => step <= meters) || power;
		const width = (length / meters) * 100;
		context.fillStyle = "rgba(255,255,255,.85)";
		context.fillRect(8, size.y - 38, width + 14, 30);
		context.fillStyle = "#172033";
		context.fillRect(15, size.y - 16, width, 3);
		context.font = "12px sans-serif";
		context.fillText(geo().distance_text(length), 15, size.y - 22);
	}

	async function export_map(page, format) {
		const canvas = await draw_picture(page);
		const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
		// Only a page over HTTPS or on this computer can calculate a checksum.
		const digest = window.crypto?.subtle
			? [...new Uint8Array(await crypto.subtle.digest("SHA-256", await blob.arrayBuffer()))]
					.map((byte) => byte.toString(16).padStart(2, "0"))
					.join("")
			: "";
		const center = page.cam_map.getCenter();
		// The export is written to the log first, so no picture leaves without a record.
		await call(
			"map_views.log_map_export",
			{
				file_format: format === "png" ? "PNG" : "Print",
				sha256: digest,
				details: JSON.stringify({
					center: [center.lat, center.lng],
					zoom: page.cam_map.getZoom(),
					filters: camera_args(page),
				}),
			},
			"POST"
		);
		const url = URL.createObjectURL(blob);
		if (format === "png") {
			const link = el("a", {
				href: url,
				download: `camera-map-${frappe.datetime
					.now_datetime()
					.replace(/[^\d]+/g, "-")}.png`,
			});
			document.body.append(link);
			link.click();
			link.remove();
			window.setTimeout(() => URL.revokeObjectURL(url), 10000);
			return;
		}
		await geo().print_html(__("Camera Archive Map"), el("img", { src: url }), {
			style: "@page{size:landscape;margin:8mm}body{margin:0}",
		});
		window.setTimeout(() => URL.revokeObjectURL(url), 60000);
	}

	window.cam_map_tools = {
		initialize,
		filters,
		handle_click,
		on_render,
		on_select,
		group_cameras,
		draw_picture,
		apply_view,
		read_view,
		reasons_list,
	};
})();
