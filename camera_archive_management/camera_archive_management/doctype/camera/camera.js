frappe.ui.form.on("Camera", {
	setup(frm) {
		frm.set_query("province", () => {
			const filters = { is_active: 1 };
			if (frm.doc.country) filters.country = frm.doc.country;
			return { filters };
		});
		frm.set_query("city", () => {
			const filters = { is_active: 1 };
			if (frm.doc.province) filters.governorate = frm.doc.province;
			return { filters };
		});
		frm.set_query("street", () => {
			const filters = { is_active: 1 };
			if (frm.doc.city) filters.city = frm.doc.city;
			return { filters };
		});
	},
	refresh(frm) {
		render_camera_gallery(frm);
		render_camera_location_picker(frm);
		render_credential_notice(frm);
		render_view_editor(frm);
		if (frm.is_new()) return;
		add_camera_actions(frm);
		frm.add_custom_button(
			__("Open map"),
			() => {
				frappe.route_options = { camera: frm.doc.name, view: "camera" };
				frappe.set_route("camera-archive-map");
			},
			__("Camera Archive")
		);
		if (can_manage_credentials(frm) && has_credential_values(frm)) {
			frm.add_custom_button(
				__("Record rotation"),
				() => {
					frm.set_value("last_rotated_at", frappe.datetime.now_datetime());
					frappe.show_alert({
						message: __("Rotation timestamp updated. Save the Camera to keep it."),
						indicator: "green",
					});
				},
				__("Access Credentials")
			);
		}
	},
	async country(frm) {
		if (frm._camLocationSyncing) return;
		await set_camera_location_chain(frm, { province: "", city: "", street: "" });
	},
	async province(frm) {
		if (frm._camLocationSyncing) return;
		if (!frm.doc.province) {
			await set_camera_location_chain(frm, { city: "", street: "" });
			return;
		}
		const result = await frappe.db.get_value("CAM Governorate", frm.doc.province, "country");
		if (!result?.message?.country) return;
		await set_camera_location_chain(frm, {
			country: result.message.country,
			city: "",
			street: "",
		});
	},
	async city(frm) {
		if (frm._camLocationSyncing) return;
		if (!frm.doc.city) {
			await set_camera_location_chain(frm, { street: "" });
			return;
		}
		const result = await frappe.db.get_value("CAM City", frm.doc.city, [
			"country",
			"governorate",
		]);
		if (!result?.message) return;
		await set_camera_location_chain(frm, {
			country: result.message.country,
			province: result.message.governorate,
			street: "",
		});
	},
	async street(frm) {
		if (frm._camLocationSyncing || !frm.doc.street) return;
		const result = await frappe.db.get_value("CAM Street", frm.doc.street, [
			"country",
			"governorate",
			"city",
		]);
		if (!result?.message) return;
		await set_camera_location_chain(frm, {
			country: result.message.country,
			province: result.message.governorate,
			city: result.message.city,
		});
	},
	latitude(frm) {
		if (frm.doc.location) frm.set_value("location", "");
		update_camera_picker_marker(frm);
		sync_view_editor(frm);
	},
	longitude(frm) {
		if (frm.doc.location) frm.set_value("location", "");
		update_camera_picker_marker(frm);
		sync_view_editor(frm);
	},
	fov_enabled: sync_view_editor,
	fov_shape: sync_view_editor,
	bearing_deg: sync_view_editor,
	horizontal_fov_deg: sync_view_editor,
	view_range_m: sync_view_editor,
	near_range_m: sync_view_editor,
});

const CAMERA_VIEW_FIELDS = [
	"latitude",
	"longitude",
	"fov_enabled",
	"fov_shape",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"near_range_m",
	"fov_geometry",
	"fov_source",
	"sensor_size",
	"focal_length_mm",
	"resolution_px",
	"mount_height_m",
	"tilt_deg",
	"blind_sectors",
];

for (const event of ["start_bearing", "end_bearing", "blind_sectors_remove"])
	frappe.ui.form.on("Camera Blind Sector", event, sync_view_editor);

