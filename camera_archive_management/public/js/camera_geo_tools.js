// Shared map parts of the camera app: Leaflet loader, basemaps, view editor and polygon editor.
// The map page, the forms and the camera wizard use the same parts, so they behave the same.
(function () {
	const __ = window.cam_translate || globalThis.__ || ((value) => value);
	const VENDOR = "/assets/camera_archive_management/vendor/leaflet/";
	const API = "camera_archive_management.api.";
	const STATUS_COLOR = { Active: "#0f766e", Inactive: "#64748b", Maintenance: "#d97706" };
	// These are fixed application values, not arbitrary record names or user-entered text.
	const CAMERA_TYPES = new Set([
		"Fixed",
		"PTZ",
		"Dome",
		"Bullet",
		"Thermal",
		"ANPR",
		"Multi-sensor",
	]);
	const VEHICLE_TYPES = new Set([
		"Passenger car",
		"Van",
		"Truck",
		"Bus",
		"Motorcycle",
		"Bicycle",
		"Emergency vehicle",
		"Other / unknown",
	]);
	const VALUES = {
		status: new Set(["Active", "Inactive", "Maintenance"]),
		camera_status: new Set(["Active", "Inactive", "Maintenance"]),
		vehicle_status: new Set(["Active", "Inactive"]),
		account_status: new Set(["Active", "Inactive"]),
		importance: new Set(["Low", "Medium", "High", "Critical"]),
		priority: new Set(["Low", "Medium", "High", "Critical"]),
		severity: new Set(["Low", "Medium", "High", "Critical"]),
		case_status: new Set(["Open", "In Review", "Closed"]),
		target_type: new Set(["Gate", "Road", "Entrance", "Yard", "Other"]),
		event_source: new Set(["Manual log", "Imported"]),
		compass: new Set([
			"N",
			"NNE",
			"NE",
			"ENE",
			"E",
			"ESE",
			"SE",
			"SSE",
			"S",
			"SSW",
			"SW",
			"WSW",
			"W",
			"WNW",
			"NW",
			"NNW",
		]),
		tile_label: new Set([
			"Local map",
			"Natural Earth Vector — Siraj Research",
			"Standard (OpenStreetMap)",
			"Aerial — Esri World Imagery",
			"Hybrid — Esri Imagery + Labels",
			"Stamen Toner (high-contrast B&W)",
			"Stamen Terrain (hillshade)",
			"Stamen Watercolor (artistic)",
			"USGS Topographic (North America)",
			"NASA MODIS True-Color (satellite, daily)",
		]),
		configuration_type: new Set(["Registration-based", "IP-based", "Email-based"]),
		sensor_size: new Set([
			'1/4"',
			'1/3.2"',
			'1/3"',
			'1/2.9"',
			'1/2.8"',
			'1/2.7"',
			'1/2.5"',
			'1/2"',
			'1/1.8"',
			'1/1.2"',
			'2/3"',
			'1"',
		]),
		motion_type: new Set(["Entry", "Exit"]),
		confidence: new Set(["Certain", "Probable", "Uncertain"]),
		lookup_source: new Set([
			"Manual",
			"manual",
			"GPS",
			"Address Lookup",
			"Imported",
			"Siraj",
			"Natural Earth",
			"Geocoder",
			"Unknown",
			"local_boundary",
			"local_gazetteer",
			"no_local_match",
			"external_provider",
		]),
		location_source: new Set([
			"Manual",
			"manual",
			"Manual map",
			"GPS",
			"GPS entry",
			"Address Lookup",
			"Address lookup",
			"Imported",
			"Siraj",
			"Natural Earth",
			"Geocoder",
			"Unknown",
			"local_boundary",
			"local_gazetteer",
			"no_local_match",
			"external_provider",
		]),
		lookup_confidence: new Set(["Low", "Medium", "High", "Certain", "Probable", "Uncertain"]),
		location_confidence: new Set([
			"Low",
			"Medium",
			"High",
			"Certain",
			"Probable",
			"Uncertain",
		]),
		fov_shape: new Set(["Wedge", "360", "Polygon"]),
		fov_source: new Set(["Manual", "Estimated", "Surveyed", "Imported"]),
		fov_confidence: new Set(["Low", "Medium", "High"]),
		mount_type: new Set(["Wall", "Pole", "Ceiling"]),
		indoor_outdoor: new Set(["Indoor", "Outdoor"]),
		camera_type: CAMERA_TYPES,
		vehicle_type: VEHICLE_TYPES,
	};
	const SELECT_PARENTS = new Set([
		"Camera",
		"CAM Vehicle",
		"Camera Account",
		"Motion Event",
		"Camera Coverage Target",
		"Camera Incident Case",
	]);
	const RAW_LINKS = new Set([
		"Camera",
		"CAM Vehicle",
		"Camera Account",
		"Camera Category",
		"CAM City",
		"CAM Governorate",
		"CAM Street",
		"Camera Incident Case",
		"Motion Event",
		"CAM Map View",
		"Geo Admin Area",
		"Geo Boundary",
		"Geo Dataset",
		"Geo Gazetteer Place",
		"CAM Export Log",
	]);
	const REFERENCE_DESCRIPTIONS = {
		"Camera Type": {
			Fixed: "Fixed-view camera with a stationary field of view.",
			PTZ: "Pan-tilt-zoom camera with steerable optics.",
			Dome: "Dome-housed camera; specify fixed or PTZ behavior in the record.",
			Bullet: "Weather-resistant directional camera housing.",
			Thermal: "Thermal or infrared imaging camera.",
			ANPR: "Automatic number-plate recognition camera.",
			"Multi-sensor": "Multi-imager or panoramic surveillance device.",
		},
		"Vehicle Type": {
			"Passenger car": "Passenger vehicles including saloons, estates, and SUVs.",
			Van: "Light commercial vans and delivery vehicles.",
			Truck: "Heavy goods and freight vehicles.",
			Bus: "Public, school, and charter buses.",
			Motorcycle: "Powered two- and three-wheel vehicles.",
			Bicycle: "Pedal bicycles and cargo bicycles.",
			"Emergency vehicle": "Emergency response and public-safety vehicles.",
			"Other / unknown": "Unclassified or not-yet-identified vehicle.",
		},
	};
	function display_value(field, value) {
		if (typeof value !== "string" || !value) return value;
		return VALUES[field]?.has?.(value) ? __(value) : value;
	}
	function reference_description(doctype, name, value) {
		if (typeof value !== "string" || REFERENCE_DESCRIPTIONS[doctype]?.[name] !== value)
			return value;
		return __(value);
	}
	function reference_field(doctype) {
		if (doctype === "Camera Type") return "camera_type";
		if (doctype === "Vehicle Type") return "vehicle_type";
		return null;
	}
	function select_field(df) {
		if (df?.fieldname !== "status") return df?.fieldname;
		return (
			{
				"Camera Incident Case": "case_status",
				"CAM Vehicle": "vehicle_status",
				"Camera Account": "account_status",
			}[df.parent || df.context] || df.fieldname
		);
	}
	function reference_link(field, value, df) {
		if (value === null || value === undefined || value === "") return "";
		const canonical = String(value);
		const label = display_value(field, canonical);
		const title = __(df?.label || (field === "camera_type" ? "Type" : "Vehicle Type"));
		const escape = frappe.utils.escape_html;
		return `<span class="ellipsis" title="${escape(
			`${title}: ${label}`
		)}"><a class="filterable ellipsis" data-filter="${escape(
			`${field},=,${canonical}`
		)}">${escape(label)}</a></span>`;
	}
	function install_reference_links() {
		if (typeof frappe === "undefined") return;
		// Native Link formatting translates every title. Limit that behavior to our seeded types;
		// the same formatter is used by forms, lists, Script Reports and Report Builder.
		const formatters = frappe.form?.formatters;
		if (formatters?.Data && !formatters.Data.__cam_reference) {
			const original = formatters.Data;
			const fields = {
				Camera: { lookup_source: "lookup_source" },
				"Motion Event": {
					location_source_snapshot: "location_source",
					camera_type_snapshot: "camera_type",
				},
				"Motion Event Nearby Camera": { camera_status: "camera_status" },
			};
			const wrapped = function (value, df) {
				const fieldsForType = Object.hasOwn(fields, df?.parent) ? fields[df.parent] : null;
				const field = df?.fieldtype === "Data" && fieldsForType?.[df.fieldname];
				return original.call(this, field ? display_value(field, value) : value, df);
			};
			wrapped.__cam_reference = true;
			formatters.Data = wrapped;
		}
		if (formatters?.Select && !formatters.Select.__cam_reference) {
			const original = formatters.Select;
			const wrapped = function (value, df) {
				const field = select_field(df);
				if (
					SELECT_PARENTS.has(df?.parent || df?.context) &&
					typeof value === "string" &&
					value
				) {
					const label = field === "naming_series" ? value : display_value(field, value);
					return formatters.Data(label, df);
				}
				return original.call(this, value, df);
			};
			wrapped.__cam_reference = true;
			formatters.Select = wrapped;
		}
		if (formatters?.Link && !formatters.Link.__cam_reference) {
			const original = formatters.Link;
			const wrapped = function (value, df, options, doc) {
				const doctype = df?._options || df?.options;
				const field = reference_field(doctype);
				if (!field && !RAW_LINKS.has(doctype)) return original.apply(this, arguments);
				if (value === null || value === undefined || value === "") return "";
				const canonical = String(value);
				let title = frappe.utils.get_link_title?.(doctype, canonical);
				if (title === canonical) title = null;
				const custom = frappe.form.link_formatters?.[doctype];
				if (!title && custom && doc && doctype !== doc.doctype)
					title = custom(canonical, doc, df);
				const text = options?.label || title || canonical;
				const label = text === canonical && field ? display_value(field, canonical) : text;
				if (options?.only_value) return label;
				const escape = frappe.utils.escape_html;
				if (options?.for_print) return escape(label);
				if (df.link_onclick) {
					return `<a onclick="${escape(
						`${df.link_onclick}; return false;`
					)}" href="#">${escape(label)}</a>`;
				}
				if (frappe.model?.can_read?.(doctype) === false) return escape(label);
				const slug =
					frappe.router?.slug?.(doctype) || doctype.toLowerCase().replaceAll(" ", "-");
				return `<a href="/desk/${encodeURIComponent(slug)}/${encodeURIComponent(
					canonical
				)}" data-doctype="${escape(doctype)}" data-name="${escape(
					canonical
				)}" data-value="${escape(canonical)}">${escape(label)}</a>`;
			};
			wrapped.__cam_reference = true;
			formatters.Link = wrapped;
		}
		const link = frappe.ui?.form?.ControlLink?.prototype;
		if (link?.get_translated && !link.__cam_reference) {
			const original = link.get_translated;
			link.get_translated = function (value) {
				const doctype = this.get_options?.();
				const field = reference_field(doctype);
				if (field) return display_value(field, value);
				return RAW_LINKS.has(doctype) ? value : original.call(this, value);
			};
			link.__cam_reference = true;
		}
		const select = frappe.ui?.form?.ControlSelect?.prototype;
		if (select?.set_options && !select.__cam_reference) {
			const original = select.set_options;
			select.set_options = function (value) {
				const result = original.apply(this, arguments);
				const parent = this.df?.parent || this.df?.context || this.doctype;
				if (SELECT_PARENTS.has(parent)) {
					const field = select_field({ ...this.df, parent });
					this.$input?.find?.("option")?.each?.((_index, option) => {
						const raw = option.value;
						if (!raw) return;
						const explicit = Array.isArray(this.df.options)
							? this.df.options.find((item) => item?.value === raw)
							: null;
						if (explicit?.label && explicit.label !== raw) return;
						option.textContent =
							field === "naming_series" ? raw : display_value(field, raw);
					});
				}
				return result;
			};
			select.__cam_reference = true;
		}
	}
	function reference_form(frm) {
		const field = frm.fields_dict.description;
		const nameField = frm.fields_dict.type_name;
		const name = frm.doc.type_name || frm.doc.name;
		const description = reference_description(frm.doctype, name, frm.doc.description);
		const fieldname = frm.doctype === "Camera Type" ? "camera_type" : "vehicle_type";
		const translatedName = display_value(fieldname, name);
		if (field?.set_description)
			field.set_description(
				description && description !== frm.doc.description
					? frappe.utils.escape_html(description)
					: ""
			);
		if (nameField?.set_description)
			nameField.set_description(
				translatedName && translatedName !== name
					? frappe.utils.escape_html(translatedName)
					: ""
			);
	}
	const fov = () => window.cam_fov;
	const number = (value) => {
		const result = Number.parseFloat(value);
		return Number.isFinite(result) ? result : null;
	};
	const coordinate = (value, limit) => {
		if (typeof value !== "string" && typeof value !== "number") return null;
		const digits = "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹";
		const text = String(value)
			.trim()
			.replace(/[٠-٩۰-۹٫]/g, (digit) => {
				const index = digits.indexOf(digit);
				return index < 0 ? "." : String(index % 10);
			});
		if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(text)) return null;
		const parsed = Number(text);
		return Number.isFinite(parsed) && Math.abs(parsed) <= limit ? parsed : null;
	};
	const coordinates = (latitude, longitude) => {
		const lat = coordinate(latitude, 90),
			lon = coordinate(longitude, 180);
		return lat === null || lon === null ? null : [lat, lon];
	};
	const round = (value, digits = 1) => Math.round(value * 10 ** digits) / 10 ** digits;

	// --- small helpers ------------------------------------------------------------------------

	// Text always goes in as text, so a camera name can never become markup.
	function el(tag, options = {}, ...children) {
		const element = document.createElement(tag);
		for (const [key, value] of Object.entries(options)) {
			if (value === undefined || value === null || value === false) continue;
			if (key === "class") element.className = value;
			else if (key === "text") element.textContent = value;
			else if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
			else if (key in element && typeof value !== "string") element[key] = value;
			else element.setAttribute(key, value);
		}
		return fill(element, ...children);
	}

	function fill(element, ...children) {
		const shown = (child) => child !== null && child !== undefined && child !== false;
		element.append(...children.filter(shown));
		return element;
	}

	function refill(element, ...children) {
		element.replaceChildren();
		return fill(element, ...children);
	}

	function button(label, onclick, options = {}) {
		return el("button", {
			type: "button",
			class: `btn btn-xs ${options.primary ? "btn-primary" : "btn-default"} ${
				options.class || ""
			}`,
			text: label,
			title: options.title,
			disabled: options.disabled,
			onclick,
		});
	}

	function select(options, value, onchange) {
		const element = el("select", { class: "form-control input-xs" });
		for (const [key, label] of options)
			element.append(el("option", { value: key, text: label }));
		element.value = value ?? "";
		if (onchange) element.addEventListener("change", () => onchange(element.value));
		return element;
	}

	function labelled(label, control) {
		return el("label", { class: "cam-geo-field" }, el("span", { text: label }), control);
	}

	async function call(method, args = {}, type = "GET", options = {}) {
		const response = await frappe.call({ method: API + method, args, type, ...options });
		return response.message;
	}

	function download(method, args = {}) {
		const query = new URLSearchParams();
		for (const [key, value] of Object.entries(args))
			if (value !== undefined && value !== null && value !== "") query.set(key, value);
		window.open(`/api/method/${API}${method}?${query}`, "_blank");
	}

	function distance_text(meters) {
		return meters >= 1000 ? `${round(meters / 1000, 2)} km` : `${round(meters, 1)} m`;
	}

	function area_text(square_meters) {
		return square_meters >= 1e6
			? `${round(square_meters / 1e6, 2)} km²`
			: `${Math.round(square_meters).toLocaleString("en-US")} m²`;
	}

	// --- Leaflet and basemaps -----------------------------------------------------------------

	let leaflet_runtime, leaflet_promise;
	function leaflet() {
		if (leaflet_runtime) return Promise.resolve(leaflet_runtime);
		leaflet_promise ??= new Promise((resolve, reject) => {
			const href = `${VENDOR}leaflet.css`;
			if (
				!Array.from(document.querySelectorAll('link[rel="stylesheet"]')).some(
					(link) =>
						link.getAttribute("href") === href ||
						link.href?.split("?")[0].endsWith(href)
				)
			)
				document.head.append(el("link", { rel: "stylesheet", href }));
			// Frappe 1.2 and Camera 1.9 must never share L: Frappe's Draw plugin
			// registers global-L hooks on Marker. Restore both UMD globals synchronously
			// on script load, before any other async callback can construct a marker.
			const previous = window.L,
				previousExport = window.leaflet;
			const restore = () => {
				window.L = previous;
				if (previousExport === undefined) delete window.leaflet;
				else window.leaflet = previousExport;
			};
			const script = el("script", { src: `${VENDOR}leaflet.js` });
			script.onload = () => {
				const loaded = window.L;
				restore();
				if (!loaded || loaded === previous || typeof loaded.map !== "function") {
					leaflet_promise = null;
					reject(new Error(__("The local map library did not load.")));
					return;
				}
				leaflet_runtime = loaded;
				resolve(loaded);
			};
			script.onerror = () => {
				restore();
				leaflet_promise = null;
				reject(new Error(__("The local map library did not load.")));
			};
			document.head.append(script);
		});
		return leaflet_promise;
	}

	// A map without any image: a coordinate grid that is drawn in the browser.
	function grid_layer(L) {
		const Grid = L.GridLayer.extend({
			createTile(coords) {
				const size = this.getTileSize();
				const canvas = el("canvas", { width: size.x, height: size.y });
				const context = canvas.getContext("2d");
				context.fillStyle = "#f4f6f4";
				context.fillRect(0, 0, size.x, size.y);
				context.lineWidth = 1;
				for (let step = 0; step < size.x; step += 64) {
					context.strokeStyle = step ? "#e3e8e4" : "#c3ccc6";
					context.beginPath();
					context.moveTo(step + 0.5, 0);
					context.lineTo(step + 0.5, size.y);
					context.moveTo(0, step + 0.5);
					context.lineTo(size.x, step + 0.5);
					context.stroke();
				}
				const corner = this._map.unproject(coords.scaleBy(size), coords.z);
				const digits = Math.max(0, Math.min(5, Math.ceil(coords.z / 3) - 1));
				context.fillStyle = "#7c8a82";
				context.font = "10px sans-serif";
				context.fillText(
					`${corner.lat.toFixed(digits)}, ${L.Util.wrapNum(
						corner.lng,
						[-180, 180],
						true
					).toFixed(digits)}`,
					4,
					12
				);
				return canvas;
			},
		});
		return new Grid({ maxZoom: 22, minZoom: 0, zIndex: 0 });
	}

	let config_promise,
		provider_unavailable = false;
	function tile_config() {
		config_promise ??= call("tiles.config").catch(() => {
			config_promise = null;
			return {};
		});
		return config_promise;
	}

	async function tile_provider(layer) {
		if (layer === "local") return { state: "disabled" };
		if (!provider_unavailable) {
			try {
				return (await call("tiles.provider", { layer })) || {};
			} catch (error) {
				if (
					![404, 417].includes(
						Number(
							error?.status ||
								error?.statusCode ||
								error?.status_code ||
								error?.response?.status
						)
					)
				)
					throw error;
				provider_unavailable = true;
			}
		}
		try {
			const config = await call("tiles.config", { layer });
			if (config?.provider) return config.provider;
		} catch (_) {
			// Older deployments may reject an extra argument; only their default is safe to reuse.
		}
		const current = await tile_config();
		return current.default_layer === layer ? current.provider || {} : {};
	}

	function local_fallback(L, map, config, selected) {
		if (selected === "local" || !map?._container || map.cam_local_fallback) return;
		const local = config?.local || config?.layers?.find((layer) => layer.id === "local");
		if (!local) return;
		const layer = L.tileLayer(
			`/api/method/${API}tiles.tile?layer=local&variant=base&z={z}&x={x}&y={y}`,
			{
				minZoom: local.minZoom,
				maxZoom: 22,
				maxNativeZoom: local.maxNativeZoom ?? local.maxZoom,
				attribution: local.attribution,
				zIndex: 1,
			}
		);
		map.cam_local_fallback = layer.addTo(map);
		return layer;
	}

	// Says on the map where its images come from: "local", "cache", "external", "grid" (chosen) or "none".
	function show_basemap_state(L, map, state) {
		map.cam_basemap_badge?.remove();
		const text = {
			local: __("Local map drawn by Siraj from boundaries on this server"),
			cache: __("Shared map cache on this server, no outside requests"),
			external: __("External map provider, turned on by the administrator"),
			grid: __("Coordinate grid, no map images"),
			none: __("No local map available: coordinate grid"),
		}[state];
		const badge = L.control({ position: "bottomleft" });
		badge.onAdd = () => {
			const element = el("div", {
				class: `cam-basemap-status is-${state}`,
				role: "status",
				text,
			});
			element.dataset.state = state;
			return element;
		};
		badge.show_missing = (missing) => {
			badge.getContainer().textContent = missing
				? `${text} · ${__("some images are missing here")}`
				: text;
		};
		map.cam_basemap_badge = badge.addTo(map);
		return badge;
	}

	// Siraj marks substitutes with widths that providers never return. Recheck only while the
	// selected provider can recover; never fetch directly or retry indefinitely when disabled.
	function monitor_tiles(layer, name, on_missing) {
		const pending = new Map();
		let timer = null;
		let active = true,
			failed_requests = 0,
			unavailable = false;
		const cancel = () => {
			if (timer !== null) clearTimeout(timer);
			timer = null;
		};
		const plan = (milliseconds) => {
			if (timer === null && active && !unavailable) timer = setTimeout(check, milliseconds);
		};
		const check = async () => {
			timer = null;
			if (!active || !pending.size || name === "local") return;
			try {
				const state = (await tile_provider(name)) || {};
				if (!active || !pending.size) return;
				if (state.state === "ready" || state.state === "unknown") {
					for (const [image, entry] of pending) {
						if (entry.attempts >= 2) continue;
						entry.attempts++;
						const separator = entry.url.includes("?") ? "&" : "?";
						image.src = `${entry.url}${separator}cam_retry=${Date.now()}`;
					}
					if ([...pending.values()].some((entry) => entry.attempts < 2)) plan(6000);
				} else if (state.state === "paused" || state.state === "trying") {
					const seconds = Number(state.retry_in);
					plan(
						Math.max(
							5000,
							Math.min(Number.isFinite(seconds) ? seconds * 1000 : 15000, 300000)
						)
					);
				}
			} catch (_) {
				// The map remains usable with the substitute when the Bench cannot answer.
			}
		};
		const note = (image, coords, failed = false) => {
			if (!image || !coords) return;
			if (failed && ++failed_requests >= 2) {
				unavailable = true;
				cancel();
			}
			if (!pending.has(image)) {
				const url = layer.getTileUrl?.(coords) || image.src;
				if (!url || url.startsWith("data:")) return;
				pending.set(image, { url, attempts: 0 });
			}
			on_missing?.(true);
			if (name !== "local" && !unavailable) plan(2000);
		};
		layer.on("tileload", (event) => {
			if ([510, 508, 1].includes(event.tile?.naturalWidth)) note(event.tile, event.coords);
			else if (pending.delete(event.tile)) on_missing?.(pending.size > 0);
		});
		layer.on("tileerror", (event) => note(event.tile, event.coords, true));
		layer.on("tileunload", (event) => {
			if (pending.delete(event.tile)) on_missing?.(pending.size > 0);
		});
		layer.on("add", () => {
			active = true;
		});
		layer.on("remove", () => {
			active = false;
			cancel();
			pending.clear();
		});
		return layer;
	}

	// The grid stays below Siraj's images for failures; all requests are on this server.
	async function add_basemap(L, map) {
		grid_layer(L).addTo(map);
		L.control.scale({ imperial: false }).addTo(map);
		const config = (await tile_config()) || {};
		if (!map._container) return;
		const shared =
			config.layers?.find((layer) => layer.id === config.default_layer) ||
			config.layers?.find((layer) => layer.id === "standard") ||
			config.layers?.[0];
		let state = "none";
		let layer;
		if (shared) {
			state = shared.id === "local" ? "local" : config.fetch_enabled ? "external" : "cache";
			layer = L.tileLayer(
				`/api/method/${API}tiles.tile?layer=${encodeURIComponent(
					shared.id
				)}&variant=base&z={z}&x={x}&y={y}`,
				{
					minZoom: shared.minZoom,
					maxZoom: 22,
					maxNativeZoom: shared.maxNativeZoom ?? shared.maxZoom,
					attribution: shared.attribution,
					zIndex: 2,
					errorTileUrl:
						"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='256' height='256'/%3E",
				}
			);
		}
		const badge = show_basemap_state(L, map, state);
		if (!layer) return;
		let failures = 0;
		layer.on("tileerror", () => {
			if (++failures >= 2) local_fallback(L, map, config, shared.id);
		});
		layer.on("tileload", () => {
			failures = 0;
		});
		monitor_tiles(layer, shared.id, (missing) => badge.show_missing(missing));
		layer.addTo(map);
		if (shared.overlay) {
			L.tileLayer(
				`/api/method/${API}tiles.tile?layer=${encodeURIComponent(
					shared.id
				)}&variant=overlay&z={z}&x={x}&y={y}`,
				{
					minZoom: shared.minZoom,
					maxZoom: 22,
					maxNativeZoom:
						shared.overlayMaxNativeZoom ?? shared.maxNativeZoom ?? shared.maxZoom,
					pane: "overlayPane",
					zIndex: 3,
					attribution: shared.attribution,
				}
			).addTo(map);
		}
	}

	// --- polygon editor -----------------------------------------------------------------------

	const dot = (L, kind) =>
		L.divIcon({ className: `cam-geo-handle cam-geo-${kind}`, iconSize: [16, 16] });

	// Draws and changes one ring. Click adds a corner, a small dot between two corners adds one
	// there, and a double click on a corner removes it.
	class PolygonEditor {
		constructor(L, map, { color = "#7c3aed", onchange, ondone } = {}) {
			Object.assign(this, { L, map, color, onchange, ondone });
			this.points = [];
			this.drawing = false;
			this.layer = L.layerGroup().addTo(map);
			this.on_click = (event) => {
				if (!this.drawing) return;
				this.points.push([event.latlng.lat, event.latlng.lng]);
				this.render();
			};
			map.on("click", this.on_click);
		}
		set_geometry(geometry) {
			const ring = geometry ? fov().lat_lngs(geometry)[0]?.[0] || [] : [];
			this.points = ring.slice(0, -1).map((point) => [...point]);
			this.drawing = false;
			this.render();
		}
		start() {
			this.points = [];
			this.drawing = true;
			this.render();
		}
		finish() {
			if (this.points.length < 3) {
				frappe.show_alert({
					message: __("A polygon needs at least three corners."),
					indicator: "orange",
				});
				return false;
			}
			this.drawing = false;
			this.render();
			this.changed();
			this.ondone?.();
			return true;
		}
		undo() {
			this.points.pop();
			this.render();
		}
		geometry() {
			if (this.points.length < 3) return null;
			const ring = this.points.map(([lat, lng]) => [round(lng, 8), round(lat, 8)]);
			return { type: "Polygon", coordinates: [[...ring, ring[0]]] };
		}
		changed() {
			this.onchange?.(this.geometry());
		}
		render() {
			const { L, layer, points } = this;
			layer.clearLayers();
			if (this.hidden || !points.length) return;
			const style = { color: this.color, weight: 2, fillOpacity: 0.15, interactive: false };
			this.shape = (
				this.drawing ? L.polyline(points, style) : L.polygon(points, style)
			).addTo(layer);
			points.forEach((point, index) => {
				const corner = L.marker(point, {
					icon: dot(L, "corner"),
					draggable: !this.readonly,
				}).addTo(layer);
				corner.on("drag", (event) => {
					points[index] = [event.latlng.lat, event.latlng.lng];
					this.shape.setLatLngs(points);
				});
				corner.on("dragend", () => {
					this.render();
					if (!this.drawing) this.changed();
				});
				corner.on("click", () => {
					if (this.drawing && index === 0) this.finish();
				});
				corner.on("dblclick", (event) => {
					L.DomEvent.stop(event);
					if (this.drawing || this.readonly || points.length <= 3) return;
					points.splice(index, 1);
					this.render();
					this.changed();
				});
				if (this.drawing || this.readonly) return;
				const next = points[(index + 1) % points.length];
				const middle = L.marker([(point[0] + next[0]) / 2, (point[1] + next[1]) / 2], {
					icon: dot(L, "middle"),
				}).addTo(layer);
				middle.on("click", () => {
					const place = middle.getLatLng();
					points.splice(index + 1, 0, [place.lat, place.lng]);
					this.render();
					this.changed();
				});
			});
		}
		destroy() {
			this.map.off("click", this.on_click);
			this.layer.remove();
		}
	}

	// --- view editor --------------------------------------------------------------------------

	// Shows the view of one camera with handles, and reports each change. It never saves.
	class ViewEditor {
		constructor(
			L,
			map,
			values,
			{ onchange, readonly = false, move = true, reposition = false } = {}
		) {
			Object.assign(this, { L, map, onchange, readonly, move, reposition });
			this.snap = false;
			this.listeners = [];
			this.street = false;
			this.layer = L.layerGroup().addTo(map);
			this.handles = L.layerGroup().addTo(map);
			this.polygon = new PolygonEditor(L, map, {
				onchange: (geometry) => this.update({ fov_geometry: JSON.stringify(geometry) }),
				ondone: () => this.listeners.forEach((listener) => listener()),
			});
			this.polygon.readonly = readonly;
			this.on_click = (event) => this.clicked(event.latlng);
			map.on("click", this.on_click);
			this.set(values);
		}
		// Values from outside: a form field, a preset or another record.
		set(values) {
			this.values = { ...this.values, ...values };
			if (this.values.fov_shape === "Polygon" && !this.polygon.drawing)
				this.polygon.set_geometry(fov().from_values(this.values));
			this.render();
		}
		// A change by the person who edits.
		update(changes) {
			this.values = { ...this.values, ...changes };
			this.render();
			this.onchange?.(changes, this.values);
			this.listeners.forEach((listener) => listener());
		}
		point() {
			return coordinates(this.values.latitude, this.values.longitude);
		}
		clicked(latlng) {
			if (this.readonly || this.polygon.drawing) return;
			const point = this.point();
			if (this.street && point) {
				const bearing = fov().distance_and_bearing(...point, latlng.lat, latlng.lng)[1];
				this.street = false;
				this.update({ bearing_deg: this.rounded(bearing, 15) });
			} else if (this.move && (!point || this.reposition)) {
				this.update(this.position(latlng));
			}
		}
		position(latlng) {
			return { latitude: latlng.lat.toFixed(7), longitude: latlng.lng.toFixed(7) };
		}
		rounded(value, step) {
			return this.snap ? Math.round(value / step) * step : round(value, 1);
		}
		fit() {
			const geometry = this.values.fov_enabled && fov().from_values(this.values);
			const point = this.point();
			if (geometry) {
				const bounds = this.L.latLngBounds(fov().lat_lngs(geometry).flat(2));
				if (point) bounds.extend(point);
				this.map.fitBounds(bounds.pad(0.25), { maxZoom: 19 });
			} else if (point) this.map.setView(point, 17);
		}
		render() {
			const { L, values } = this;
			this.layer.clearLayers();
			this.handles.clearLayers();
			const point = this.point();
			const polygon = values.fov_shape === "Polygon";
			this.polygon.hidden = !values.fov_enabled || !polygon;
			this.polygon.render();
			if (point) {
				const camera = L.marker(point, {
					icon: dot(L, "camera"),
					draggable: this.move && !this.readonly,
					title: __("Camera position"),
					zIndexOffset: 500,
				}).addTo(this.layer);
				camera.on("drag", (event) => {
					Object.assign(values, this.position(event.latlng));
					this.draw_shape();
				});
				camera.on("dragend", () => this.update(this.position(camera.getLatLng())));
			}
			this.shape = null;
			if (!values.fov_enabled || polygon || !point) return;
			this.draw_shape();
			if (!this.readonly) this.draw_handles(point);
		}
		draw_shape() {
			const geometry = this.values.fov_shape !== "Polygon" && fov().from_values(this.values);
			this.shape?.remove();
			this.shape =
				geometry &&
				this.L.polygon(fov().lat_lngs(geometry), {
					color: "#7c3aed",
					weight: 2,
					fillOpacity: 0.18,
					interactive: false,
				}).addTo(this.layer);
		}
		draw_handles([lat, lng]) {
			const { L, values } = this;
			const range = Number(values.view_range_m) || 0;
			if (!range) return;
			const wedge = values.fov_shape !== "360";
			const bearing = wedge ? Number(values.bearing_deg) || 0 : 90;
			const width = wedge ? Number(values.horizontal_fov_deg) || 0 : 360;
			const add = (kind, title, place, moved) => {
				const handle = L.marker(place, {
					icon: dot(L, kind),
					draggable: true,
					title,
					zIndexOffset: 600,
				}).addTo(this.handles);
				let changes = {};
				handle.on("drag", (event) => {
					const [distance, direction] = fov().distance_and_bearing(
						lat,
						lng,
						event.latlng.lat,
						event.latlng.lng
					);
					changes = moved(distance, direction);
					Object.assign(values, changes);
					this.draw_shape();
					this.listeners.forEach((listener) => listener());
				});
				handle.on("dragend", () => this.update(changes));
			};
			add(
				"range",
				__("Drag to set the range"),
				fov().destination(lat, lng, bearing, range),
				(distance) => ({
					view_range_m: Math.min(
						fov().MAX_RANGE_M,
						Math.max(1, this.rounded(distance, 5))
					),
				})
			);
			if (!wedge) return;
			add(
				"bearing",
				__("Drag to turn the camera"),
				fov().destination(lat, lng, bearing, range * 1.25),
				(_distance, direction) => ({
					bearing_deg: fov().mod(this.rounded(direction, 15)),
				})
			);
			if (width >= 360) return;
			for (const side of [-1, 1])
				add(
					"width",
					__("Drag to set the width"),
					fov().destination(lat, lng, bearing + (side * width) / 2, range),
					(_distance, direction) => {
						// The half width in the direction of this handle, up to a full circle.
						const half = fov().mod(side * (direction - bearing));
						return {
							horizontal_fov_deg: Math.min(
								359,
								Math.max(1, this.rounded((half > 270 ? 0 : half) * 2, 5))
							),
						};
					}
				);
		}
		draw_polygon() {
			this.update({ fov_enabled: 1, fov_shape: "Polygon" });
			this.polygon.start();
		}
		// Back to a wedge that covers what the polygon covered.
		reset_wedge() {
			const point = this.point();
			const changes = { fov_enabled: 1, fov_shape: "Wedge", fov_geometry: null };
			if (point && this.polygon.points.length >= 3) {
				const rays = this.polygon.points.map((corner) =>
					fov().distance_and_bearing(...point, ...corner)
				);
				const x = rays.reduce((sum, [d, b]) => sum + d * Math.cos((b * Math.PI) / 180), 0);
				const y = rays.reduce((sum, [d, b]) => sum + d * Math.sin((b * Math.PI) / 180), 0);
				changes.bearing_deg = fov().mod(round((Math.atan2(y, x) * 180) / Math.PI));
				changes.view_range_m = round(Math.max(...rays.map(([distance]) => distance)));
			}
			if (!Number(this.values.horizontal_fov_deg) || this.values.fov_shape === "360")
				changes.horizontal_fov_deg = 60;
			if (!changes.view_range_m && !Number(this.values.view_range_m))
				changes.view_range_m = 30;
			this.polygon.points = [];
			this.polygon.drawing = false;
			this.update(changes);
		}
		destroy() {
			this.map.off("click", this.on_click);
			this.polygon.destroy();
			this.layer.remove();
			this.handles.remove();
		}
	}

	// --- controls beside the map --------------------------------------------------------------

	// A round scale that a person can click, drag or turn with the arrow keys.
	function compass(onturn) {
		const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
		svg.setAttribute("viewBox", "-50 -50 100 100");
		svg.setAttribute("class", "cam-geo-compass");
		svg.setAttribute("role", "slider");
		svg.setAttribute("tabindex", "0");
		svg.setAttribute("aria-label", __("Bearing"));
		svg.setAttribute("aria-valuemin", "0");
		svg.setAttribute("aria-valuemax", "359");
		const add = (tag, attributes, text) => {
			const part = document.createElementNS("http://www.w3.org/2000/svg", tag);
			for (const [key, value] of Object.entries(attributes)) part.setAttribute(key, value);
			if (text) part.textContent = text;
			svg.append(part);
			return part;
		};
		add("circle", { r: 46, class: "cam-geo-compass-face" });
		for (let angle = 0; angle < 360; angle += 15)
			add("line", {
				x1: 0,
				x2: 0,
				y1: -46,
				y2: angle % 90 ? -42 : -38,
				transform: `rotate(${angle})`,
				class: "cam-geo-compass-tick",
			});
		for (const [text, x, y] of [
			["N", 0, -26],
			["E", 30, 4],
			["S", 0, 34],
			["W", -30, 4],
		])
			add(
				"text",
				{ x, y, "text-anchor": "middle", class: "cam-geo-compass-text" },
				__(text)
			);
		const needle = add("path", { d: "M0 -40L5 8L0 4L-5 8Z", class: "cam-geo-compass-needle" });
		let bearing = 0;
		const show = (value) => {
			bearing = fov().mod(Number(value) || 0);
			needle.setAttribute("transform", `rotate(${bearing})`);
			svg.setAttribute("aria-valuenow", String(Math.round(bearing)));
			svg.setAttribute(
				"aria-valuetext",
				`${round(bearing)}° ${display_value("compass", fov().compass(bearing))}`
			);
		};
		const turn = (event) => {
			const box = svg.getBoundingClientRect();
			const x = event.clientX - box.left - box.width / 2;
			const y = event.clientY - box.top - box.height / 2;
			onturn(fov().mod(Math.round((Math.atan2(x, -y) * 180) / Math.PI)), event);
		};
		svg.addEventListener("pointerdown", (event) => {
			svg.setPointerCapture(event.pointerId);
			turn(event);
		});
		svg.addEventListener("pointermove", (event) => {
			if (svg.hasPointerCapture(event.pointerId)) turn(event);
		});
		svg.addEventListener("keydown", (event) => {
			const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
			if (!step) return;
			event.preventDefault();
			onturn(fov().mod(Math.round(bearing) + step * (event.shiftKey ? 15 : 1)), event);
		});
		return { element: svg, show };
	}

	const SHAPES = () => [
		["Wedge", __("Wedge")],
		["360", __("All around (360°)")],
		["Polygon", __("Drawn polygon")],
	];

	function view_controls(editor, host, { presets = () => [] } = {}) {
		const inputs = {};
		const numeric = (field, label, max) => {
			const input = el("input", {
				type: "number",
				class: "form-control input-xs",
				min: "0",
				max: String(max),
				step: "any",
				onchange: () => editor.update({ [field]: number(input.value) ?? 0 }),
			});
			inputs[field] = input;
			return labelled(label, input);
		};
		const shape = select(SHAPES(), "Wedge", (value) => {
			if (value === "Polygon") {
				if (editor.polygon.points.length < 3) editor.draw_polygon();
				else editor.update({ fov_shape: value });
			} else if (value === "Wedge") editor.reset_wedge();
			else
				editor.update({
					fov_shape: value,
					horizontal_fov_deg: 360,
					view_range_m: Number(editor.values.view_range_m) || 30,
				});
			refresh();
		});
		const enabled = el("input", {
			type: "checkbox",
			onchange: () => {
				editor.update({ fov_enabled: enabled.checked ? 1 : 0 });
				if (enabled.checked && !Number(editor.values.view_range_m)) editor.reset_wedge();
				editor.fit();
				refresh();
			},
		});
		const dial = compass((bearing, event) => {
			const value = editor.snap ? fov().mod(Math.round(bearing / 15) * 15) : bearing;
			editor.update({ bearing_deg: value });
			event.preventDefault();
			refresh();
		});
		const facts = el("div", { class: "cam-geo-facts", "aria-live": "polite" });
		const direction = el(
			"div",
			{ class: "cam-geo-direction" },
			dial.element,
			el(
				"div",
				{},
				numeric("bearing_deg", __("Bearing (°)"), 360),
				numeric("horizontal_fov_deg", __("Width (°)"), 360)
			)
		);
		const ranges = el(
			"div",
			{ class: "cam-geo-row" },
			numeric("view_range_m", __("Range (m)"), fov().MAX_RANGE_M),
			numeric("near_range_m", __("Starts at (m)"), fov().MAX_RANGE_M)
		);
		const snap = el("input", {
			type: "checkbox",
			onchange: () => {
				editor.snap = snap.checked;
			},
		});
		const hint = el("p", { class: "text-muted cam-geo-hint" });
		const street = button(__("Along a street"), () => {
			editor.street = true;
			refresh();
		});
		const turn = button(__("Turn around"), () => {
			editor.update({
				bearing_deg: fov().mod((Number(editor.values.bearing_deg) || 0) + 180),
			});
			refresh();
		});
		const draw = button(__("Draw polygon"), () => {
			editor.draw_polygon();
			refresh();
		});
		const undo = button(__("Undo corner"), () => editor.polygon.undo());
		const finish = button(
			__("Finish polygon"),
			() => {
				editor.polygon.finish();
				refresh();
			},
			{ primary: true }
		);
		const reset = button(__("Reset to wedge"), () => {
			editor.reset_wedge();
			refresh();
		});
		const lens = button(__("Lens calculator"), () =>
			lens_dialog(editor.values, (changes) => {
				editor.update({ fov_enabled: 1, ...changes });
				if (editor.values.fov_shape === "Polygon") editor.reset_wedge();
				refresh();
			})
		);
		const preset = el("span", { class: "cam-geo-presets" });
		const tools = el(
			"div",
			{ class: "cam-geo-buttons" },
			street,
			turn,
			draw,
			undo,
			finish,
			reset,
			lens
		);
		host.append(
			el(
				"label",
				{ class: "cam-geo-check" },
				enabled,
				el("span", { text: __("Show field of view") })
			),
			labelled(__("Shape"), shape),
			direction,
			ranges,
			preset,
			el(
				"label",
				{ class: "cam-geo-check" },
				snap,
				el("span", { text: __("Snap to round values") })
			),
			tools,
			hint,
			facts
		);
		if (editor.readonly)
			host.querySelectorAll("input, select, button").forEach((control) => {
				control.disabled = true;
			});

		function refresh() {
			const { values } = editor;
			const on = Boolean(Number(values.fov_enabled));
			const polygon = values.fov_shape === "Polygon";
			const drawing = editor.polygon.drawing;
			enabled.checked = on;
			shape.value = values.fov_shape || "Wedge";
			for (const [field, input] of Object.entries(inputs))
				if (document.activeElement !== input)
					input.value = values[field] ? round(Number(values[field])) : 0;
			dial.show(values.bearing_deg);
			direction.hidden = !on || values.fov_shape === "360" || polygon;
			ranges.hidden = !on || polygon;
			shape.parentElement.hidden = !on;
			tools.hidden = editor.readonly;
			snap.parentElement.hidden = editor.readonly || !on || polygon;
			for (const [control, shown] of [
				[street, on && !polygon && values.fov_shape !== "360"],
				[turn, on && !polygon && values.fov_shape !== "360"],
				[draw, on && !drawing],
				[undo, drawing],
				[finish, drawing],
				[reset, on && polygon],
				[lens, !polygon],
			])
				control.hidden = !shown;
			hint.textContent = !editor.point()
				? __("Click the map to place the camera.")
				: drawing
				? __("Click the corners of the view, then choose Finish polygon.")
				: editor.street
				? __("Click a second point along the street.")
				: on && polygon && !editor.readonly
				? __("Drag a corner to move it. Double-click a corner to remove it.")
				: "";
			facts.textContent = on ? describe(values) : "";
			preset.replaceChildren(
				...(on && !editor.readonly ? presets() : []).map((row) =>
					button(row.preset_name, () => {
						editor.update({
							fov_shape: "Wedge",
							fov_geometry: null,
							bearing_deg: row.bearing_deg,
							horizontal_fov_deg: row.horizontal_fov_deg,
							view_range_m: row.view_range_m,
						});
						refresh();
					})
				)
			);
		}
		editor.listeners.push(refresh);
		refresh();
		return { refresh };
	}

	function describe(values) {
		if (values.fov_shape === "Polygon") return __("Drawn polygon");
		const parts = [];
		if (values.fov_shape !== "360")
			parts.push(
				`${round(Number(values.bearing_deg) || 0)}° ${__(
					fov().compass(Number(values.bearing_deg) || 0)
				)}`
			);
		parts.push(`${round(Number(values.horizontal_fov_deg) || 0)}°`);
		parts.push(distance_text(Number(values.view_range_m) || 0));
		// Numbers and compass letters keep their order in Arabic text too.
		return `\u2066${parts.join(" · ")}\u2069`;
	}

	// --- lens calculator ----------------------------------------------------------------------

	// The sizes that geo/fov.py knows, as listed on the Camera form.
	const SENSORS =
		'\n1/4"\n1/3.2"\n1/3"\n1/2.9"\n1/2.8"\n1/2.7"\n1/2.5"\n1/2"\n1/1.8"\n1/1.2"\n2/3"\n1"';

	function lens_dialog(values, apply) {
		const dialog = new frappe.ui.Dialog({
			title: __("Lens calculator"),
			fields: [
				{
					fieldname: "preset",
					label: __("Typical lens"),
					fieldtype: "Select",
					options: [
						{ value: "", label: __("Use the values below") },
						{ value: "Wide", label: __("Wide (90°)") },
						{ value: "Standard", label: __("Standard (60°)") },
						{ value: "Tele", label: __("Tele (30°)") },
					],
					default: values.focal_length_mm ? "" : "Standard",
				},
				{
					fieldname: "sensor",
					label: __("Sensor Size"),
					fieldtype: "Select",
					options: SENSORS,
					default: values.sensor_size || "",
					depends_on: "eval:!doc.preset",
				},
				{
					fieldname: "focal_length_mm",
					label: __("Focal Length (mm)"),
					fieldtype: "Float",
					default: values.focal_length_mm,
					depends_on: "eval:!doc.preset",
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "resolution_px",
					label: __("Horizontal Resolution (px)"),
					fieldtype: "Int",
					default: values.resolution_px || 1920,
				},
				{
					fieldname: "task",
					label: __("The range is where you can still"),
					fieldtype: "Select",
					options: [
						{ value: "Detect", label: __("detect a person (25 px/m)") },
						{ value: "Observe", label: __("observe a person (62.5 px/m)") },
						{ value: "Recognize", label: __("recognize a known person (125 px/m)") },
						{ value: "Identify", label: __("identify a person (250 px/m)") },
					],
					default: "Recognize",
				},
				{ fieldtype: "Section Break" },
				{ fieldname: "result", fieldtype: "HTML" },
			],
			primary_action_label: __("Calculate"),
			async primary_action(form) {
				const result = await call("fov.estimate_view", {
					sensor: form.preset ? "" : form.sensor,
					focal_length_mm: form.preset ? "" : form.focal_length_mm,
					preset: form.preset,
					resolution_px: form.resolution_px,
					mount_height_m: values.mount_height_m || "",
					tilt_deg: values.tilt_deg || "",
				});
				const range = result.ranges_m[form.task];
				const box = el(
					"div",
					{ class: "cam-geo-result" },
					el("strong", {
						text: `${result.horizontal_fov_deg}° · ${
							range ? distance_text(range) : __("no range without a resolution")
						}`,
					}),
					el(
						"ul",
						{ class: "text-muted small" },
						...result.notes.map((note) => el("li", { text: note }))
					),
					button(
						__("Use these values"),
						() => {
							const changes = {
								fov_shape: "Wedge",
								horizontal_fov_deg: result.horizontal_fov_deg,
								fov_source: "Estimated",
							};
							if (range) changes.view_range_m = range;
							if (result.near_range_m && result.near_range_m < (range || Infinity))
								changes.near_range_m = result.near_range_m;
							apply(changes);
							dialog.hide();
						},
						{ primary: true }
					)
				);
				dialog.fields_dict.result.$wrapper.empty().append(box);
			},
		});
		dialog.show();
	}

	// --- positions ----------------------------------------------------------------------------

	// Reads what a person pasted. The server parses the text and never opens a link.
	function position_input(onposition) {
		const input = el("input", {
			type: "text",
			class: "form-control input-xs",
			placeholder: __("Paste coordinates or a map link"),
			dir: "ltr",
		});
		const read = async () => {
			if (!input.value.trim()) return;
			const position = await call("fov.parse_position", { text: input.value });
			onposition(position);
		};
		input.addEventListener("keydown", (event) => {
			if (event.key !== "Enter") return;
			event.preventDefault();
			read();
		});
		return el("div", { class: "cam-geo-paste" }, input, button(__("Use"), read));
	}

	// The text of a printed page is written by the browser. Nothing leaves this computer.
	function print_html(title, body, { style = "" } = {}) {
		const frame = el("iframe", { class: "cam-geo-print-frame", title });
		document.body.append(frame);
		const page = frame.contentDocument;
		page.open();
		page.write("<!doctype html><html><head><meta charset='utf-8'></head><body></body></html>");
		page.close();
		page.title = title;
		page.documentElement.dir = document.documentElement.dir || "ltr";
		page.head.append(
			el("style", {
				text: `body{font:13px/1.5 sans-serif;margin:12mm}table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:3px 6px;text-align:start}img{max-width:100%}${style}`,
			})
		);
		page.body.append(body);
		const images = [...page.images].map((image) => image.decode().catch(() => {}));
		return Promise.all(images).then(() => {
			frame.contentWindow.addEventListener("afterprint", () => frame.remove());
			frame.contentWindow.focus();
			frame.contentWindow.print();
			return frame;
		});
	}

	install_reference_links();
	if (typeof frappe !== "undefined" && typeof frappe.ready === "function")
		frappe.ready(install_reference_links);
	else if (typeof window.addEventListener === "function")
		window.addEventListener("DOMContentLoaded", install_reference_links, { once: true });

	window.cam_geo = {
		STATUS_COLOR,
		display_value,
		reference_description,
		reference_link,
		reference_form,
		PolygonEditor,
		ViewEditor,
		view_controls,
		lens_dialog,
		position_input,
		describe,
		leaflet,
		coordinates,
		grid_layer,
		tile_config,
		tile_provider,
		local_fallback,
		monitor_tiles,
		add_basemap,
		show_basemap_state,
		print_html,
		el,
		refill,
		button,
		select,
		labelled,
		call,
		download,
		distance_text,
		area_text,
		number,
		round,
	};
})();
