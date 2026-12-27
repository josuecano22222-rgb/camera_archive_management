frappe.listview_settings["Motion Event"] = {
	get_coords_method: "camera_archive_management.api.map.get_custom_map_coords",
	onload(listview) {
		install_motion_event_map_override();
		listview.page.add_inner_button(__("Open vehicle movement map"), () => {
			frappe.route_options = { view: "movement" };
			frappe.set_route("camera-archive-map");
		});
		const tools = window.cam_event_tools;
		if (frappe.model.can_create("Motion Event")) {
			listview.page.add_inner_button(__("Log sequence"), () =>
				tools.sequence_dialog({ onsaved: () => listview.refresh() })
			);
			listview.page.add_menu_item(__("Import events from CSV"), () =>
				tools.csv_import("Motion Event", () => listview.refresh())
			);
		}
		if (frappe.model.can_write("Motion Event"))
			listview.page.add_actions_menu_item(__("Group as one track"), () =>
				tools.track_dialog(listview.get_checked_items(true), () => listview.refresh())
			);
		if (frappe.model.can_write("Camera Incident Case"))
			listview.page.add_actions_menu_item(__("Add to case"), () =>
				tools.case_dialog({ events: listview.get_checked_items(true) })
			);
	},
	before_render() {
		install_motion_event_map_override();
	},
};

if (frappe.router?.on && !frappe.__camMotionMapPatchListener) {
	frappe.__camMotionMapPatchListener = true;
	frappe.router.on("change", () => {
		install_motion_event_map_override();
		window.setTimeout(install_motion_event_map_override, 0);
	});
}

function install_motion_event_map_override() {
	const prototype = frappe.views?.MapView?.prototype;
	if (!prototype || prototype.__cam_motion_cluster_override) return;
	const original = prototype.render_map_data;
	if (typeof original !== "function") return;
	const originalSetup = prototype.setup_view;
	if (typeof originalSetup === "function") {
		prototype.setup_view = function () {
			const ready = Promise.resolve(originalSetup.apply(this, arguments));
			this.__camMapReady = ready;
			return ready;
		};
	}
	const originalRender = prototype.render;
	if (typeof originalRender === "function") {
		prototype.render = function () {
			if (this.doctype !== "Motion Event") return originalRender.apply(this, arguments);
			return render_custom_motion_event_map(this);
		};
	}
	prototype.render_map_data = function (incomingFeatures) {
		if (
			this.doctype !== "Motion Event" ||
			!this.map ||
			!window.L?.marker ||
			!window.L?.divIcon
		) {
			return original.apply(this, arguments);
		}
		const map = this.map;
		const previous = this.__camMotionMapState;
		if (previous) {
			map.off("moveend zoomend", previous.onMapChange);
			if (map.hasLayer(previous.layer)) map.removeLayer(previous.layer);
		}
		if (this.markerLayer && map.hasLayer(this.markerLayer)) map.removeLayer(this.markerLayer);
		const rawFeatures = Array.isArray(incomingFeatures)
			? incomingFeatures
			: this.coords?.features || [];
		const features = rawFeatures.filter((feature) => {
			const coordinates = feature.geometry?.coordinates;
			return (
				feature.geometry?.type === "Point" &&
				Array.isArray(coordinates) &&
				coordinates.length >= 2 &&
				(window.cam_geo?.coordinates
					? Boolean(window.cam_geo.coordinates(coordinates[1], coordinates[0]))
					: (typeof coordinates[0] === "number" || typeof coordinates[0] === "string") &&
					  (typeof coordinates[1] === "number" || typeof coordinates[1] === "string") &&
					  coordinates[0] !== "" &&
					  coordinates[1] !== "" &&
					  Number.isFinite(Number(coordinates[0])) &&
					  Number.isFinite(Number(coordinates[1])) &&
					  Math.abs(Number(coordinates[0])) <= 180 &&
					  Math.abs(Number(coordinates[1])) <= 90)
			);
		});
		const state = {
			map,
			view: this,
			features,
			expanded: new Set(),
			layer: window.L.layerGroup().addTo(map),
		};
		state.render = () => render_motion_event_clusters(state);
		state.onMapChange = () => {
			state.expanded.clear();
			state.render();
		};
		map.on("moveend zoomend", state.onMapChange);
		this.__camMotionMapState = state;
		this.markerLayer = state.layer;
		state.render();
		if (!this.__camMotionHasFit && features.length) {
			const bounds = window.L.latLngBounds(
				features.map((feature) => {
					const [longitude, latitude] = feature.geometry.coordinates;
					return (
						window.cam_geo?.coordinates?.(latitude, longitude) || [
							Number(latitude),
							Number(longitude),
						]
					);
				})
			);
			if (bounds.isValid()) map.fitBounds(bounds.pad(0.12), { maxZoom: 15 });
			this.__camMotionHasFit = true;
		}
	};
	prototype.__cam_motion_cluster_override = true;
}