function camera_view_values(frm) {
	return Object.fromEntries(CAMERA_VIEW_FIELDS.map((field) => [field, frm.doc[field]]));
}

// The editor and the fields show the same values. Only the Save button of the form stores them.
function sync_view_editor(frm) {
	const editor = frm._cam_view_editor;
	if (!editor || frm._cam_view_syncing) return;
	editor.set(camera_view_values(frm));
	frm._cam_view_controls?.refresh();
}

function render_view_editor(frm) {
	const wrapper = frm.fields_dict.fov_editor?.$wrapper?.get(0);
	if (!wrapper || wrapper.querySelector(".cam-open-shared-map")) return;
	const button = document.createElement("button");
	button.type = "button";
	button.className = "btn btn-default cam-open-shared-map";
	button.textContent = __("Open location and coverage map");
	button.addEventListener("click", () => {
		const root = frm.wrapper?.get?.(0) || frm.wrapper;
		const tab =
			root?.querySelector?.(
				'.form-tabs .nav-link[data-fieldname="layout_tab_3"], .form-tabs .nav-link[href="#layout_tab_3"], .form-tabs .nav-link[data-tab="layout_tab_3"]'
			) ||
			Array.from(root?.querySelectorAll?.(".form-tabs .nav-link") || []).find(
				(item) => item.textContent.trim() === __("Location & Mapping")
			);
		if (tab) tab.click();
		else if (frm.layout?.show_tab) frm.layout.show_tab("layout_tab_3");
		window.setTimeout(() => {
			frm.scroll_to_field?.("location_map_picker");
			const host = frm.fields_dict.location_map_picker?.$wrapper?.get(0);
			host?.scrollIntoView?.({ block: "center", behavior: "smooth" });
			frm._cam_view_map?.invalidateSize();
			frm._cam_view_editor?.fit();
		}, 100);
	});
	wrapper.replaceChildren(button);
}

function add_camera_actions(frm) {
	const group = __("Camera Archive");
	frm.add_custom_button(
		__("Identity card"),
		() => window.cam_camera_wizard.print_card(frm.doc.name),
		group
	);
	if (frappe.model.can_create("Camera"))
		frm.add_custom_button(
			__("Similar camera"),
			() => window.cam_camera_wizard.similar(frm.doc.name),
			group
		);
	if (frappe.model.can_create("Motion Event"))
		frm.add_custom_button(
			__("Log event"),
			() => frappe.new_doc("Motion Event", { camera: frm.doc.name }),
			group
		);
	if (frappe.model.can_write("Camera Incident Case"))
		frm.add_custom_button(
			__("Add to case"),
			() => window.cam_event_tools.case_dialog({ cameras: [frm.doc.name] }),
			group
		);
}

async function set_camera_location_chain(frm, values) {
	frm._camLocationSyncing = true;
	try {
		await frm.set_value(values);
	} finally {
		frm._camLocationSyncing = false;
	}
}

function update_camera_picker_marker(frm) {
	const host = frm.fields_dict.location_map_picker?.$wrapper
		?.get(0)
		?.querySelector(".cam-camera-location-map");
	if (!host?._camMap) return;
	const latitude = Number.parseFloat(frm.doc.latitude);
	const longitude = Number.parseFloat(frm.doc.longitude);
	if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;
	if (frm._cam_view_editor) {
		frm._cam_view_editor.set(camera_view_values(frm));
		frm._cam_view_controls?.refresh();
	} else host._camMapMarker?.setLatLng([latitude, longitude]);
}

function can_manage_credentials(frm) {
	return frappe.perm.has_perm(frm.doctype, 1, "write", frm.doc);
}

function has_credential_values(frm) {
	return Boolean(frm.doc.username || frm.doc.password || frm.doc.secondary_secret);
}

function render_credential_notice(frm) {
	const wrapper = frm.fields_dict.layout_section_6_1?.$wrapper?.get(0);
	if (!wrapper || wrapper.querySelector(".cam-credential-warning")) return;
	const note = document.createElement("p");
	note.className = "text-muted cam-credential-warning";
	note.textContent = __(
		"Credential fields are plain text in the database and restricted to System Managers through normal app access and export permissions."
	);
	wrapper.prepend(note);
}

