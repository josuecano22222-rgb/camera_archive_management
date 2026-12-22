from __future__ import annotations

import json
import math
import random
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from camera_archive_management.geo.coordinates import (
	normalize_frappe_geolocation,
	parse_coordinate,
	point_feature_collection,
	point_from_geojson,
	validate_pair,
)
from camera_archive_management.geo.geometry import (
	bearing_degrees,
	compass_8,
	dumps_geojson,
	geometry_bounds,
	haversine_m,
	label_point,
	point_in_geometry,
)


class TestCoordinates(unittest.TestCase):
	def test_wgs84_limits_and_blank_pair(self):
		self.assertEqual(validate_pair("90", "180"), (90, 180))
		self.assertEqual(validate_pair("", None), (None, None))
		for latitude, longitude in ((90.01, 0), (0, -180.01), (True, 0), ("1e2", 0), (10, None)):
			with self.subTest(latitude=latitude, longitude=longitude), self.assertRaises(ValueError):
				validate_pair(latitude, longitude)

	def test_decimal_separator_and_geojson_point(self):
		self.assertEqual(parse_coordinate("٥٢٫٣٧", 90), Decimal("52.37"))  # noqa: RUF001
		self.assertEqual(
			point_from_geojson('{"type":"Point","coordinates":[4.9,52.3]}'),
			(Decimal("52.3"), Decimal("4.9")),
		)

	def test_feature_collection_anchor_and_frappe_safe_point_properties(self):
		raw = (
			'{"type":"FeatureCollection","features":[{"type":"Feature",'
			'"properties":{},"geometry":{"type":"Point","coordinates":'
			"[4.90000000000000000001,52.30000000000000000002]}}]}"
		)
		self.assertEqual(
			point_from_geojson(raw),
			(Decimal("52.30000000000000000002"), Decimal("4.90000000000000000001")),
		)
		normalized = normalize_frappe_geolocation('{"type":"Point","coordinates":[4.9,52.3]}')
		self.assertIn('"type":"FeatureCollection"', normalized)
		self.assertIn('"point_type":"marker"', normalized)
		self.assertEqual(
			point_feature_collection("52.30000000000000000002", "4.90000000000000000001"),
			'{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"point_type":"marker"},'
			'"geometry":{"type":"Point","coordinates":[4.90000000000000000001,52.30000000000000000002]}}]}',
		)


class TestGeometry(unittest.TestCase):
	def setUp(self):
		self.polygon = {
			"type": "Polygon",
			"coordinates": [
				[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]],
				[[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]],
			],
		}

	def test_bounds_and_polygon_hole(self):
		self.assertEqual(geometry_bounds(self.polygon), (0, 0, 10, 10))
		self.assertTrue(point_in_geometry(2, 2, self.polygon))
		self.assertFalse(point_in_geometry(5, 5, self.polygon))
		self.assertTrue(point_in_geometry(0, 3, self.polygon))

	def test_multipolygon_distance_and_bearing(self):
		geometry = {
			"type": "MultiPolygon",
			"coordinates": [
				self.polygon["coordinates"][:1],
				[[[20, 20], [21, 20], [21, 21], [20, 21], [20, 20]]],
			],
		}
		self.assertTrue(point_in_geometry(20.5, 20.5, geometry))
		self.assertGreater(haversine_m(52.0, 4.0, 52.0, 4.01), 600)
		self.assertEqual(compass_8(bearing_degrees(0, 0, 1, 0)), "N")

	def test_shapely_and_python_agree(self):
		random.seed(1)
		outer = [
			[round(10 * math.cos(angle) * (1 + 0.3 * math.sin(5 * angle)), 6), round(10 * math.sin(angle), 6)]
			for angle in (2 * math.pi * step / 200 for step in range(200))
		]
		hole = [[-2, -2], [2, -2], [2, 2], [-2, 2], [-2, -2]]
		shape = {"type": "Polygon", "coordinates": [[*outer, outer[0]], hole]}
		points = [(random.uniform(-14, 14), random.uniform(-11, 11)) for _number in range(500)]
		first = [point_in_geometry(lon, lat, shape) for lon, lat in points]
		with patch.dict(sys.modules, {"shapely": None, "shapely.geometry": None}):
			second = [point_in_geometry(lon, lat, shape) for lon, lat in points]
		self.assertEqual(first, second)
		self.assertTrue(100 < sum(first) < 400)

	def test_rejects_out_of_range_geometry(self):
		with self.assertRaises(ValueError):
			geometry_bounds({"type": "Polygon", "coordinates": [[[181, 0], [181, 1], [180, 1], [181, 0]]]})

	def test_geojson_decimal_precision_is_not_rounded(self):
		raw = (
			'{"type":"Polygon","coordinates":[[['
			"4.90000000000000000000000000000000000001,52.30000000000000000000000000000000000002],"
			"[4.91,52.30],[4.92,52.31],"
			"[4.90000000000000000000000000000000000001,52.30000000000000000000000000000000000002]]]}"
		)
		saved = dumps_geojson(raw)
		self.assertIn("4.90000000000000000000000000000000000001", saved)
		self.assertIn("52.30000000000000000000000000000000000002", saved)

	def test_label_point_is_inside_convex_concave_holed_and_multi_polygons(self):
		square = {"type": "Polygon", "coordinates": [[[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]]}
		self.assertEqual(label_point(square), (2.0, 2.0))
		clockwise = {"type": "Polygon", "coordinates": [[[0, 0], [0, 4], [4, 4], [4, 0], [0, 0]]]}
		self.assertEqual(label_point(clockwise), (2.0, 2.0))
		u_shape = {
			"type": "Polygon",
			"coordinates": [[[0, 0], [10, 0], [10, 10], [8, 10], [8, 2], [2, 2], [2, 10], [0, 10], [0, 0]]],
		}
		donut = {
			"type": "Polygon",
			"coordinates": [
				[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]],
				[[3, 3], [7, 3], [7, 7], [3, 7], [3, 3]],
			],
		}
		for shape in (u_shape, donut):
			lat, lon = label_point(shape)
			self.assertTrue(point_in_geometry(lon, lat, shape), (shape, lat, lon))
		multi = {
			"type": "MultiPolygon",
			"coordinates": [
				[[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
				[[[20, 20], [30, 20], [30, 30], [20, 30], [20, 20]]],
			],
		}
		self.assertEqual(label_point(multi), (25.0, 25.0), "largest polygon carries the label")

	def test_label_point_lies_inside_every_bundled_country(self):
		path = Path(__file__).resolve().parents[1] / "data" / "natural_earth_admin0_countries.geojson"
		features = json.loads(path.read_text(encoding="utf-8"))["features"]
		self.assertEqual(len(features), 177)
		outside = []
		for feature in features:
			lat, lon = label_point(feature["geometry"])
			if not point_in_geometry(lon, lat, feature["geometry"]):
				outside.append(feature["properties"]["boundary_code"])
		self.assertEqual(outside, [])


if __name__ == "__main__":
	unittest.main()
