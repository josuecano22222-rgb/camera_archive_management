frappe.ui.form.on("Camera Account", {
	refresh(frm) {
		render_camera_account_overview(frm);
	},
});

async function require_account_leaflet() {
	const cssPath = "/assets/camera_archive_management/vendor/leaflet/leaflet.css";
	const css = Array.from(document.querySelectorAll('link[rel="stylesheet"]')).find(
		(link) => new URL(link.href).pathname === cssPath
	);
	if (!css) {
		await new Promise((resolve) => {
			const link = document.createElement("link");
			link.rel = "stylesheet";
			link.href = cssPath;
			link.onload = resolve;
			link.onerror = resolve;
			document.head.append(link);
		});
	}
	if (!window.L?.map)
		await frappe.require("/assets/camera_archive_management/vendor/leaflet/leaflet.js");
	return window.L;
}

function render_camera_account_overview(frm) {
	const wrapper = frm.fields_dict.camera_overview?.$wrapper?.get(0);
	if (!wrapper) return;
	wrapper._camRoot?._camAccountMap?.remove();
	wrapper.replaceChildren();
	if (frm.is_new()) {
		const note = document.createElement("p");
		note.className = "text-muted";
		note.textContent = __("Save the account to add and manage its individual cameras.");
		wrapper.append(note);
		return;
	}

	const root = document.createElement("section");
	root.className = "cam-account-overview";
	root._camFrm = frm;
	wrapper._camRoot = root;
	root.innerHTML = `
		<div class="cam-account-overview-heading">
			<div><h3>${__("Linked Devices / Cameras")}</h3><p class="text-muted">${__(
		"Each camera is an independent record with its own location, images, configuration, and status."
	)}</p></div>
			<div class="cam-account-overview-actions"><button type="button" class="btn btn-default cam-account-refresh">${__(
				"Refresh"
			)}</button><button type="button" class="btn btn-primary cam-account-add">+ ${__(
		"Add New Camera"
	)}</button></div>
		</div>
		<div class="cam-account-filters"></div>
		<div class="cam-account-map" role="region" aria-label="${__("Camera locations map")}"></div>
		<div class="cam-account-results"></div>`;
	wrapper.append(root);
	const addButton = root.querySelector(".cam-account-add");
	if (frappe.perm.has_perm("Camera", 0, "create")) {
		addButton.addEventListener("click", () =>
			frappe.new_doc("Camera", { account: frm.doc.name })
		);
	} else {
		addButton.remove();
	}
	root.querySelector(".cam-account-refresh").addEventListener("click", () =>
		load_account_cameras(frm, root)
	);
	load_account_cameras(frm, root);
}

async function load_account_cameras(frm, root) {
	const results = root.querySelector(".cam-account-results");
	results.textContent = __("Loading cameras…");
	try {
		const response = await frappe.call({
			method: "camera_archive_management.api.accounts.get_account_cameras",
			args: { account: frm.doc.name },
		});
		const cameras = response.message || [];
		root._camCameras = cameras;
		build_camera_filters(root, cameras);
		render_account_cameras(frm, root);
		initialize_account_map(frm, root).catch((error) => {
			root.querySelector(".cam-account-map").textContent = __("Map unavailable: {0}", [
				error.message,
			]);
		});
	} catch (error) {
		results.textContent = error.message || __("Unable to load cameras for this account.");
	}
}

const ACCOUNT_FILTERS = [
	["camera_category", __("Category")],
	["country", __("Country")],
	["province", __("Governorate")],
	["city", __("City")],
	["street", __("Street")],
	["status", __("Status")],
	["importance", __("Priority")],
	["camera_type", __("Type")],
];

function build_camera_filters(root, cameras) {
	const filters = root.querySelector(".cam-account-filters");
	filters.replaceChildren();
	const search = document.createElement("input");
	search.type = "search";
	search.className = "form-control cam-account-search";
	search.placeholder = __("Search camera name, country, Governorate, city, or street");
	filters.append(search);
	ACCOUNT_FILTERS.forEach(([field, label]) => {
		const select = document.createElement("select");
		select.className = "form-control cam-account-filter";
		select.dataset.field = field;
		select.setAttribute("aria-label", label);
		const any = document.createElement("option");
		any.value = "";
		any.textContent = __("All {0}", [label]);
		select.append(any);
		const values = [...new Set(cameras.map((camera) => camera[field]).filter(Boolean))].sort(
			(a, b) => String(a).localeCompare(String(b))
		);
		values.forEach((value) => {
			const option = document.createElement("option");
			option.value = value;
			option.textContent = value;
			select.append(option);
		});
		filters.append(select);
		select.addEventListener("change", () => render_account_cameras_from_root(root));
	});
	search.addEventListener("input", () => render_account_cameras_from_root(root));
}