async function render_custom_motion_event_map(mapView) {
	const requestId = (mapView.__camMotionMapRequestId || 0) + 1;
	mapView.__camMotionMapRequestId = requestId;
	const method =
		mapView.settings?.get_coords_method ||
		"camera_archive_management.api.map.get_custom_map_coords";
	const filters =
		typeof mapView.get_filters_for_args === "function" ? mapView.get_filters_for_args() : [];
	await Promise.resolve(mapView.__camMapReady || mapView.load_lib);
	const activeMap = mapView.map;
	if (
		mapView.__camMotionMapRequestId !== requestId ||
		mapView.doctype !== "Motion Event" ||
		!activeMap
	) {
		return;
	}
	let response;
	try {
		response = await frappe.call({
			method,
			type: "POST",
			args: { doctype: mapView.doctype, filters },
		});
	} catch (_error) {
		// frappe.call surfaces server/permission errors via Desk error handlers.
		return;
	}
	if (
		mapView.__camMotionMapRequestId !== requestId ||
		mapView.doctype !== "Motion Event" ||
		mapView.map !== activeMap
	) {
		return;
	}
	const payload = response?.message || { type: "FeatureCollection", features: [] };
	const features = Array.isArray(payload.features) ? payload.features : [];
	mapView.coords = payload;
	mapView.render_map_data(features);
	notify_motion_event_map_truncation(payload);
	activeMap.invalidateSize?.();
	if (mapView.$paging_area?.find) {
		const left = mapView.$paging_area.find(".level-left");
		if (!left.children().length) left.append("<div></div>");
	}
}

install_motion_event_map_override();

function render_motion_event_clusters(state) {
	const { map, features, expanded, layer } = state;
	layer.clearLayers();
	if (!features.length) return;
	const vehicleTotals = count_motion_events_by_vehicle(features);
	const clusters = cluster_motion_event_features(features, map, 58);
	for (const cluster of clusters) {
		const rows = cluster.rows;
		if (rows.length === 1) {
			layer.addLayer(
				motion_map_record(
					make_motion_vehicle_marker(rows, cluster.center, vehicleTotals, state)
				)
			);
			continue;
		}
		const clusterKey = rows
			.map((feature) => feature.properties?.name || "")
			.sort()
			.join("|");
		if (expanded.has(clusterKey)) {
			const vehicleGroups = group_motion_events_by_vehicle_and_camera(rows);
			const originPoint = map.project(cluster.center, map.getZoom());
			vehicleGroups.forEach((group, index) => {
				const angle = (Math.PI * 2 * index) / vehicleGroups.length - Math.PI / 2;
				const radius = 50 + Math.floor(index / 10) * 16;
				const position = map.unproject(
					window.L.point(
						originPoint.x + Math.cos(angle) * radius,
						originPoint.y + Math.sin(angle) * radius
					),
					map.getZoom()
				);
				const leg = window.L.polyline([cluster.center, position], {
					className: "cam-motion-spider-leg",
					color: "#64748b",
					weight: 1.5,
					opacity: 0.7,
					interactive: false,
				});
				layer.addLayer(motion_map_record(leg));
				layer.addLayer(
					motion_map_record(
						make_motion_vehicle_marker(group.rows, position, vehicleTotals, state)
					)
				);
			});
			continue;
		}
		const vehicleGroups = group_motion_events_by_vehicle_and_camera(rows);
		const marker = window.L.marker(cluster.center, {
			icon: motion_cluster_icon(rows),
			title: __("{0} vehicle groups · {1} movements. Click to expand.", [
				vehicleGroups.length,
				rows.length,
			]),
			keyboard: true,
			camMotionClusterKey: clusterKey,
		});
		marker.options.camMotionClusterKey = clusterKey;
		marker.on("click", () => {
			expanded.add(clusterKey);
			state.render();
		});
		layer.addLayer(motion_map_record(marker));
	}
}

