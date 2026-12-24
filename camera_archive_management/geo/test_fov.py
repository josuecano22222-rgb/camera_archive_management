# ruff: noqa: RUF001 (people type and paste these characters)
from __future__ import annotations

import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path

from camera_archive_management.geo import fov
from camera_archive_management.geo.geometry import point_in_geometry

LAT, LON = 31.9539, 35.9106
JS = Path(__file__).parents[1] / "public" / "js" / "camera_fov.js"


def sees(geometry: dict, bearing: float, distance: float) -> bool:
	lat, lon = fov.destination(LAT, LON, bearing, distance)
	return point_in_geometry(lon, lat, geometry)


def view(**values) -> dict:
	return fov.build_geometry(LAT, LON, **{"bearing": 0, "width": 90, "view_range": 100, **values})


def box(size_m: float, x: float = 0, y: float = 0) -> dict:
	"""A square with its south-west corner x and y meters from the test point."""

	def corner(east: float, north: float) -> list[float]:
		lat, _lon = fov.destination(LAT, LON, 0, north)
		_lat, lon = fov.destination(LAT, LON, 90, east)
		return [lon, lat]

	ring = [corner(x, y), corner(x + size_m, y), corner(x + size_m, y + size_m), corner(x, y + size_m)]
	return {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}


class TestWedge(unittest.TestCase):
	def test_it_covers_the_angle_and_the_range_and_nothing_else(self):
		geometry = view(bearing=90, width=60, near_range=10)
		for bearing, distance, expected in (
			(90, 50, True),
			(61, 50, True),
			(59, 50, False),
			(119, 99, True),
			(121, 99, False),
			(90, 9, False),
			(90, 101, False),
			(270, 50, False),
		):
			with self.subTest(bearing=bearing, distance=distance):
				self.assertEqual(sees(geometry, bearing, distance), expected)

	def test_a_view_across_north_is_one_piece(self):
		geometry = view(bearing=5, width=40)
		self.assertEqual(geometry["type"], "Polygon")
		self.assertTrue(sees(geometry, 350, 50))
		self.assertTrue(sees(geometry, 24, 50))
		self.assertFalse(sees(geometry, 340, 50))

	def test_a_full_circle_has_a_hole_for_the_near_range(self):
		geometry = view(width=360, near_range=20)
		self.assertEqual(len(geometry["coordinates"]), 2)
		self.assertTrue(all(sees(geometry, bearing, 50) for bearing in range(0, 360, 15)))
		self.assertFalse(sees(geometry, 123, 10))

	def test_blind_sectors_cut_the_view(self):
		geometry = view(width=360, blind=[(350, 10), (170, 190)])
		self.assertEqual(geometry["type"], "MultiPolygon")
		self.assertFalse(sees(geometry, 0, 50))
		self.assertFalse(sees(geometry, 180, 50))
		self.assertTrue(sees(geometry, 90, 50))
		self.assertTrue(sees(geometry, 270, 50))

	def test_a_blind_sector_outside_the_view_changes_nothing(self):
		self.assertEqual(view(blind=[(180, 200)]), view())

	def test_overlapping_blind_sectors_count_once(self):
		self.assertEqual(fov.visible_sectors(90, 90, [(80, 95), (90, 100)]), [(0.0, 35.0), (55.0, 90)])

	def test_a_view_that_sees_nothing_is_refused(self):
		with self.assertRaises(ValueError):
			view(blind=[(300, 60)])

	def test_impossible_values_are_refused(self):
		for values in (
			{"bearing": 360},
			{"bearing": -1},
			{"width": 0},
			{"width": 361},
			{"view_range": 0},
			{"view_range": 20_001},
			{"near_range": 100},
			{"near_range": -1},
		):
			with self.subTest(values), self.assertRaises(ValueError):
				view(**values)

	def test_the_date_line_is_refused_and_not_drawn_wrong(self):
		with self.assertRaises(ValueError):
			fov.build_geometry(-17, 179.9999, bearing=90, width=60, view_range=500)

	def test_the_area_of_a_quarter_circle(self):
		self.assertAlmostEqual(fov.area_m2(view()) / (math.pi * 100**2 / 4), 1, delta=0.005)
		self.assertAlmostEqual(fov.reach_m(LAT, LON, view()), 100, delta=0.1)