const CAMERA_IMAGE_EXTENSIONS = new Set([
	"avif",
	"bmp",
	"gif",
	"jpeg",
	"jpg",
	"png",
	"tif",
	"tiff",
	"webp",
]);

function read_camera_gallery(frm) {
	try {
		const gallery = JSON.parse(frm.doc.camera_photos_json || "[]");
		return Array.isArray(gallery) ? gallery : [];
	} catch (_error) {
		return [];
	}
}

function set_camera_gallery(frm, gallery) {
	gallery = gallery.map((photo, index) => ({ ...photo, sort_order: index }));
	if (gallery.length && !gallery.some((photo) => photo.is_primary)) {
		gallery[0].is_primary = true;
	}
	return frm
		.set_value("camera_photos_json", JSON.stringify(gallery))
		.then(() =>
			frm.set_value("primary_image", gallery.find((photo) => photo.is_primary)?.url || "")
		)
		.then(() => render_camera_gallery(frm));
}

function make_gallery_button(label, class_name, handler, disabled = false) {
	const button = document.createElement("button");
	button.type = "button";
	button.className = `btn btn-xs ${class_name}`;
	button.textContent = label;
	button.disabled = disabled;
	button.addEventListener("click", handler);
	return button;
}

function render_camera_gallery(frm) {
	const wrapper = frm.fields_dict.camera_photo_gallery?.$wrapper?.get(0);
	if (!wrapper) return;
	wrapper.replaceChildren();

	const gallery = read_camera_gallery(frm)
		.filter(
			(photo) =>
				photo &&
				typeof photo.url === "string" &&
				/^\/(?:private\/)?files\//.test(photo.url)
		)
		.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0));
	const can_write = Boolean(frm.perm?.[0]?.write);
	const panel = document.createElement("div");
	panel.className = "cam-photo-gallery-editor";

	const toolbar = document.createElement("div");
	toolbar.className = "cam-photo-gallery-toolbar";
	const summary = document.createElement("span");
	summary.className = "text-muted";
	summary.textContent = gallery.length
		? __("{0} images · choose one main image", [gallery.length])
		: __("No camera images yet. Add a photo to create the map pin portrait.");
	toolbar.append(summary);

	if (can_write) {
		const add = make_gallery_button(
			__("Add image"),
			"btn-primary",
			() => {
				if (frm.is_new()) {
					frappe.show_alert({
						message: __("Save the Camera before uploading images."),
						indicator: "orange",
					});
					return;
				}
				new frappe.ui.FileUploader({
					doctype: "Camera",
					docname: frm.docname,
					allow_multiple: false,
					is_private: 1,
					restrictions: { allowed_file_types: ["image/*"] },
					on_success(file_doc) {
						const file = file_doc?.message || file_doc;
						const url = file?.file_url;
						const extension = (file?.file_name || "").split(".").pop().toLowerCase();
						if (
							!url ||
							!/^\/(?:private\/)?files\//.test(url) ||
							!CAMERA_IMAGE_EXTENSIONS.has(extension)
						) {
							frappe.msgprint(
								__(
									"Choose a supported image file (JPEG, PNG, WebP, GIF, TIFF, BMP, or AVIF)."
								)
							);
							return;
						}
						if (read_camera_gallery(frm).some((photo) => photo.url === url)) return;
						const updated = read_camera_gallery(frm);
						updated.push({
							url,
							caption: (file.file_name || "").replace(/\.[^.]+$/, ""),
							description: "",
							is_primary: updated.length === 0,
							sort_order: updated.length,
						});
						set_camera_gallery(frm, updated);
					},
				});
			},
			frm.is_new()
		);
		toolbar.append(add);
	}
	panel.append(toolbar);

	const note = document.createElement("p");
	note.className = "text-muted cam-photo-gallery-note";
	note.textContent = frm.is_new()
		? __("Save the Camera before uploading images.")
		: __(
				"Gallery changes save with the Camera record. Removing an image here does not delete its Frappe File."
		  );
	panel.append(note);

	const cards = document.createElement("div");
	cards.className = "cam-photo-gallery-grid";
	gallery.forEach((photo, index) => {
		const card = document.createElement("article");
		card.className = `cam-photo-card${photo.is_primary ? " is-main" : ""}`;
		const image = document.createElement("img");
		image.src = photo.url;
		image.alt = photo.caption || frm.doc.camera_name || __("Camera image");
		image.loading = "lazy";
		image.referrerPolicy = "same-origin";
		card.append(image);

		const badge = document.createElement("span");
		badge.className = "cam-photo-main-badge";
		badge.textContent = photo.is_primary ? __("MAIN IMAGE") : `${index + 1}`;
		card.append(badge);

		if (can_write) {
			const caption = document.createElement("input");
			caption.type = "text";
			caption.maxLength = 240;
			caption.className = "form-control input-xs cam-photo-caption";
			caption.placeholder = __("Caption");
			caption.value = photo.caption || "";
			caption.addEventListener("change", () => {
				const updated = read_camera_gallery(frm);
				updated[index].caption = caption.value;
				set_camera_gallery(frm, updated);
			});
			card.append(caption);

			const actions = document.createElement("div");
			actions.className = "cam-photo-actions";
			if (!photo.is_primary) {
				actions.append(
					make_gallery_button(__("Make main"), "btn-default", () => {
						const updated = read_camera_gallery(frm);
						updated.forEach((item, item_index) => {
							item.is_primary = item_index === index;
						});
						set_camera_gallery(frm, updated);
					})
				);
			}
			actions.append(
				make_gallery_button(
					"↑",
					"btn-default",
					() => {
						if (index === 0) return;
						const updated = read_camera_gallery(frm);
						[updated[index - 1], updated[index]] = [
							updated[index],
							updated[index - 1],
						];
						set_camera_gallery(frm, updated);
					},
					index === 0
				)
			);
			actions.append(
				make_gallery_button(
					"↓",
					"btn-default",
					() => {
						if (index >= gallery.length - 1) return;
						const updated = read_camera_gallery(frm);
						[updated[index], updated[index + 1]] = [
							updated[index + 1],
							updated[index],
						];
						set_camera_gallery(frm, updated);
					},
					index >= gallery.length - 1
				)
			);
			if (!frm.is_new())
				actions.append(
					make_gallery_button(__("Add notes"), "btn-default", () =>
						window.cam_camera_wizard.annotate(frm.doc.name, photo, (noted) => {
							const updated = read_camera_gallery(frm);
							updated.push({
								...noted,
								description: "",
								is_primary: false,
								sort_order: updated.length,
							});
							set_camera_gallery(frm, updated);
						})
					)
				);
			actions.append(
				make_gallery_button(__("Remove"), "btn-danger", () => {
					const updated = read_camera_gallery(frm).filter(
						(_item, item_index) => item_index !== index
					);
					if (updated.length && !updated.some((item) => item.is_primary))
						updated[0].is_primary = true;
					set_camera_gallery(frm, updated);
				})
			);
			card.append(actions);
		}
		cards.append(card);
	});
	panel.append(cards);
	wrapper.append(panel);
}