function motion_map_record(layer) {
	// Siraj 2.14 iterates each GeoJSON record and then its markers; Motion's cluster and spider
	// lines are direct Leaflet layers unless wrapped. Keep the custom vehicle/cluster icons.
	const record = window.L.featureGroup();
	record.addLayer(layer);
	const setIcon = layer.setIcon;
	if (typeof setIcon === "function") {
		layer.setIcon = function (icon) {
			if ((icon?.options?.className || icon?.className) === "sx-pin-wrapper") return this;
			return setIcon.call(this, icon);
		};
	}
	return record;
}

function cluster_motion_event_features(features, map, radius) {
	const zoom = map.getZoom();
	const points = features.map((feature, index) => {
		const [longitude, latitude] = feature.geometry.coordinates;
		const point = window.cam_geo?.coordinates?.(latitude, longitude) || [
			Number(latitude),
			Number(longitude),
		];
		return {
			feature,
			index,
			point: map.project(window.L.latLng(point[0], point[1]), zoom),
		};
	});
	const parents = points.map((point) => point.index);
	const root = (index) => {
		while (parents[index] !== index) {
			parents[index] = parents[parents[index]];
			index = parents[index];
		}
		return index;
	};
	const buckets = new Map();
	for (const item of points) {
		const cellX = Math.floor(item.point.x / radius);
		const cellY = Math.floor(item.point.y / radius);
		for (let dx = -1; dx <= 1; dx += 1) {
			for (let dy = -1; dy <= 1; dy += 1) {
				for (const other of buckets.get(`${cellX + dx}:${cellY + dy}`) || []) {
					const deltaX = item.point.x - other.point.x;
					const deltaY = item.point.y - other.point.y;
					if (deltaX * deltaX + deltaY * deltaY <= radius * radius) {
						const left = root(item.index);
						const right = root(other.index);
						if (left !== right) parents[right] = left;
					}
				}
			}
		}
		const key = `${cellX}:${cellY}`;
		if (!buckets.has(key)) buckets.set(key, []);
		buckets.get(key).push(item);
	}
	const groups = new Map();
	for (const item of points) {
		const key = root(item.index);
		if (!groups.has(key)) groups.set(key, []);
		groups.get(key).push(item);
	}
	return Array.from(groups.values(), (items) => {
		const centerPoint = items.reduce(
			(sum, item) => ({ x: sum.x + item.point.x, y: sum.y + item.point.y }),
			{ x: 0, y: 0 }
		);
		centerPoint.x /= items.length;
		centerPoint.y /= items.length;
		return {
			rows: items.map((item) => item.feature),
			center: map.unproject(window.L.point(centerPoint.x, centerPoint.y), zoom),
		};
	});
}

