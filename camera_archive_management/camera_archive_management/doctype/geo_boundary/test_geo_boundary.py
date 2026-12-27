from __future__ import annotations

import json

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api.map import get_custom_map_coords
from camera_archive_management.geo.geometry import point_in_geometry
from camera_archive_management.patches.v1_0 import backfill_geo_boundary_centroids
from camera_archive_management.tests.factory import make_siraj_boundary

# A U shape: its area centroid (x=5) lies in the notch, outside the polygon.
U_SHAPE = {
	"type": "Polygon",
	"coordinates": [[[0, 0], [10, 0], [10, 10], [8, 10], [8, 2], [2, 2], [2, 10], [0, 10], [0, 0]]],
}


class TestGeoBoundaryCentroid(IntegrationTestCase):
	"""Boundaries without a centroid never appeared on the Geo Boundary map (0 of 177 markers)."""

	def setUp(self):
		super().setUp()
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, self.original_user)
		self.dataset = frappe.get_doc(
			{
				"doctype": "Geo Dataset",
				"dataset_id": f"cam-test-{frappe.generate_hash(length=8)}",
				"label": "Centroid test",
				"source": "unit test",
				"license_id": "CC0-1.0",
				"attribution": "test",
			}
		).insert(ignore_permissions=True)

	def _boundary(self, geometry=U_SHAPE, **extra):
		return frappe.get_doc(
			{
				"doctype": "Geo Boundary",
				"dataset": self.dataset.name,
				"boundary_code": f"T-{frappe.generate_hash(length=8)}",
				"label": "Test boundary",
				"level": 0,
				"geometries": [
					{"geometry_role": "Resolution", "geojson": json.dumps(geometry), "srid": 4326}
				],
				**extra,
			}
		).insert(ignore_permissions=True)

	def test_blank_centroid_is_derived_inside_the_geometry(self):
		doc = self._boundary()
		lat, lon = float(doc.centroid_lat), float(doc.centroid_lon)
		self.assertTrue(point_in_geometry(lon, lat, U_SHAPE), (lat, lon))

	def test_explicit_centroid_is_kept(self):
		doc = self._boundary(centroid_lat="1.5", centroid_lon="9")
		self.assertEqual((doc.centroid_lat, doc.centroid_lon), ("1.5", "9"))

	def test_boundary_appears_on_the_list_map(self):
		siraj_boundary = make_siraj_boundary(*U_SHAPE["coordinates"])
		doc = self._boundary(siraj_boundary=siraj_boundary.name)
		payload = get_custom_map_coords("Geo Boundary", json.dumps({"name": doc.name}))
		self.assertEqual(len(payload["features"]), 1)
		self.assertEqual(payload["features"][0]["properties"]["name"], siraj_boundary.name)
		self.assertEqual(payload["skipped"], 0)

	def test_backfill_patch_fills_only_blank_rows_and_is_idempotent(self):
		blank = self._boundary()
		explicit = self._boundary(centroid_lat="1.5", centroid_lon="9")
		# Simulate a row stored before this release.
		frappe.db.set_value(
			"Geo Boundary", blank.name, {"centroid_lat": None, "centroid_lon": None}, update_modified=False
		)
		modified = frappe.db.get_value("Geo Boundary", blank.name, "modified")
		backfill_geo_boundary_centroids.execute()
		first = frappe.db.get_value("Geo Boundary", blank.name, ["centroid_lat", "centroid_lon"])
		self.assertTrue(point_in_geometry(float(first[1]), float(first[0]), U_SHAPE), first)
		self.assertEqual(frappe.db.get_value("Geo Boundary", blank.name, "modified"), modified)
		self.assertEqual(
			frappe.db.get_value("Geo Boundary", explicit.name, ["centroid_lat", "centroid_lon"]), ("1.5", "9")
		)
		backfill_geo_boundary_centroids.execute()
		self.assertEqual(
			frappe.db.get_value("Geo Boundary", blank.name, ["centroid_lat", "centroid_lon"]), first
		)
