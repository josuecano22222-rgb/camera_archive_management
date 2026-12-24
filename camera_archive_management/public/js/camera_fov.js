// Field-of-view geometry for previews. geo/fov.py on the server builds what is stored; both follow
// the same steps, and geo/test_fov.py compares them.
(function () {
	const EARTH_RADIUS_M = 6371008.8;
	const ARC_STEP_DEG = 5;
	const MAX_RANGE_M = 20000;
	const COMPASS = "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split(" ");
	const rad = (value) => (value * Math.PI) / 180;
	const deg = (value) => (value * 180) / Math.PI;
	const mod = (value) => ((value % 360) + 360) % 360;
	const round8 = (value) => Math.round(value * 1e8) / 1e8;

	function destination(lat, lon, bearing, distance) {
		const angular = distance / EARTH_RADIUS_M;
		const theta = rad(bearing);
		const phi = rad(lat);
		const sinEnd =
			Math.sin(phi) * Math.cos(angular) +
			Math.cos(phi) * Math.sin(angular) * Math.cos(theta);
		const endPhi = Math.asin(Math.max(-1, Math.min(1, sinEnd)));
		const delta = Math.atan2(
			Math.sin(theta) * Math.sin(angular) * Math.cos(phi),
			Math.cos(angular) - Math.sin(phi) * Math.sin(endPhi)
		);
		return [deg(endPhi), lon + deg(delta)];
	}

	function distanceAndBearing(lat1, lon1, lat2, lon2) {
		const p1 = rad(lat1);
		const p2 = rad(lat2);
		const dLat = p2 - p1;
		const dLon = rad(lon2 - lon1);
		const h = Math.sin(dLat / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dLon / 2) ** 2;
		const bearing = Math.atan2(
			Math.sin(dLon) * Math.cos(p2),
			Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dLon)
		);
		return [2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(h))), mod(deg(bearing))];
	}

	function visibleSectors(bearing, width, blind) {
		const left = mod(bearing - width / 2);
		const hidden = [];
		(blind || []).forEach(([start, end]) => {
			const length = mod(end - start) || 360;
			const offset = mod(start - left);
			[offset, offset - 360].forEach((begin) => {
				const low = Math.max(0, begin);
				const high = Math.min(width, begin + length);
				if (high - low > 1e-9) hidden.push([low, high]);
			});
		});
		hidden.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
		const seen = [];
		let cursor = 0;
		hidden.forEach(([low, high]) => {
			if (low - cursor > 1e-9) seen.push([cursor, low]);
			cursor = Math.max(cursor, high);
		});
		if (width - cursor > 1e-9) seen.push([cursor, width]);
		return seen;
	}

	function arc(lat, lon, start, end, radius) {
		const steps = Math.max(1, Math.ceil((end - start) / ARC_STEP_DEG - 1e-9));
		const points = [];
		for (let index = 0; index <= steps; index += 1) {
			const point = destination(lat, lon, start + ((end - start) * index) / steps, radius);
			points.push([round8(point[1]), round8(point[0])]);
		}
		return points;
	}

	function close(ring) {
		ring[ring.length - 1] = [...ring[0]];
		return ring;
	}

	// Returns GeoJSON, or null while the numbers do not describe a view yet.
	function build_geometry(lat, lon, options) {
		const bearing = Number(options.bearing) || 0;
		const width = Number(options.width) || 0;
		const range = Number(options.view_range) || 0;
		const near = Number(options.near_range) || 0;
		if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
		if (width <= 0 || width > 360 || range <= 0 || range > MAX_RANGE_M) return null;
		if (near < 0 || near >= range) return null;
		const left = bearing - width / 2;
		const polygons = visibleSectors(bearing, width, options.blind).map(([start, end]) => {
			if (end - start >= 360 - 1e-9) {
				const rings = [close(arc(lat, lon, 0, 360, range))];
				if (near) rings.push(close(arc(lat, lon, 0, 360, near).reverse()));
				return rings;
			}
			const ring = arc(lat, lon, left + start, left + end, range);
			if (near) ring.push(...arc(lat, lon, left + start, left + end, near).reverse());
			else ring.push([round8(lon), round8(lat)]);
			ring.push([...ring[0]]);
			return [ring];
		});
		if (!polygons.length) return null;
		return polygons.length === 1
			? { type: "Polygon", coordinates: polygons[0] }
			: { type: "MultiPolygon", coordinates: polygons };
	}

	// The view of a Camera document or of the editor's values, which use the same field names.
	function from_values(values) {
		if (values.fov_shape === "Polygon") {
			try {
				const geometry = values.fov_geometry;
				return typeof geometry === "string" ? JSON.parse(geometry || "null") : geometry;
			} catch (_error) {
				return null;
			}
		}
		return build_geometry(
			Number.parseFloat(values.latitude),
			Number.parseFloat(values.longitude),
			{
				bearing: values.fov_shape === "360" ? 0 : mod(Number(values.bearing_deg) || 0),
				width: values.fov_shape === "360" ? 360 : values.horizontal_fov_deg,
				view_range: values.view_range_m,
				near_range: values.near_range_m,
				blind: (values.blind_sectors || []).map((row) => [
					mod(Number(row.start_bearing) || 0),
					mod(Number(row.end_bearing) || 0),
				]),
			}
		);
	}

	function lat_lngs(geometry) {
		const polygons =
			geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
		return polygons.map((rings) => rings.map((ring) => ring.map(([x, y]) => [y, x])));
	}

	const api = {
		MAX_RANGE_M,
		build_geometry,
		from_values,
		lat_lngs,
		destination,
		distance_and_bearing: distanceAndBearing,
		compass: (bearing) => COMPASS[Math.floor((mod(bearing) + 11.25) / 22.5) % 16],
		mod,
	};
	window.cam_fov = api;
})();