// Lightweight in-form location picker. It uses the app's bundled Leaflet and
// authenticated local tile proxy; clicking the map updates the stored WGS84 pair.
async function ensure_camera_picker_leaflet() {
	const cssHref = "/assets/camera_archive_management/vendor/leaflet/leaflet.css";
	const stylesheet = Array.from(document.querySelectorAll('link[rel="stylesheet"]')).find(
		(link) => new URL(link.href).pathname === cssHref
	);
	if (!stylesheet) {
		await new Promise((resolve) => {
			const link = document.createElement("link");
			link.rel = "stylesheet";
			link.href = cssHref;
			link.onload = resolve;
			link.onerror = resolve;
			document.head.append(link);
		});
	}
	if (!window.L?.map)
		await frappe.require("/assets/camera_archive_management/vendor/leaflet/leaflet.js");
	return window.L;
}

function render_camera_location_picker(frm) {
	const wrapper = frm.fields_dict.location_map_picker?.$wrapper?.get(0);
	if (!wrapper) return;
	const old = wrapper.querySelector(".cam-camera-location-map");
	if (old?._camMap) {
		frm._cam_view_editor?.destroy();
		old._camMap.remove();
	}
	frm._cam_view_editor = frm._cam_view_map = frm._cam_view_controls = null;
	const generation = (frm._camLocationMapGeneration || 0) + 1;
	frm._camLocationMapGeneration = generation;
	wrapper.replaceChildren();
	const host = document.createElement("div");
	host.className = "cam-camera-location-picker";
	host._camFrm = frm;
	host.innerHTML = `<p class="text-muted">${__(
		"Search for a place, click the map, or drag the marker. Coordinates and address remain on this camera only."
	)}</p><div class="cam-camera-location-tools"><input type="search" class="form-control cam-location-search" placeholder="${__(
		"Search city, address, or place"
	)}"><button type="button" class="btn btn-default cam-location-search-button">${__(
		"Search"
	)}</button><button type="button" class="btn btn-default cam-location-reverse-button">${__(
		"Find address"
	)}</button><span class="text-muted cam-location-status" aria-live="polite"></span></div><div class="cam-camera-location-map" style="height: 320px; min-height: 240px; border: 1px solid var(--border-color); border-radius: 6px;"></div>`;
	wrapper.append(host);
	if (window.cam_geo && (frm.perm?.[0]?.write || frm.doc.__islocal) && !frm.is_read_only?.()) {
		host.querySelector(".cam-camera-location-tools").prepend(
			window.cam_geo.position_input(async (position) => {
				await frm.set_value({
					latitude: String(position.latitude),
					longitude: String(position.longitude),
					location_source: "GPS entry",
				});
				host.querySelector(".cam-camera-location-map")?._camMap?.setView(
					[Number(position.latitude), Number(position.longitude)],
					16
				);
			})
		);
	}
	ensure_camera_picker_leaflet()
		.then((L) => {
			if (
				frm._camLocationMapGeneration !== generation ||
				!wrapper.isConnected ||
				!host.isConnected ||
				!L?.map
			)
				return;
			const mapElement = host.querySelector(".cam-camera-location-map");
			const latitude = Number.parseFloat(frm.doc.latitude);
			const longitude = Number.parseFloat(frm.doc.longitude);
			const hasPoint = Number.isFinite(latitude) && Number.isFinite(longitude);
			const map = L.map(mapElement).setView(
				hasPoint ? [latitude, longitude] : [20, 0],
				hasPoint ? 12 : 2
			);
			mapElement._camMap = map;
			frm._cam_view_map = map;
			const geo = window.cam_geo;
			geo.add_basemap(L, map);
			const editable = Boolean(
				(frm.perm?.[0]?.write || frm.doc.__islocal) && !frm.is_read_only?.()
			);
			const editor = (frm._cam_view_editor = new geo.ViewEditor(
				L,
				map,
				camera_view_values(frm),
				{
					readonly: !editable,
					reposition: true,
					async onchange(changes) {
						if (frm._cam_view_syncing) return;
						frm._cam_view_syncing = true;
						try {
							const values = { ...changes };
							if ("latitude" in values || "longitude" in values)
								values.location_source = "Manual map";
							await frm.set_value(values);
						} finally {
							frm._cam_view_syncing = false;
						}
					},
				}
			));
			const controls = geo.el("div", { class: "cam-geo-controls cam-shared-map-controls" });
			frm._cam_view_controls = geo.view_controls(editor, controls, {
				presets: () => (frm.doc.fov_presets || []).filter((row) => row.preset_name),
			});
			host.append(controls);
			const setPoint = (point) => {
				if (!editable) return;
				editor.set({ latitude: String(point.lat), longitude: String(point.lng) });
				frm.set_value({
					latitude: String(point.lat),
					longitude: String(point.lng),
					location_source: "Manual map",
				});
			};
			const searchInput = host.querySelector(".cam-location-search");
			const searchButton = host.querySelector(".cam-location-search-button");
			const reverseButton = host.querySelector(".cam-location-reverse-button");
			searchButton.disabled = reverseButton.disabled = !editable;
			searchInput.disabled = !editable;
			searchButton.addEventListener("click", () =>
				search_camera_location(frm, map, setPoint, host)
			);
			searchInput.addEventListener("keydown", (event) => {
				if (event.key === "Enter") search_camera_location(frm, map, setPoint, host);
			});
			reverseButton.addEventListener("click", () => reverse_camera_location(frm, host));
			map.invalidateSize();
			const formRoot = frm.wrapper?.get?.(0) || frm.wrapper;
			if (!frm._camLocationMapResizeBound) {
				formRoot?.querySelectorAll?.(".form-tabs .nav-link").forEach((tab) => {
					tab.addEventListener("click", () =>
						window.setTimeout(() => {
							const currentMap = frm.fields_dict.location_map_picker?.$wrapper
								?.get(0)
								?.querySelector(".cam-camera-location-map")?._camMap;
							currentMap?.invalidateSize();
						}, 100)
					);
				});
				frm._camLocationMapResizeBound = true;
			}
			window.setTimeout(() => map.invalidateSize(), 250);
		})
		.catch((error) => {
			if (frm._camLocationMapGeneration !== generation || !host.isConnected) return;
			const message = document.createElement("p");
			message.className = "text-muted";
			message.textContent = __(
				"The map could not be loaded. Enter latitude and longitude manually."
			);
			host.append(message);
			console.warn("Camera location picker unavailable", error);
		});
}

