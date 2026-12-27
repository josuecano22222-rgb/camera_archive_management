"""Natural Earth adapter tests: Siraj owns the source; Camera owns presentation."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from camera_archive_management.geo import natural_earth as ne
from camera_archive_management.geo import siraj
from camera_archive_management.geo.geometry import geodesic_area_m2


class TestNaturalEarthCatalog(unittest.TestCase):
	def setUp(self):
		self.catalog = SimpleNamespace(
			SOURCE_REPO="example/natural-earth",
			DATA_VERSION="fixture",
			SOURCE_REF="fixture",
			get_layer=lambda name: {"file": name},
		)
		self.vector = Mock()
		self.vector.available_layers.return_value = [
			{
				"name": "ne_110m_admin_0_countries.geojson",
				"scale": "110m",
				"category": "cultural",
				"kind": "countries",
				"sha256": "abc",
			},
			{
				"name": "ne_110m_land.geojson",
				"scale": "110m",
				"category": "physical",
				"kind": "land",
				"sha256": "def",
			},
			{
				"name": "ne_50m_admin_0_countries.geojson",
				"scale": "50m",
				"category": "cultural",
				"kind": "countries",
				"sha256": "ghi",
			},
			{
				"name": "ne_10m_airports.geojson",
				"scale": "10m",
				"category": "cultural",
				"kind": "airports",
				"sha256": "jkl",
			},
			{
				"name": "ne_110m_extra.geojson",
				"scale": "110m",
				"category": "physical",
				"kind": "rivers",
				"sha256": "mno",
			},
		]
		self.vector.available_scales.return_value = ["110m", "50m", "10m"]
		self.vector.read_layer.return_value = json.dumps({"type": "FeatureCollection", "features": []})
		self.modules = {"catalog": self.catalog, "vector": self.vector}
		self.module_patch = patch.object(ne.siraj, "module", side_effect=self.modules.__getitem__)
		self.module_patch.start()
		self.addCleanup(self.module_patch.stop)

	def test_catalog_is_dynamic_and_includes_known_and_siraj_only_layers(self):
		catalog = ne.catalog()
		self.assertEqual(
			[row["id"] for row in catalog["layers"]],
			["countries_110m", "countries_50m", "airports_10m", "land_110m", "ne_110m_extra.geojson"],
		)
		self.assertEqual(catalog["license"], "Public Domain")
		self.assertEqual(catalog["revision"], "fixture")
		self.assertEqual(catalog["available_scales"], ["110m", "50m", "10m"])
		self.assertIn("Siraj Research", catalog["limitations"])
		self.assertEqual({row["category"] for row in catalog["layers"]}, {"cultural", "physical"})
		self.assertEqual({row["geometry"] for row in catalog["layers"]}, {"point", "line", "polygon"})
		self.assertEqual({row["scale"] for row in catalog["layers"]}, {"110m", "50m", "10m"})

	def test_summary_counts_match_available_layers(self):
		summary = ne.summary()
		self.assertEqual(
			summary,
			{
				"layers": 5,
				"cultural": 3,
				"physical": 2,
				"point": 1,
				"line": 1,
				"polygon": 3,
				"scales": ["10m", "110m", "50m"],
				"features": None,
			},
		)

	def test_available_layers_can_change_without_rebuilding_camera(self):
		self.vector.available_layers.return_value = self.vector.available_layers.return_value[:1]
		self.assertEqual(ne.layer_ids(), ["countries_110m"])
		self.assertEqual(ne.summary()["layers"], 1)
		self.assertIsNone(ne.layer_spec("airports_10m"))

	def test_aliases_map_to_siraj_and_preserve_presentation(self):
		for key, (stem, *_rest) in ne._PRESENTATION.items():
			with self.subTest(key=key):
				self.assertEqual(ne._filename(key), f"ne_{stem}.geojson")
		self.assertEqual(ne._filename("ne_110m_extra.geojson"), "ne_110m_extra.geojson")
		self.assertIsNone(ne._filename("../private.geojson"))
		self.assertEqual(ne.layer_spec("countries_110m")["style"]["color"], "#0f766e")
		self.assertEqual(ne.layer_spec("countries_110m")["sha256"], "abc")

	def test_load_layer_delegates_to_siraj_and_rejects_invalid_data(self):
		self.assertEqual(ne.load_layer("countries_110m"), {"type": "FeatureCollection", "features": []})
		self.vector.read_layer.assert_called_once_with("ne_110m_admin_0_countries.geojson")
		with self.assertRaises(ne.NaturalEarthError):
			ne.load_layer("does_not_exist")
		for invalid in (
			None,
			"bad json",
			json.dumps({"type": "Feature"}),
			json.dumps({"type": "FeatureCollection", "features": {}}),
		):
			with self.subTest(invalid=invalid):
				self.vector.read_layer.return_value = invalid
				with self.assertRaises(ne.NaturalEarthError):
					ne.load_layer("countries_110m")

	def test_prevalidated_layer_does_not_scan_the_catalog_again(self):
		spec = ne.layer_spec("countries_110m")
		self.vector.available_layers.reset_mock()
		ne.load_layer("countries_110m", spec=spec)
		self.vector.available_layers.assert_not_called()
		self.vector.read_layer.assert_called_once_with("ne_110m_admin_0_countries.geojson")

	def test_siraj_unavailable_is_not_replaced_by_archive_data(self):
		self.module_patch.stop()
		with patch.object(ne.siraj, "module", side_effect=siraj.SirajUnavailable("missing")):
			with self.assertRaises(siraj.SirajUnavailable):
				ne.catalog()


class TestCountryIntelligence(unittest.TestCase):
	def setUp(self):
		self.geo = Mock()
		self.module_patch = patch.object(ne.siraj, "module", return_value=self.geo)
		self.module_patch.start()
		self.addCleanup(self.module_patch.stop)

	def test_country_queries_delegate_to_siraj(self):
		self.geo.find_country.return_value = {"ISO_A3": "NLD"}
		self.assertEqual(ne.find_country(4.9, 52.37), {"ISO_A3": "NLD"})
		self.geo.find_country.assert_called_once_with(4.9, 52.37)
		self.geo.country_profile.return_value = {"name": "Netherlands"}
		self.assertEqual(ne.country_profile("NLD"), {"name": "Netherlands"})
		self.geo.country_profile.assert_called_once_with(code="NLD", longitude=None, latitude=None)
		self.assertEqual(ne.country_profile(longitude=2.35, latitude=48.85), {"name": "Netherlands"})
		self.geo.country_profile.assert_called_with(code=None, longitude=2.35, latitude=48.85)
		self.geo.iso_code.return_value = "FRA"
		self.assertEqual(ne.iso_code({"ISO_A3": "-99", "ADM0_A3": "FRA"}), "FRA")
		self.geo.iso_code.assert_called_once()

	def test_classification_delegates_to_siraj(self):
		self.geo.classify.return_value = {"breaks": [25, 50, 75, 100]}
		self.assertEqual(ne.classify([0, 100], "equal_interval", 4), {"breaks": [25, 50, 75, 100]})
		self.geo.classify.assert_called_once_with([0, 100], method="equal_interval", classes=4)

	def test_search_uses_only_bundled_country_layer_from_siraj(self):
		rows = [{"NAME": "Netherlands", "ISO_A3": "NLD", "LABEL_Y": 52.37, "LABEL_X": 4.9}]
		with patch.object(ne, "load_layer", return_value={"features": [{"properties": rows[0]}]}):
			self.geo.rank_candidates.return_value = rows
			result = ne.search_countries("Netherlands", 2)
		self.assertEqual(
			result,
			[
				{
					"label": "Netherlands",
					"latitude": "52.37",
					"longitude": "4.9",
					"address": {"country": "Netherlands"},
					"provider": "Siraj Natural Earth",
				}
			],
		)
		self.geo.rank_candidates.assert_called_once_with(
			"Netherlands",
			rows,
			label_keys=("NAME", "NAME_LONG", "ADMIN", "NAME_AR"),
			pcode_keys=("ISO_A2", "ISO_A3", "ADM0_A3"),
		)


class TestGeodesicArea(unittest.TestCase):
	def test_one_degree_square_near_equator(self):
		square = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
		area = geodesic_area_m2(square)
		expected = 1.236e10
		self.assertLess(abs(area - expected) / expected, 0.02)

	def test_hole_subtracts_area(self):
		outer = [[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]
		hole = [[0.5, 0.5], [1.5, 0.5], [1.5, 1.5], [0.5, 1.5], [0.5, 0.5]]
		solid = geodesic_area_m2({"type": "Polygon", "coordinates": [outer]})
		with_hole = geodesic_area_m2({"type": "Polygon", "coordinates": [outer, hole]})
		self.assertLess(with_hole, solid)
		self.assertGreater(with_hole, solid * 0.5)

	def test_multipolygon_sums_parts(self):
		part_a = [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]
		part_b = [[[10, 10], [11, 10], [11, 11], [10, 11], [10, 10]]]
		multi = geodesic_area_m2({"type": "MultiPolygon", "coordinates": [part_a, part_b]})
		single = geodesic_area_m2({"type": "Polygon", "coordinates": part_a})
		self.assertGreater(multi, single * 1.9)


if __name__ == "__main__":
	unittest.main()