function count_motion_events_by_vehicle(features) {
	const totals = new Map();
	for (const feature of features) {
		const props = feature.properties || {};
		const vehicle = safe_motion_text(props.vehicle);
		if (!vehicle) continue;
		const reportedTotal = Number(props.vehicle_movement_count);
		if (Number.isSafeInteger(reportedTotal) && reportedTotal >= 0) {
			totals.set(vehicle, Math.max(totals.get(vehicle) || 0, reportedTotal));
		} else {
			totals.set(vehicle, (totals.get(vehicle) || 0) + 1);
		}
	}
	return totals;
}

function group_motion_events_by_vehicle_and_camera(features) {
	const groups = new Map();
	for (const feature of features) {
		const props = feature.properties || {};
		const vehicle = safe_motion_text(props.vehicle);
		const camera = safe_motion_text(props.camera || props.camera_name) || __("Unknown camera");
		const key = `${camera}\u001f${vehicle || `event:${safe_motion_text(props.name)}`}`;
		if (!groups.has(key)) groups.set(key, { rows: [], camera, vehicle });
		groups.get(key).rows.push(feature);
	}
	return Array.from(groups.values());
}

function make_motion_vehicle_marker(features, position, totals, state) {
	const props = features[0]?.properties || {};
	const vehicleId = safe_motion_text(props.vehicle);
	const group = {
		rows: features,
		camera: safe_motion_text(props.camera_name || props.camera) || __("Unknown camera"),
		vehicle: vehicleId,
	};
	const marker = window.L.marker(position, {
		icon: motion_vehicle_icon(props, features.length),
		title: `${safe_motion_text(props.vehicle_name) || __("Unidentified vehicle")} · ${
			features.length
		} ${__("at this camera")}`,
		keyboard: true,
	});
	marker.bindPopup(motion_vehicle_popup(group, totals.get(vehicleId) || features.length), {
		maxWidth: 320,
		minWidth: 240,
	});
	marker.on("click", (event) => event.originalEvent?.stopPropagation());
	return marker;
}

function motion_cluster_icon(features) {
	const props = { vehicle_name: __("Vehicle movements"), vehicle_image: "" };
	return (
		motion_siraj_vehicle_icon(props, features.length) ||
		motion_unconfigured_location_icon(__("{0} movements", [features.length]))
	);
}

function motion_vehicle_icon(props, countAtCamera) {
	return (
		motion_siraj_vehicle_icon(props, countAtCamera > 1 ? countAtCamera : null) ||
		motion_unconfigured_location_icon(__("Saved movement point"))
	);
}

function motion_siraj_vehicle_icon(props, count) {
	if (!window.sirajIcons?.pin || !window.L?.divIcon) return null;
	const size = 32;
	const color =
		window.sirajColours?.["CAM Vehicle"] ||
		window.sirajColours?.Vehicle ||
		window.sirajColours?.Camera ||
		"#3577c0";
	let markup;
	try {
		markup = window.sirajIcons.pin("CAM Vehicle", color, size, { dot: false });
	} catch (_error) {
		return null;
	}
	const host = document.createElement("div");
	if (!motion_mount_siraj_pin(host, markup)) return null;
	const pin = host.querySelector(".siraj-pin");
	const body = pin?.querySelector(".siraj-pin-body");
	if (!pin || !body) return null;
	const label = safe_motion_text(props.vehicle_name) || __("Vehicle movement");
	pin.setAttribute("aria-label", label);
	const image = safe_motion_image_url(props.vehicle_image);
	if (image) {
		const photo = document.createElement("img");
		photo.src = image;
		photo.alt = label;
		photo.loading = "lazy";
		photo.referrerPolicy = "same-origin";
		body.replaceChildren(photo);
	} else {
		const point = document.createElement("span");
		point.className = "cam-map-user-location-point";
		point.setAttribute(
			"aria-label",
			__("No user-configured vehicle image; showing the saved movement point")
		);
		body.replaceChildren(point);
	}
	if (count) {
		const badge = document.createElement("span");
		badge.className = "cam-pin-count";
		badge.textContent = String(count);
		badge.setAttribute("aria-label", __("{0} movements", [count]));
		pin.append(badge);
	}
	return window.L.divIcon({
		className: "sx-pin-wrapper cam-leaflet-icon",
		html: host.innerHTML,
		iconSize: [size, Math.round(size * 1.15)],
		iconAnchor: [size / 2, Math.round(size * 1.15)],
		popupAnchor: [0, -Math.round(size * 0.8)],
		tooltipAnchor: [0, -Math.round(size * 0.5)],
	});
}