function apply_camera_search_result(result, map, setPoint, host) {
	const latitude = Number.parseFloat(result.latitude);
	const longitude = Number.parseFloat(result.longitude);
	if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;
	setPoint({ lat: latitude, lng: longitude });
	map.setView([latitude, longitude], 14);
	if (result.address) apply_camera_address_result(host._camFrm, result.address);
	host.querySelector(".cam-location-status").textContent =
		result.label || __("Location selected.");
}

async function search_camera_location(frm, map, setPoint, host) {
	const query = host.querySelector(".cam-location-search").value.trim();
	const status = host.querySelector(".cam-location-status");
	if (query.length < 2) {
		status.textContent = __("Enter at least two characters to search.");
		return;
	}
	status.textContent = __("Searching locations…");
	try {
		const response = await frappe.call({
			method: "camera_archive_management.api.spatial.search_locations",
			args: { query },
			type: "POST",
		});
		const results = response.message || [];
		if (!results.length) {
			status.textContent = __(
				"No local match found. Enable the configured online geocoder or click the map."
			);
			return;
		}
		if (results.length === 1) {
			apply_camera_search_result(results[0], map, setPoint, host);
			return;
		}
		const dialog = new frappe.ui.Dialog({
			title: __("Choose a location"),
			fields: [{ fieldname: "results", fieldtype: "HTML" }],
		});
		const list = document.createElement("div");
		list.className = "cam-location-search-results";
		results.forEach((result) => {
			const button = document.createElement("button");
			button.type = "button";
			button.className = "btn btn-default btn-block";
			button.textContent = result.label || `${result.latitude}, ${result.longitude}`;
			button.addEventListener("click", () => {
				apply_camera_search_result(result, map, setPoint, host);
				dialog.hide();
			});
			list.append(button);
		});
		dialog.show();
		dialog.fields_dict.results.$wrapper.empty().append(list);
		status.textContent = __("Choose a matching location.");
	} catch (error) {
		status.textContent = error.message || __("Location search failed.");
	}
}