class TestDrawnPolygon(unittest.TestCase):
	def test_a_simple_polygon_is_kept(self):
		self.assertEqual(fov.drawn_polygon(json.dumps(box(30)))["type"], "Polygon")

	def test_crossing_edges_holes_and_slivers_are_refused(self):
		a, b, c, d, _a = box(30)["coordinates"][0]
		for rings in (
			[[a, c, b, d, a]],
			[*box(30)["coordinates"], *box(5, 5, 5)["coordinates"]],
			[[a, b, a, a]],
		):
			with self.subTest(rings), self.assertRaises(ValueError):
				fov.drawn_polygon({"type": "Polygon", "coordinates": rings})

	def test_simplify_keeps_the_shape(self):
		geometry = view(width=360)
		reduced = fov.simplify(geometry, 0.00002)
		self.assertLess(len(reduced["coordinates"][0]), len(geometry["coordinates"][0]))
		self.assertAlmostEqual(fov.area_m2(reduced) / fov.area_m2(geometry), 1, delta=0.1)
		self.assertEqual(reduced["coordinates"][0][0], reduced["coordinates"][0][-1])


class TestLegacyText(unittest.TestCase):
	def test_clear_texts_are_read(self):
		for text, expected in (
			("NE 90° 30m", (45, 90, 30)),
			("Facing north, 60 deg, 25 meters", (0, 60, 25)),
			("Bearing 45, FOV 90, range 30 m", (45, 90, 30)),
			("bearing: 200°, 1.2 km", (200, None, 1200)),
			("looking south-west 40 metres", (225, None, 40)),
			("360", (None, 360, None)),
			("360° 15 m", (None, 360, 15)),
			("90,5 degrees", (None, 90.5, None)),
		):
			with self.subTest(text):
				result = fov.parse_legacy_fov(text)
				keys = ("bearing_deg", "horizontal_fov_deg", "view_range_m")
				self.assertEqual(tuple(result.get(key) for key in keys), expected)

	def test_places_and_unclear_texts_are_not_guessed(self):
		for text in (
			"North entrance",
			"West quay approach",
			"Gate 3",
			"90°/120°",
			"",
			None,
			"East gate, building 12",
		):
			with self.subTest(text):
				self.assertEqual(fov.parse_legacy_fov(text), {})


class TestCoordinates(unittest.TestCase):
	def test_formats_that_people_paste(self):
		for text, expected in (
			("31.9539, 35.9106", ("31.9539", "35.9106")),
			("31.953912345678 35.910612345678", ("31.953912345678", "35.910612345678")),
			("(31.9539; 35.9106)", ("31.9539", "35.9106")),
			("lat: 31.9 lon: 35.9", ("31.9", "35.9")),
			("31.9539 N 35.9106 E", ("31.9539", "35.9106")),
			("N31.9539 E35.9106", ("31.9539", "35.9106")),
			("35.9106E, 31.9539N", ("31.9539", "35.9106")),
			("S 33.5 W 70.1", ("-33.5", "-70.1")),
			("33.5 S 70.1 W", ("-33.5", "-70.1")),
			("-33.5, -70.1", ("-33.5", "-70.1")),
			("31°57'14.4\"N 35°54'36\"E", ("31.954", "35.91")),
			("N 31° 57' 14.4\" E 35° 54' 36\"", ("31.954", "35.91")),
			("S 33° 27' 0\" W 70° 40' 12\"", ("-33.45", "-70.67")),
			("-33° 27' 0\", -70° 40' 12\"", ("-33.45", "-70.67")),
			("31° 30' N, 35° 45' E", ("31.5", "35.75")),
			("31.5° N, 35.75° E", ("31.5", "35.75")),
			("31:30:00N 35:45:00E", ("31.5", "35.75")),
			("https://www.google.com/maps/@31.95,35.91,17z", ("31.95", "35.91")),
			("https://www.google.com/maps/place/X/@1,2,17z/data=!3m1!3d31.95!4d35.91", ("31.95", "35.91")),
			("https://maps.google.com/?q=31.9,-35.9", ("31.9", "-35.9")),
			("https://www.openstreetmap.org/#map=18/31.95/35.91", ("31.95", "35.91")),
			("geo:1.5,2.5?z=3", ("1.5", "2.5")),
			("٣١٫٩٥ ٣٥٫٩١", ("31.95", "35.91")),
		):
			with self.subTest(text):
				result = fov.parse_coordinates(text)
				self.assertEqual((result["latitude"], result["longitude"]), expected)

	def test_unclear_texts_are_refused(self):
		for text in (
			"",
			"12",
			"31.9 35.9 44",
			"91, 0",
			"0, 181",
			"31.9 N, 35.9",
			"31.9 N, 35.9 S",
			"-31.9 N, 35.9 E",
			"31°70'0\"N 35°0'0\"E",
			"Gate 31.9, 35.9",
			"https://goo.gl/maps/abc",
			"x" * 3000,
		):
			with self.subTest(text[:30]), self.assertRaises(ValueError):
				fov.parse_coordinates(text)