function filtered_account_cameras(root) {
	const search = (root.querySelector(".cam-account-search")?.value || "").trim().toLowerCase();
	const filters = Object.fromEntries(
		[...root.querySelectorAll(".cam-account-filter")].map((select) => [
			select.dataset.field,
			select.value,
		])
	);
	return (root._camCameras || []).filter((camera) => {
		if (
			Object.entries(filters).some(
				([field, value]) => value && String(camera[field] || "") !== value
			)
		)
			return false;
		if (!search) return true;
		return [
			camera.camera_name,
			camera.country,
			camera.province,
			camera.city,
			camera.street,
			camera.address,
			camera.name,
		].some((value) =>
			String(value || "")
				.toLowerCase()
				.includes(search)
		);
	});
}

function render_account_cameras_from_root(root) {
	const frm = root._camFrm;
	if (!frm || !root.isConnected) return;
	render_account_cameras(frm, root);
}

function render_account_cameras(frm, root) {
	const results = root.querySelector(".cam-account-results");
	const cameras = filtered_account_cameras(root);
	const sort = root._camSort || { field: "camera_name", direction: "asc" };
	cameras.sort(
		(a, b) =>
			String(a[sort.field] || "").localeCompare(String(b[sort.field] || "")) *
			(sort.direction === "asc" ? 1 : -1)
	);
	update_account_map_markers(root, cameras);
	results.replaceChildren();
	const summary = document.createElement("p");
	summary.className = "text-muted cam-account-count";
	summary.textContent = __("{0} cameras", [cameras.length]);
	results.append(summary);
	if (!cameras.length) {
		const empty = document.createElement("p");
		empty.className = "text-muted";
		empty.textContent = __(
			"No cameras match these filters. Add a camera or adjust the filters."
		);
		results.append(empty);
		return;
	}
	const table = document.createElement("table");
	table.className = "table table-bordered cam-account-camera-table";
	const headers = [
		["camera_name", __("Camera Name")],
		["camera_category", __("Category")],
		["camera_type", __("Type")],
		["status", __("Status")],
		["importance", __("Priority")],
		["country", __("Country")],
		["province", __("Governorate")],
		["city", __("City")],
		["street", __("Street")],
		["primary_image", __("Main Image")],
		["actions", __("Actions")],
	];
	const thead = table.createTHead();
	const headerRow = thead.insertRow();
	headers.forEach(([field, label]) => {
		const th = document.createElement("th");
		if (field === "actions" || field === "primary_image") th.textContent = label;
		else {
			const button = document.createElement("button");
			button.type = "button";
			button.className = "btn btn-link btn-xs";
			button.textContent = label;
			button.addEventListener("click", () => {
				root._camSort = {
					field,
					direction:
						root._camSort?.field === field && root._camSort.direction === "asc"
							? "desc"
							: "asc",
				};
				render_account_cameras(frm, root);
			});
			th.append(button);
		}
		headerRow.append(th);
	});
	const tbody = table.createTBody();
	cameras.forEach((camera) => {
		const row = tbody.insertRow();
		const nameCell = row.insertCell();
		const open = document.createElement("button");
		open.type = "button";
		open.className = "btn btn-link cam-account-open-camera";
		open.textContent = camera.camera_name || camera.name;
		open.addEventListener("click", () => frappe.set_route("Form", "Camera", camera.name));
		nameCell.append(open);
		[
			camera.camera_category,
			camera.camera_type,
			camera.status,
			camera.importance,
			camera.country,
			camera.province,
			camera.city,
			camera.street,
		].forEach((value) => {
			row.insertCell().textContent = value || "—";
		});
		const imageCell = row.insertCell();
		if (
			typeof camera.primary_image === "string" &&
			/^\/(?:private\/)?files\//.test(camera.primary_image)
		) {
			const image = document.createElement("img");
			image.src = camera.primary_image;
			image.alt = camera.camera_name || __("Camera main image");
			image.loading = "lazy";
			image.className = "cam-account-camera-thumb";
			imageCell.append(image);
		}
		const actions = row.insertCell();
		if (frappe.perm.has_perm("Camera", 0, "write")) {
			const unlink = document.createElement("button");
			unlink.type = "button";
			unlink.className = "btn btn-xs btn-default";
			unlink.textContent = __("Unlink");
			unlink.addEventListener("click", () =>
				frappe.confirm(
					__(
						"Unlink {0} from this account? The Camera record and its images will be kept.",
						[camera.camera_name || camera.name]
					),
					() =>
						frappe.call({
							method: "frappe.client.set_value",
							args: {
								doctype: "Camera",
								name: camera.name,
								fieldname: "account",
								value: "",
							},
							callback: () => load_account_cameras(frm, root),
						})
				)
			);
			actions.append(unlink);
		}
		if (frappe.perm.has_perm("Camera", 0, "delete")) {
			const remove = document.createElement("button");
			remove.type = "button";
			remove.className = "btn btn-xs btn-danger cam-account-delete-camera";
			remove.textContent = __("Delete");
			remove.addEventListener("click", () =>
				frappe.confirm(
					__(
						"Delete camera {0}? This will not delete the account or any other camera.",
						[camera.camera_name || camera.name]
					),
					() =>
						frappe.call({
							method: "frappe.client.delete",
							args: { doctype: "Camera", name: camera.name },
							callback: () => load_account_cameras(frm, root),
						})
				)
			);
			actions.append(remove);
		}
	});
	results.append(table);
}