async function reverse_camera_location(frm, host) {
	const latitude = frm.doc.latitude;
	const longitude = frm.doc.longitude;
	const status = host.querySelector(".cam-location-status");
	if (
		latitude === null ||
		latitude === undefined ||
		latitude === "" ||
		longitude === null ||
		longitude === undefined ||
		longitude === ""
	) {
		status.textContent = __("Select a map location first.");
		return;
	}
	status.textContent = __("Looking up address…");
	try {
		const response = await frappe.call({
			method: "camera_archive_management.api.spatial.resolve_coordinates",
			args: { latitude, longitude, allow_external: 1 },
			type: "POST",
		});
		const result = response.message || {};
		const externalAddress = result.external_result?.address;
		if (externalAddress) {
			await apply_camera_address_result(frm, {
				...externalAddress,
				display_name: externalAddress.display_name || result.external_result.display_name,
			});
			status.textContent =
				result.external_result.display_name ||
				__("Address fields populated; review before saving.");
		} else {
			const hierarchy = result.admin_hierarchy || result.hierarchy || [];
			const place = result.nearest_place?.place_name;
			const address = [place, ...hierarchy.map((item) => item.label).filter(Boolean)]
				.filter(Boolean)
				.join(", ");
			if (address) await frm.set_value("address", address);
			status.textContent = __(
				"Location text was added to Street Address; choose matching Country, Governorate, City, and Street records separately."
			);
		}
	} catch (error) {
		status.textContent =
			error.message || __("Address lookup failed. You can enter address fields manually.");
	}
}

