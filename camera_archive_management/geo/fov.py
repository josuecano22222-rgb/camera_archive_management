# ruff: noqa: RUF001 (people type and paste these characters)
"""Camera field-of-view geometry. Plain Python: no Frappe, no network, no required extra package.

Bearings are degrees clockwise from true north, distances are meters on the ground, and geometry is
GeoJSON in WGS84 (longitude first). The JavaScript preview in ``public/js/camera_fov.js`` follows the
same steps; ``test_fov_parity`` keeps the two equal.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from itertools import pairwise

from camera_archive_management.geo.geometry import (
	EARTH_RADIUS_M,
	bearing_degrees,
	haversine_m,
	load_geometry,
)

SHAPES = ("Wedge", "360", "Polygon")
MAX_RANGE_M = 20_000
MAX_POLYGON_VERTICES = 200
ARC_STEP_DEG = 5.0
COMPASS_16 = "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split()

# Active width and height in millimeters of common sensor formats.
SENSORS_MM = {
	'1/4"': (3.60, 2.70),
	'1/3.2"': (4.54, 3.42),
	'1/3"': (4.80, 3.60),
	'1/2.9"': (4.96, 3.72),
	'1/2.8"': (5.57, 3.13),
	'1/2.7"': (5.37, 4.04),
	'1/2.5"': (5.76, 4.29),
	'1/2"': (6.40, 4.80),
	'1/1.8"': (7.18, 5.32),
	'1/1.2"': (10.67, 8.00),
	'2/3"': (8.80, 6.60),
	'1"': (12.80, 9.60),
}
LENS_PRESETS = {"Wide": 90.0, "Standard": 60.0, "Tele": 30.0}
# Pixels per meter of scene width that EN 62676-4 asks for each task.
PIXEL_DENSITY = {"Detect": 25, "Observe": 62.5, "Recognize": 125, "Identify": 250}


def compass_16(bearing: float) -> str:
	return COMPASS_16[int(((bearing % 360) + 11.25) // 22.5) % 16]


def compass_bearing(label: str) -> float | None:
	try:
		return COMPASS_16.index(label.strip().upper()) * 22.5
	except (ValueError, AttributeError):
		return None


def destination(lat: float, lon: float, bearing: float, distance: float) -> tuple[float, float]:
	"""Return (latitude, longitude) at a distance and direction. Longitude is not wrapped."""
	angular = distance / EARTH_RADIUS_M
	theta, phi = math.radians(bearing), math.radians(lat)
	sin_phi = math.sin(phi) * math.cos(angular) + math.cos(phi) * math.sin(angular) * math.cos(theta)
	end_phi = math.asin(max(-1.0, min(1.0, sin_phi)))
	delta = math.atan2(
		math.sin(theta) * math.sin(angular) * math.cos(phi),
		math.cos(angular) - math.sin(phi) * math.sin(end_phi),
	)
	return math.degrees(end_phi), lon + math.degrees(delta)


def visible_sectors(
	bearing: float, width: float, blind: Iterable[tuple[float, float]] = ()
) -> list[tuple[float, float]]:
	"""Return the seen (start, end) angles clockwise, measured from the left edge of the view.

	A blind sector runs clockwise from its start to its end, so 350 to 10 is 20 degrees across north.
	"""
	left = (bearing - width / 2) % 360
	hidden = []
	for start, end in blind:
		length = (end - start) % 360 or 360.0
		offset = (start - left) % 360
		# The same sector can also enter the view from the left edge.
		for begin in (offset, offset - 360):
			low, high = max(0.0, begin), min(width, begin + length)
			if high - low > 1e-9:
				hidden.append((low, high))
	seen, cursor = [], 0.0
	for low, high in sorted(hidden):
		if low - cursor > 1e-9:
			seen.append((cursor, low))
		cursor = max(cursor, high)
	if width - cursor > 1e-9:
		seen.append((cursor, width))
	return seen


def _arc(lat: float, lon: float, start: float, end: float, radius: float) -> list[list[float]]:
	steps = max(1, math.ceil((end - start) / ARC_STEP_DEG - 1e-9))
	points = []
	for index in range(steps + 1):
		point_lat, point_lon = destination(lat, lon, start + (end - start) * index / steps, radius)
		points.append([round(point_lon, 8), round(point_lat, 8)])
	return points


def build_geometry(
	lat: float,
	lon: float,
	*,
	bearing: float,
	width: float,
	view_range: float,
	near_range: float = 0.0,
	blind: Iterable[tuple[float, float]] = (),
) -> dict:
	"""Build the visible ground area of a wedge, or of a full circle when ``width`` is 360."""
	if not 0 <= bearing < 360:
		raise ValueError("Bearing must be from 0 to below 360 degrees")
	if not 0 < width <= 360:
		raise ValueError("Horizontal field of view must be above 0 and at most 360 degrees")
	if not 0 < view_range <= MAX_RANGE_M:
		raise ValueError(f"View range must be above 0 and at most {MAX_RANGE_M} meters")
	if not 0 <= near_range < view_range:
		raise ValueError("Near range must be zero or more and smaller than the view range")
	left = bearing - width / 2
	polygons = []
	for start, end in visible_sectors(bearing, width, blind):
		if end - start >= 360 - 1e-9:
			outer = _arc(lat, lon, 0, 360, view_range)
			outer[-1] = list(outer[0])
			rings = [outer]
			if near_range:
				inner = _arc(lat, lon, 0, 360, near_range)[::-1]
				inner[-1] = list(inner[0])
				rings.append(inner)
		else:
			ring = _arc(lat, lon, left + start, left + end, view_range)
			if near_range:
				ring += _arc(lat, lon, left + start, left + end, near_range)[::-1]
			else:
				ring.append([round(lon, 8), round(lat, 8)])
			ring.append(list(ring[0]))
			rings = [ring]
		polygons.append(rings)
	if not polygons:
		raise ValueError("The blind sectors hide the whole field of view")
	if any(abs(x) > 180 or abs(y) > 90 for rings in polygons for ring in rings for x, y in ring):
		raise ValueError("A field of view cannot cross the 180° meridian or a pole")
	if len(polygons) == 1:
		return {"type": "Polygon", "coordinates": polygons[0]}
	return {"type": "MultiPolygon", "coordinates": polygons}


def polygons_of(geometry: dict) -> list:
	return [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]


def plain_geometry(value) -> dict:
	"""Validate GeoJSON and return it with plain numbers and exactly two values per position."""
	geometry = load_geometry(value)
	polygons = [
		[[[float(p[0]), float(p[1])] for p in ring] for ring in polygon] for polygon in polygons_of(geometry)
	]
	if geometry["type"] == "Polygon":
		return {"type": "Polygon", "coordinates": polygons[0]}
	return {"type": "MultiPolygon", "coordinates": polygons}


def _crosses(a, b, c, d) -> bool:
	def side(p, q, r):
		value = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
		return 0 if abs(value) < 1e-18 else (1 if value > 0 else -1)

	return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def drawn_polygon(value) -> dict:
	"""Validate a polygon that a person drew or imported: one simple outer ring, a modest size."""
	geometry = plain_geometry(value)
	if geometry["type"] != "Polygon" or len(geometry["coordinates"]) != 1:
		raise ValueError("Draw one polygon without holes")
	ring = geometry["coordinates"][0]
	if len(ring) - 1 > MAX_POLYGON_VERTICES:
		raise ValueError(f"A drawn polygon can have at most {MAX_POLYGON_VERTICES} corners")
	edges = list(pairwise(ring))
	for index, (a, b) in enumerate(edges):
		if any(_crosses(a, b, c, d) for c, d in edges[index + 2 :]):
			raise ValueError("The edges of the polygon cross each other")
	if area_m2(geometry) < 0.5:
		raise ValueError("The polygon has no area")
	return geometry


def area_m2(geometry: dict) -> float:
	"""Area on the ground. A local projection keeps a wedge of a few meters exact."""
	total = 0.0
	for polygon in polygons_of(geometry):
		for index, ring in enumerate(polygon):
			lon0, lat0 = ring[0]
			scale = math.radians(1) * EARTH_RADIUS_M
			mean = math.cos(math.radians(sum(p[1] for p in ring) / len(ring)))
			xy = [((p[0] - lon0) * scale * mean, (p[1] - lat0) * scale) for p in ring]
			ring_area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in pairwise(xy))) / 2
			total += ring_area if index == 0 else -ring_area
	return max(0.0, total)


def reach_m(lat: float, lon: float, geometry: dict) -> float:
	"""Distance from the camera to the farthest corner of its view, to skip far cameras quickly."""
	return max(
		haversine_m(lat, lon, point[1], point[0])
		for polygon in polygons_of(geometry)
		for ring in polygon
		for point in ring
	)


def bounds(geometry: dict) -> tuple[float, float, float, float]:
	points = [p for polygon in polygons_of(geometry) for p in polygon[0]]
	return (
		min(p[0] for p in points),
		min(p[1] for p in points),
		max(p[0] for p in points),
		max(p[1] for p in points),
	)


def simplify(geometry: dict, tolerance_deg: float) -> dict:
	"""Drop corners that are not visible at a zoom level (Douglas-Peucker). Display only."""

	def reduce_ring(ring):
		if len(ring) <= 5:
			return ring
		# Split at the farthest corner, because a ring starts and ends at the same place.
		far = max(range(len(ring)), key=lambda i: math.dist(ring[0], ring[i]))
		keep = {0, far, len(ring) - 1}
		stack = [(0, far), (far, len(ring) - 1)]
		while stack:
			first, last = stack.pop()
			(x1, y1), (x2, y2) = ring[first], ring[last]
			length = math.hypot(x2 - x1, y2 - y1)
			best, best_index = 0.0, None
			for index in range(first + 1, last):
				x, y = ring[index]
				distance = (
					abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length
					if length
					else math.hypot(x - x1, y - y1)
				)
				if distance > best:
					best, best_index = distance, index
			if best_index is not None and best > tolerance_deg:
				keep.add(best_index)
				stack += [(first, best_index), (best_index, last)]
		reduced = [ring[index] for index in sorted(keep)]
		return reduced if len(reduced) >= 4 else ring

	polygons = [[reduce_ring(ring) for ring in polygon] for polygon in polygons_of(geometry)]
	if geometry["type"] == "Polygon":
		return {"type": "Polygon", "coordinates": polygons[0]}
	return {"type": "MultiPolygon", "coordinates": polygons}


# --- optics -------------------------------------------------------------------------------------


def optics(
	*,
	sensor: str | None = None,
	focal_length_mm: float | None = None,
	preset: str | None = None,
	resolution_px: int | None = None,
	mount_height_m: float | None = None,
	tilt_deg: float | None = None,
) -> dict:
	"""Estimate a view from lens data. Every result names the formula it came from."""
	notes, vertical = [], None
	if preset:
		if preset not in LENS_PRESETS:
			raise ValueError("Unknown lens preset")
		width = LENS_PRESETS[preset]
		notes.append(f"{preset} preset: {width:g}°")
	else:
		if sensor not in SENSORS_MM:
			raise ValueError("Choose a listed sensor size")
		if not focal_length_mm or not 0.5 <= focal_length_mm <= 1000:
			raise ValueError("Focal length must be from 0.5 to 1000 mm")
		sensor_width, sensor_height = SENSORS_MM[sensor]
		width = math.degrees(2 * math.atan(sensor_width / (2 * focal_length_mm)))
		vertical = math.degrees(2 * math.atan(sensor_height / (2 * focal_length_mm)))
		notes.append(f"2 × atan({sensor_width:g} mm / (2 × {focal_length_mm:g} mm)) = {width:.1f}°")
	result = {
		"horizontal_fov_deg": round(width, 1),
		"vertical_fov_deg": round(vertical, 1) if vertical else None,
		"ranges_m": {},
		"near_range_m": None,
		"far_range_m": None,
		"notes": notes,
	}
	if resolution_px:
		if not 100 <= resolution_px <= 100_000:
			raise ValueError("Horizontal resolution must be from 100 to 100000 pixels")
		for task, density in PIXEL_DENSITY.items():
			distance = resolution_px / (2 * density * math.tan(math.radians(width / 2)))
			result["ranges_m"][task] = round(distance, 1)
		notes.append("Range = pixels / (pixels per meter × 2 × tan(view / 2)), densities of EN 62676-4")
	if mount_height_m and tilt_deg is not None and vertical:
		if not 0 < mount_height_m <= 500:
			raise ValueError("Mount height must be above 0 and at most 500 meters")
		steep, shallow = tilt_deg + vertical / 2, tilt_deg - vertical / 2
		if 0 < steep < 90:
			result["near_range_m"] = round(mount_height_m / math.tan(math.radians(steep)), 1)
		elif steep >= 90:
			result["near_range_m"] = 0.0
		if shallow > 0:
			result["far_range_m"] = round(mount_height_m / math.tan(math.radians(shallow)), 1)
		notes.append("Ground distance = mount height / tan(angle below the horizon)")
	return result


# --- text that people typed ---------------------------------------------------------------------

_NUM = r"(\d{1,5}(?:[.,]\d+)?)"
_WORDS = {
	"north": 0.0,
	"northeast": 45.0,
	"east": 90.0,
	"southeast": 135.0,
	"south": 180.0,
	"southwest": 225.0,
	"west": 270.0,
	"northwest": 315.0,
}
_FACING = r"(?:facing|looking|looks|pointing|points|bearing|direction|heading|azimuth|towards?)"


def _number(text: str) -> float:
	return float(text.replace(",", "."))


def parse_legacy_fov(text: str | None) -> dict:
	"""Read bearing, width and range from an old free text, and only where the meaning is clear.

	"North entrance" names a place, so a compass word counts only after a word such as "facing", or
	directly before an angle ("NE 90°").
	"""
	result: dict[str, float] = {}
	if not text or not isinstance(text, str):
		return result
	low = re.sub(r"\s+", " ", text.strip().lower())
	low = re.sub(r"\b(north|south)[- ](east|west)\b", r"\1\2", low)
	degree = r"\s*(?:°|deg(?:rees?)?\b)"
	names = "|".join(sorted([*_WORDS, *(c.lower() for c in COMPASS_16)], key=len, reverse=True))

	match = re.search(rf"\b{_FACING}\b[ :=]*{_NUM}(?:{degree})?(?!\s*m\b)", low)
	if match and _number(match[1]) < 360:
		result["bearing_deg"] = _number(match[1])
		low = low[: match.start()] + " " + low[match.end() :]
	else:
		match = re.search(rf"\b{_FACING}\b[ :=]*(?:the )?({names})\b", low) or re.search(
			rf"\b({names})\b(?=[ ,:;/]*{_NUM}{degree})", low
		)
		if match:
			name = match[1]
			result["bearing_deg"] = _WORDS.get(name, compass_bearing(name))
			low = low[: match.start()] + " " + low[match.end() :]

	widths = [_number(m[1]) for m in re.finditer(rf"{_NUM}{degree}", low)]
	if not widths:
		widths = [_number(m[1]) for m in re.finditer(rf"\b(?:h?fov|width|angle)[ :=]*{_NUM}", low)]
	if not widths and re.search(r"\b(?:360|panoramic|omnidirectional)\b", low):
		widths = [360.0]
	if len(widths) == 1 and 1 <= widths[0] <= 360:
		result["horizontal_fov_deg"] = widths[0]

	ranges = [
		_number(m[1]) * (1000 if m[2].startswith("k") else 1)
		for m in re.finditer(rf"{_NUM}\s*(km|kilomet(?:er|re)s?|m|mtrs?|met(?:er|re)s?)\b", low)
	]
	if len(ranges) == 1 and 0 < ranges[0] <= MAX_RANGE_M:
		result["view_range_m"] = ranges[0]
	return result


_DMS = re.compile(
	r"""(?P<sign>-)?\s*(?P<d>\d{1,3}(?:\.\d+)?)\s*[°º:d]\s*
	(?:(?P<m>\d{1,2}(?:\.\d+)?)\s*(?:['′’:m]\s*|(?=$|[^\d.°º])))?
	(?:(?P<s>\d{1,2}(?:\.\d+)?)\s*(?:["″”s]|'')?\s*)?""",
	re.IGNORECASE | re.VERBOSE,
)
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")


def _signed_pair(numbers: list[tuple[bool, str]], letters: str) -> tuple[str, str]:
	"""Join two numbers with their hemisphere letters, which come in the same order as the numbers."""
	if letters and len(letters) != 2:
		raise ValueError("Give both hemisphere letters or none, such as 31.9539 N, 35.9106 E")
	values = []
	for (negative, number), letter in zip(numbers, letters or "NE", strict=True):
		if negative and letters:
			raise ValueError("Use either a minus sign or a hemisphere letter")
		values.append((letter, f"-{number}" if negative or letter in "SW" else number))
	if values[0][0] in "EW":
		values.reverse()
	if values[0][0] not in "NS" or values[1][0] not in "EW":
		raise ValueError("Paste one latitude and one longitude")
	return values[0][1], values[1][1]


def parse_coordinates(text: str) -> dict:
	"""Read one position that a person pasted. Returns latitude and longitude as exact texts.

	Accepts decimal pairs, hemisphere letters, degrees-minutes-seconds, ``geo:`` links and map links.
	The text is only read; a link is never opened.
	"""
	if not isinstance(text, str) or not text.strip() or len(text) > 2000:
		raise ValueError("Paste one position")
	text = text.strip().translate(_DIGITS).replace("−", "-")
	pair = r"(-?\d{1,3}(?:\.\d+)?)"
	kind = "decimal"
	lat = lon = None

	for pattern, name in (
		# The pin of a place link comes before the center of the view after "@".
		(rf"!3d{pair}!4d{pair}", "map link"),
		(rf"[?&](?:q|query|ll|mlat|destination|center)=(?:loc:)?{pair}(?:,|%2C|&mlon=){pair}", "map link"),
		(rf"@{pair},{pair}", "map link"),
		(rf"#map=\d+(?:\.\d+)?/{pair}/{pair}", "map link"),
		(rf"^geo:{pair},{pair}", "geo link"),
	):
		if match := re.search(pattern, text, re.IGNORECASE):
			lat, lon, kind = match[1], match[2], name
			break
	if lat is None and re.match(r"https?://", text, re.IGNORECASE):
		raise ValueError("This link holds no coordinates. Copy the coordinates themselves")

	if lat is None:
		example = "Paste one latitude and one longitude, such as 31.9539, 35.9106"
		text = re.sub(
			r"\b(?:lat(?:itude)?|lon(?:g(?:itude)?)?|lng)\b\s*[:=]?", " ", text, flags=re.IGNORECASE
		)
		letters = "".join(re.findall(r"(?<![A-Za-z])[NSEW](?![A-Za-z])", text, re.IGNORECASE)).upper()
		text = re.sub(r"(?<![A-Za-z])[NSEW](?![A-Za-z])", " ", text, flags=re.IGNORECASE)
		if re.search(r"[°º:′″]|\d\s*d\s*\d", text, re.IGNORECASE):
			numbers = []
			for match in _DMS.finditer(text):
				minutes, seconds = float(match["m"] or 0), float(match["s"] or 0)
				if minutes >= 60 or seconds >= 60:
					raise ValueError("Minutes and seconds must be below 60")
				value = float(match["d"]) + minutes / 60 + seconds / 3600
				numbers.append((bool(match["sign"]), f"{value:.8f}".rstrip("0").rstrip(".")))
			rest = _DMS.sub("", text)
			kind = "degrees, minutes, seconds"
		else:
			pattern = r"(?<![\d.])([+-]?)(\d{1,3}(?:\.\d+)?)(?![\d.])"
			numbers = [(sign == "-", number) for sign, number in re.findall(pattern, text)]
			rest = re.sub(pattern, "", text)
		if len(numbers) != 2 or rest.strip(" ,;()[]/\t\r\n"):
			raise ValueError(example)
		lat, lon = _signed_pair(numbers, letters)

	if not -90 <= float(lat) <= 90:
		raise ValueError("Latitude must be between -90 and 90")
	if not -180 <= float(lon) <= 180:
		raise ValueError("Longitude must be between -180 and 180")
	return {"latitude": lat, "longitude": lon, "format": kind}


# --- coverage on a grid -------------------------------------------------------------------------


def _row_spans(geometry: dict, y: float) -> list[tuple[float, float]]:
	"""Where a horizontal line is inside the geometry. The parts of a view never overlap."""
	xs = []
	for polygon in polygons_of(geometry):
		for ring in polygon:
			for (x1, y1), (x2, y2) in pairwise(ring):
				if (y1 <= y < y2) or (y2 <= y < y1):
					xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
	xs.sort()
	return list(zip(xs[::2], xs[1::2], strict=False))


def coverage_grid(area: dict, views: list[tuple[str, dict]], *, target_cells: int = 20_000) -> dict:
	"""Estimate how much of an area the views see, by testing the center of equal grid cells.

	``cell_m`` tells how fine the grid was. The result holds shares, overlap and the cells that no
	view reaches, joined to rows.
	"""
	west, south, east, north = bounds(area)
	mean = max(0.01, math.cos(math.radians((south + north) / 2)))
	scale = math.radians(1) * EARTH_RADIUS_M
	width_m, height_m = (east - west) * scale * mean, (north - south) * scale
	if width_m <= 0 or height_m <= 0:
		raise ValueError("The area has no size")
	# The area can fill a small part of its box, so size the cells by the area itself.
	cell_m = max(0.25, math.sqrt(max(area_m2(area), 1.0) / target_cells))
	cell_m = max(cell_m, max(width_m, height_m) / 1000)
	columns, rows = max(1, math.ceil(width_m / cell_m)), max(1, math.ceil(height_m / cell_m))
	step_x, step_y = (east - west) / columns, (north - south) / rows
	boxes = [(name, geometry, bounds(geometry)) for name, geometry in views]
	total = covered = overlap = 0
	per_view = dict.fromkeys((name for name, _geometry in views), 0)
	alone = dict.fromkeys(per_view, 0)
	gaps = []

	def cells(low: float, high: float) -> range:
		first = math.ceil((low - west) / step_x - 0.5)
		last = math.floor((high - west) / step_x - 0.5)
		return range(max(0, first), min(columns - 1, last) + 1)

	for row in range(rows):
		y = south + (row + 0.5) * step_y
		inside = bytearray(columns)
		for low, high in _row_spans(area, y):
			for column in cells(low, high):
				inside[column] = 1
		if not any(inside):
			continue
		counts = [0] * columns
		only = [None] * columns
		for name, geometry, (_w, low_y, _e, high_y) in boxes:
			if not low_y <= y <= high_y:
				continue
			for low, high in _row_spans(geometry, y):
				for column in cells(low, high):
					if inside[column]:
						counts[column] += 1
						only[column] = name
						per_view[name] += 1
		start = None
		for column in range(columns + 1):
			hole = column < columns and inside[column] and not counts[column]
			if hole and start is None:
				start = column
			elif not hole and start is not None:
				gaps.append((row, start, column))
				start = None
			if column < columns and inside[column]:
				total += 1
				covered += counts[column] > 0
				overlap += counts[column] > 1
				if counts[column] == 1:
					alone[only[column]] += 1

	size = area_m2(area)
	share = (lambda count: count / total) if total else (lambda count: 0.0)
	# Join equal runs of neighboring rows, so the map draws few shapes.
	joined, open_runs = [], {}
	for row, start, end in gaps:
		run = open_runs.get((start, end))
		if run and run[1] == row:
			run[1] = row + 1
		else:
			run = [row, row + 1, start, end]
			open_runs[(start, end)] = run
			joined.append(run)
	boxes_out = [
		[
			round(west + start * step_x, 8),
			round(south + first * step_y, 8),
			round(west + end * step_x, 8),
			round(south + last * step_y, 8),
		]
		for first, last, start, end in sorted(
			joined, key=lambda run: (run[1] - run[0]) * (run[3] - run[2]), reverse=True
		)
	]
	return {
		"cells": total,
		"cell_m": round(cell_m, 2),
		"area_m2": round(size, 1),
		"covered_pct": round(100 * share(covered), 1),
		"overlap_pct": round(100 * share(overlap), 1),
		"covered_m2": round(size * share(covered), 1),
		"uncovered_m2": round(size * (1 - share(covered)), 1) if total else round(size, 1),
		"views": {
			name: {
				"covered_pct": round(100 * share(count), 1),
				"only_pct": round(100 * share(alone[name]), 1),
			}
			for name, count in per_view.items()
		},
		"gaps": boxes_out,
	}


def distance_and_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
	return haversine_m(lat1, lon1, lat2, lon2), bearing_degrees(lat1, lon1, lat2, lon2) % 360


def angle_between(first: float, second: float) -> float:
	return abs((first - second + 180) % 360 - 180)


def rank_view(
	lat: float,
	lon: float,
	camera: dict,
	*,
	distance: float,
	bearing: float,
) -> tuple[float, list[dict]]:
	"""Score how good one camera sees a point that is inside its view, with the parts of the score.

	Closer, nearer to the center of the picture, active and recently verified is better.
	"""
	reach = max(camera.get("reach") or 0, distance, 1.0)
	parts = [
		{"factor": "distance", "points": round(45 * (1 - distance / reach), 1), "value": round(distance, 1)}
	]
	if camera.get("shape") == "Wedge" and camera.get("width"):
		off = angle_between(bearing, camera["bearing"])
		parts.append(
			{
				"factor": "off_center",
				"points": round(25 * max(0.0, 1 - off / max(camera["width"] / 2, 1)), 1),
				"value": round(off, 1),
			}
		)
	else:
		parts.append({"factor": "all_around", "points": 12.5, "value": None})
	parts.append(
		{
			"factor": "status",
			"points": 15 if camera.get("status") == "Active" else 0,
			"value": camera.get("status"),
		}
	)
	trust = {"High": 10, "Medium": 6, "Low": 2}.get(camera.get("confidence") or "", 0)
	parts.append({"factor": "confidence", "points": trust, "value": camera.get("confidence") or None})
	parts.append(
		{
			"factor": "verified",
			"points": 5 if camera.get("verified") else 0,
			"value": camera.get("verified") or None,
		}
	)
	return round(sum(part["points"] for part in parts), 1), parts