class TestOptics(unittest.TestCase):
	def test_lens_formula(self):
		result = fov.optics(sensor='1/3"', focal_length_mm=2.8, resolution_px=1920)
		self.assertAlmostEqual(result["horizontal_fov_deg"], 81.2, delta=0.1)
		# 250 pixels per meter over a scene of 2 d tan(40.6°) meters.
		self.assertAlmostEqual(
			result["ranges_m"]["Identify"], 1920 / (250 * 2 * math.tan(math.radians(40.6))), 1
		)
		self.assertGreater(result["ranges_m"]["Detect"], result["ranges_m"]["Recognize"])

	def test_presets_and_the_ground_distance(self):
		self.assertEqual(fov.optics(preset="Tele")["horizontal_fov_deg"], 30)
		result = fov.optics(sensor='1/3"', focal_length_mm=4, mount_height_m=4, tilt_deg=45)
		self.assertLess(result["near_range_m"], 4)
		self.assertGreater(result["far_range_m"], 4)

	def test_impossible_values(self):
		for values in (
			{},
			{"preset": "Fish"},
			{"sensor": '1/3"'},
			{"sensor": '1/3"', "focal_length_mm": 0.1},
		):
			with self.subTest(values), self.assertRaises(ValueError):
				fov.optics(**values)


class TestCoverageGrid(unittest.TestCase):
	def test_half_and_double_coverage(self):
		area = box(100)
		left = box(50)["coordinates"][0]
		tall = {
			"type": "Polygon",
			"coordinates": [[left[0], left[1], [left[1][0], area["coordinates"][0][2][1]]]],
		}
		tall["coordinates"][0] += [[left[0][0], area["coordinates"][0][2][1]], left[0]]
		once = fov.coverage_grid(area, [("a", tall)])
		self.assertAlmostEqual(once["covered_pct"], 50, delta=1)
		self.assertEqual(once["overlap_pct"], 0)
		self.assertEqual(once["views"]["a"]["only_pct"], once["covered_pct"])
		self.assertEqual(len(once["gaps"]), 1)
		twice = fov.coverage_grid(area, [("a", tall), ("b", tall)])
		self.assertEqual(twice["overlap_pct"], twice["covered_pct"])
		self.assertEqual(twice["views"]["a"]["only_pct"], 0)

	def test_no_view_and_a_view_outside_leave_the_whole_area_open(self):
		for views in ([], [("far", box(10, 5000, 5000))]):
			result = fov.coverage_grid(box(100), views)
			self.assertEqual(result["covered_pct"], 0)
			self.assertAlmostEqual(result["uncovered_m2"], 10_000, delta=60)

	def test_holes_and_blind_parts_are_not_counted(self):
		ring = view(width=360, near_range=50)
		result = fov.coverage_grid(box(20, -10, -10), [("a", ring)])
		self.assertEqual(result["covered_pct"], 0)

	def test_the_share_matches_the_area_of_a_circle(self):
		result = fov.coverage_grid(box(400, -200, -200), [("a", view(width=360))])
		self.assertAlmostEqual(result["covered_m2"], math.pi * 100**2, delta=400)


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to compare the preview with the server")
class TestFovParity(unittest.TestCase):
	def test_the_browser_preview_draws_what_the_server_stores(self):
		cases = [
			{"bearing": 0, "width": 90, "view_range": 100, "near_range": 0, "blind": []},
			{"bearing": 350, "width": 63.7, "view_range": 41.5, "near_range": 3, "blind": [[340, 345]]},
			{"bearing": 0, "width": 360, "view_range": 25, "near_range": 2, "blind": []},
			{
				"bearing": 200,
				"width": 360,
				"view_range": 25,
				"near_range": 0,
				"blind": [[350, 10], [90, 100]],
			},
			{"bearing": 12.5, "width": 180, "view_range": 5000, "near_range": 0, "blind": [[0, 1]]},
		]
		script = (
			"globalThis.window=globalThis;globalThis.__=(t)=>t;"
			"require(process.argv[1]);const cases=JSON.parse(process.argv[2]);"
			f"console.log(JSON.stringify(cases.map((c)=>cam_fov.build_geometry({LAT},{LON},c))));"
		)
		output = subprocess.run(
			["node", "-e", script, str(JS), json.dumps(cases)], check=True, capture_output=True, text=True
		).stdout
		for case, drawn in zip(cases, json.loads(output), strict=True):
			with self.subTest(case):
				stored = fov.build_geometry(LAT, LON, **case)
				self.assertEqual(stored["type"], drawn["type"])
				flat = [p for polygon in fov.polygons_of(stored) for ring in polygon for p in ring]
				seen = [p for polygon in fov.polygons_of(drawn) for ring in polygon for p in ring]
				self.assertEqual(len(flat), len(seen))
				for (x1, y1), (x2, y2) in zip(flat, seen, strict=True):
					self.assertAlmostEqual(x1, x2, delta=2e-8)
					self.assertAlmostEqual(y1, y2, delta=2e-8)


if __name__ == "__main__":
	unittest.main()