async function apply_camera_address_result(frm, address = {}) {
	const first = (...values) =>
		values.find((value) => typeof value === "string" && value.trim()) || "";
	const street = [
		first(address.house_number),
		first(address.road, address.pedestrian, address.residential, address.street),
	]
		.filter(Boolean)
		.join(" ");
	const place = first(
		address.city,
		address.town,
		address.village,
		address.municipality,
		address.hamlet
	);
	const region = first(address.state, address.region, address.county, address.state_district);
	const label = first(address.display_name);
	const value =
		label || [street, place, region, first(address.country)].filter(Boolean).join(", ");
	if (value) await frm.set_value("address", value);
	const linked = {};
	const text = (value) => (typeof value === "string" ? value.trim().toLowerCase() : "");
	const fetch = async (doctype, fields, filters) => {
		try {
			const result = await frappe.call({
				method: "frappe.client.get_list",
				args: { doctype, fields, filters, limit_page_length: 20 },
			});
			return result.message || [];
		} catch (_) {
			return [];
		}
	};
	const countryText = text(first(address.country, address.country_name));
	const countryCode = text(first(address.country_code, address.CountryCode));
	if (countryText || countryCode) {
		const countries = await fetch("Country", ["name", "country_name", "code"], {});
		const country =
			countries.find((row) => countryCode && text(row.code) === countryCode) ||
			countries.find(
				(row) =>
					countryText &&
					(text(row.name) === countryText || text(row.country_name) === countryText)
			);
		if (country) linked.country = country.name;
	}
	if (region) {
		const filters = { is_active: 1, governorate_name: ["=", region] };
		if (linked.country) filters.country = linked.country;
		const rows = await fetch(
			"CAM Governorate",
			["name", "governorate_name", "country"],
			filters
		);
		const match =
			rows.length === 1 && text(rows[0].governorate_name) === text(region) ? rows[0] : null;
		if (match) {
			linked.province = match.name;
			linked.country = match.country;
		}
	}
	if (place) {
		const filters = { is_active: 1, city_name: ["=", place] };
		if (linked.province) filters.governorate = linked.province;
		else if (linked.country) filters.country = linked.country;
		const rows = await fetch(
			"CAM City",
			["name", "city_name", "governorate", "country"],
			filters
		);
		const match =
			rows.length === 1 && text(rows[0].city_name) === text(place) ? rows[0] : null;
		if (match) {
			linked.city = match.name;
			linked.province = match.governorate;
			linked.country = match.country;
		}
	}
	const road = first(address.road, address.pedestrian, address.residential, address.street);
	if (road && linked.city) {
		const rows = await fetch("CAM Street", ["name", "street_name", "city"], {
			is_active: 1,
			city: linked.city,
		});
		const match = rows.find((row) => text(row.street_name) === text(road));
		if (match) linked.street = match.name;
	}
	if (Object.keys(linked).length) await set_camera_location_chain(frm, linked);
}
