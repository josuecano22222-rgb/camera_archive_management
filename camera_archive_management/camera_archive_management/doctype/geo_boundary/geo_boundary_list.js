frappe.listview_settings["Geo Boundary"] = {
	get_coords_method: "camera_archive_management.api.map.get_custom_map_coords",
	onload() {
		install_geo_boundary_map_override();
	},
	before_render() {
		install_geo_boundary_map_override();
	},
};

if (frappe.router?.on && !frappe.__camGeoBoundaryMapPatchListener) {
	frappe.__camGeoBoundaryMapPatchListener = true;
	frappe.router.on("change", () => {
		install_geo_boundary_map_override();
		window.setTimeout(install_geo_boundary_map_override, 0);
	});
}

function install_geo_boundary_map_override() {
	const prototype = frappe.views?.MapView?.prototype;
	if (!prototype || prototype.__cam_geo_boundary_map_override) return;
	const originalRender = prototype.render;
	if (typeof originalRender !== "function") return;
	const originalSetup = prototype.setup_view;
	if (typeof originalSetup === "function") {
		prototype.setup_view = function () {
			const ready = Promise.resolve(originalSetup.apply(this, arguments));
			this.__camMapReady = ready;
			return ready;
		};
	}
	prototype.render = function () {
		if (this.doctype !== "Geo Boundary") return originalRender.apply(this, arguments);
		return render_custom_geo_boundary_map(this);
	};
	prototype.__cam_geo_boundary_map_override = true;
}

async function render_custom_geo_boundary_map(mapView) {
	const requestId = (mapView.__camGeoBoundaryMapRequestId || 0) + 1;
	mapView.__camGeoBoundaryMapRequestId = requestId;
	const method =
		mapView.settings?.get_coords_method ||
		"camera_archive_management.api.map.get_custom_map_coords";
	const filters =
		typeof mapView.get_filters_for_args === "function" ? mapView.get_filters_for_args() : [];
	await Promise.resolve(mapView.__camMapReady || mapView.load_lib);
	const activeMap = mapView.map;
	if (
		mapView.__camGeoBoundaryMapRequestId !== requestId ||
		mapView.doctype !== "Geo Boundary" ||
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
		mapView.__camGeoBoundaryMapRequestId !== requestId ||
		mapView.doctype !== "Geo Boundary" ||
		mapView.map !== activeMap
	) {
		return;
	}
	const payload = response?.message || { type: "FeatureCollection", features: [] };
	const features = (Array.isArray(payload.features) ? payload.features : []).map((feature) => ({
		...feature,
		properties: {
			...(feature?.properties || {}),
			title: feature?.properties?.title ?? feature?.properties?.name ?? null,
		},
	}));
	mapView.coords = { ...payload, features };
	mapView.render_map_data(features);
	notify_geo_boundary_map_truncation(payload);
	activeMap.invalidateSize?.();
	if (mapView.$paging_area?.find) {
		const left = mapView.$paging_area.find(".level-left");
		if (!left.children().length) left.append("<div></div>");
	}
}

install_geo_boundary_map_override();

function notify_geo_boundary_map_truncation(payload) {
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