function motion_mount_siraj_pin(host, content) {
	if (typeof content === "string") {
		if (!content.trim() || /\[object (?:Object|[A-Za-z0-9_]*Element)\]/i.test(content))
			return false;
		host.innerHTML = content;
		return true;
	}
	const candidate =
		content?.jquery || typeof content?.length === "number" ? content[0] : content;
	if (!candidate || ![1, 3, 11].includes(candidate.nodeType)) return false;
	if (/\[object (?:Object|[A-Za-z0-9_]*Element)\]/i.test(candidate.textContent || ""))
		return false;
	host.append(candidate.cloneNode(true));
	return true;
}

function motion_unconfigured_location_icon(label) {
	return window.L.divIcon({
		className: "cam-motion-user-location-leaflet",
		html: '<span class="cam-map-user-location-point" aria-hidden="true"></span>',
		iconSize: [32, 37],
		iconAnchor: [16, 37],
		popupAnchor: [0, -28],
		title: label,
	});
}

function motion_vehicle_popup(group, totalMoves) {
	const props = group.rows[0]?.properties || {};
	const root = document.createElement("section");
	root.className = "cam-motion-vehicle-popup";
	const title = document.createElement("h4");
	title.textContent = safe_motion_text(props.vehicle_name) || __("Unidentified vehicle");
	const camera = document.createElement("p");
	camera.textContent = group.camera;
	const total = document.createElement("strong");
	total.className = "cam-motion-total-count";
	total.textContent = __("{0} total movements", [totalMoves]);
	const local = document.createElement("span");
	local.className = "cam-motion-camera-count";
	local.textContent = __("{0} movements at this camera", [group.rows.length]);
	root.append(title, camera, total, local);
	const actions = document.createElement("div");
	actions.className = "cam-motion-popup-actions";
	if (group.vehicle) {
		const open = document.createElement("button");
		open.type = "button";
		open.className = "btn btn-xs btn-primary";
		open.textContent = __("Open vehicle");
		open.addEventListener("click", () =>
			frappe.set_route("Form", "CAM Vehicle", group.vehicle)
		);
		actions.append(open);
		const events = document.createElement("button");
		events.type = "button";
		events.className = "btn btn-xs btn-default";
		events.textContent = __("All vehicle movements");
		events.addEventListener("click", () => {
			frappe.route_options = { vehicle: group.vehicle };
			frappe.set_route("List", "Motion Event");
		});
		actions.append(events);
	}
	root.append(actions);
	window.L.DomEvent?.disableClickPropagation?.(root);
	return root;
}

function safe_motion_image_url(value) {
	return typeof value === "string" && /^\/(?:private\/)?files\/[A-Za-z0-9_./% -]+$/.test(value)
		? value
		: "";
}

function safe_motion_text(value) {
	if (typeof value !== "string") return "";
	return /\[object (?:Object|[A-Za-z0-9_]*Element)\]/i.test(value) ? "" : value;
}

function notify_motion_event_map_truncation(payload) {
	// The server caps one map request (see api/map.py MAX_MAP_FEATURES) and says so.
	if (!payload?.truncated) return;
	frappe.show_alert(
		{
			message: __(
				"The map shows the first {0} records. Narrow the filters to see the rest.",
				[payload.limit]
			),
			indicator: "orange",
		},
		8
	);
}