async function initialize_account_map(frm, root) {
	const L = await require_account_leaflet();
	const host = root.querySelector(".cam-account-map");
	if (!host?.isConnected) return;
	root._camAccountMap?.remove();
	const map = L.map(host).setView([20, 0], 2);
	root._camAccountMap = map;
	L.tileLayer(
		"/api/method/camera_archive_management.api.tiles.tile?layer=standard&variant=base&z={z}&x={x}&y={y}",
		{ maxZoom: 19 }
	).addTo(map);
	root._camMarkers = [];
	map.invalidateSize();
	const formRoot = frm.wrapper?.get?.(0) || frm.wrapper;
	if (!frm._camAccountMapResizeBound) {
		formRoot?.querySelectorAll?.(".form-tabs .nav-link").forEach((tab) => {
			tab.addEventListener("click", () =>
				window.setTimeout(() => {
					const currentMap =
						frm.fields_dict.camera_overview?.$wrapper?.get(0)?._camRoot
							?._camAccountMap;
					currentMap?.invalidateSize();
				}, 100)
			);
		});
		frm._camAccountMapResizeBound = true;
	}
	window.setTimeout(() => map.invalidateSize(), 150);
	update_account_map_markers(root, filtered_account_cameras(root));
}

function update_account_map_markers(root, cameras) {
	const map = root._camAccountMap;
	const L = window.L;
	if (!map || !L) return;
	(root._camMarkers || []).forEach((marker) => map.removeLayer(marker));
	root._camMarkers = [];
	const bounds = [];
	cameras.forEach((camera) => {
		const latitude = Number.parseFloat(camera.latitude);
		const longitude = Number.parseFloat(camera.longitude);
		if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;
		const marker = L.marker([latitude, longitude]).addTo(map);
		const popup = document.createElement("div");
		popup.className = "cam-account-map-popup";
		const title = document.createElement("strong");
		title.textContent = camera.camera_name || camera.name;
		popup.append(title);
		const details = document.createElement("p");
		details.textContent = [camera.street, camera.city, camera.province, camera.country]
			.filter(Boolean)
			.join(", ");
		popup.append(details);
		const meta = document.createElement("p");
		meta.textContent = [
			camera.camera_category,
			camera.camera_type,
			camera.status,
			camera.importance,
		]
			.filter(Boolean)
			.join(" · ");
		popup.append(meta);
		const button = document.createElement("button");
		button.type = "button";
		button.className = "btn btn-xs btn-primary";
		button.textContent = __("Open camera");
		button.addEventListener("click", () => frappe.set_route("Form", "Camera", camera.name));
		popup.append(button);
		marker.bindPopup(popup);
		root._camMarkers.push(marker);
		bounds.push([latitude, longitude]);
	});
	if (bounds.length) map.fitBounds(bounds, { padding: [24, 24], maxZoom: 13 });
}
