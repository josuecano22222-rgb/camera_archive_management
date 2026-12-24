"""Coverage endpoints, camera view fields and the filters of the map."""

from __future__ import annotations

import json

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import fov as fov_api
from camera_archive_management.api.map import map_payload
from camera_archive_management.geo import fov
from camera_archive_management.patches.v1_0 import structure_field_of_view
from camera_archive_management.tests.factory import (
	allow_only,
	make_area,
	make_boundary,
	make_camera,
	make_dataset,
	make_user,
	square,
	unique,
)
from camera_archive_management.utils.settings import DEFAULTS

LAT, LON = 12.5, 45.5


def view_camera(**values):
	return make_camera(
		**{
			"latitude": str(LAT),
			"longitude": str(LON),
			"fov_enabled": 1,
			"fov_shape": "Wedge",
			"bearing_deg": 0,
			"horizontal_fov_deg": 90,
			"view_range_m": 100,
			**values,
		}
	)


def at(bearing: float, distance: float) -> dict:
	lat, lon = fov.destination(LAT, LON, bearing, distance)
	return {"latitude": str(round(lat, 8)), "longitude": str(round(lon, 8))}


class TestFieldOfView(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		# The tests of a class share one transaction, and these count what is at one place.
		frappe.db.savepoint("one_test")
		self.addCleanup(frappe.db.rollback, save_point="one_test")
		# An administrator may have changed these on the site that runs the tests.
		for field, value in DEFAULTS.items():
			frappe.db.set_single_value("CAM Geo Settings", field, value)
		self.addCleanup(frappe.clear_document_cache, "CAM Geo Settings")
		self.addCleanup(frappe.set_user, "Administrator")

	def test_the_server_builds_the_geometry_and_ignores_what_a_client_sends(self):
		camera = view_camera(fov_geometry='{"type":"Polygon","coordinates":[]}')
		self.assertEqual(
			json.loads(camera.fov_geometry), fov.build_geometry(LAT, LON, bearing=0, width=90, view_range=100)
		)
		self.assertEqual(camera.fov_reach_m, 100)
		self.assertAlmostEqual(camera.fov_area_m2, 7854, delta=20)
		self.assertEqual(camera.fov_source, "Manual")
		camera.fov_enabled = 0
		camera.save()
		self.assertFalse(camera.fov_geometry or camera.fov_reach_m)

	def test_a_drawn_polygon_is_checked_and_survives_a_pause(self):
		ring = [[LON, LAT], [LON + 0.001, LAT], [LON + 0.001, LAT + 0.001], [LON, LAT]]
		camera = view_camera(
			fov_shape="Polygon", fov_geometry=json.dumps({"type": "Polygon", "coordinates": [ring]})
		)
		camera.fov_enabled = 0
		camera.save()
		self.assertTrue(camera.fov_geometry)
		crossed = [[LON, LAT], [LON + 1, LAT + 1], [LON + 1, LAT], [LON, LAT + 1], [LON, LAT]]
		camera.update(
			{"fov_enabled": 1, "fov_geometry": json.dumps({"type": "Polygon", "coordinates": [crossed]})}
		)
		self.assertRaises(frappe.ValidationError, camera.save)

	def test_wrong_numbers_are_refused(self):
		for values in (
			{"latitude": None, "longitude": None},
			{"bearing_deg": 400},
			{"horizontal_fov_deg": 0},
			{"view_range_m": 0},
			{"near_range_m": 100},
			{"view_range_m": 30_000},
			{"last_verified_on": "2999-01-01"},
			{"fov_presets": [{"preset_name": "a", "is_default": 1}, {"preset_name": "b", "is_default": 1}]},
			{"blind_sectors": [{"start_bearing": 0, "end_bearing": 0}]},
		):
			with self.subTest(values), self.assertRaises(frappe.ValidationError):
				view_camera(**values)

	def test_completeness_counts_what_is_filled_in(self):
		self.assertEqual(make_camera(latitude=None, longitude=None).data_completeness_pct, 0)
		camera = view_camera(area=make_area(), last_verified_on=frappe.utils.today())
		self.assertEqual(camera.data_completeness_pct, 60)
		camera.run_method("onload")
		self.assertEqual(sum(row["weight"] for row in camera.get_onload("missing_data")), 40)

	def test_the_patch_reads_clear_notes_and_invents_nothing(self):
		clear = make_camera(field_of_view="Facing north-east, 60 deg, 25 meters")
		partial = make_camera(field_of_view="NE 90°")
		vague = make_camera(field_of_view="North entrance")
		mine = view_camera(field_of_view="360, 10 m")
		for _run in range(2):
			structure_field_of_view.execute()
		clear.reload()
		self.assertEqual(
			(clear.fov_enabled, clear.bearing_deg, clear.horizontal_fov_deg, clear.view_range_m),
			(1, 45, 60, 25),
		)
		self.assertEqual((clear.fov_source, clear.fov_confidence), ("Imported", "Low"))
		self.assertEqual(clear.field_of_view, "Facing north-east, 60 deg, 25 meters")
		clear.save()
		partial.reload()
		self.assertEqual((partial.fov_enabled, partial.bearing_deg, partial.view_range_m), (0, 45, 0))
		vague.reload()
		self.assertFalse(vague.fov_enabled or vague.bearing_deg or vague.fov_source)
		mine.reload()
		self.assertEqual(mine.view_range_m, 100)

	def test_who_sees_a_point_and_why_not(self):
		near = view_camera(**at(180, 40), fov_confidence="High", last_verified_on=frappe.utils.today())
		far = view_camera(**at(180, 90))
		away = view_camera(**at(180, 45), bearing_deg=180)
		short = view_camera(**at(180, 60), view_range_m=50)
		result = fov_api.cameras_seeing_point(LAT, LON)
		self.assertEqual([row["name"] for row in result["cameras"]], [near.name, far.name])
		for row in result["cameras"]:
			self.assertAlmostEqual(row["score"], sum(part["points"] for part in row["reasons"]), places=1)
		self.assertEqual(
			{row["name"]: row["reason"] for row in result["missing"]},
			{away.name: "other_direction", short.name: "too_far"},
		)

	def test_map_views_follow_section_zoom_and_filters(self):
		near = view_camera(importance="High")
		drawn = {row["name"] for row in fov_api.map_views("45.4,12.4,45.6,12.6", 16)["views"]}
		self.assertIn(near.name, drawn)
		self.assertFalse(fov_api.map_views("46,13,46.1,13.1", 16)["views"])
		# The camera is outside this section and its view reaches into it.
		lat, _lon = fov.destination(LAT, LON, 0, 50)
		self.assertTrue(fov_api.map_views(f"45.4,{lat},45.6,12.6", 16)["views"])
		self.assertEqual(fov_api.map_views("45.4,12.4,45.6,12.6", 5)["too_small"], 1)
		self.assertFalse(fov_api.map_views("45.4,12.4,45.6,12.6", 16, importance="Low")["views"])
		self.assertRaises(frappe.ValidationError, fov_api.map_views, "1,2,3")

	def test_map_payload_filters(self):
		area = make_area()
		shown = view_camera(area=area, last_verified_on=frappe.utils.today(), importance="High")
		old = view_camera(area=area, last_verified_on="2001-01-01")
		bare = make_camera(area=area, latitude=str(LAT), longitude=str(LON))

		def names(**filters):
			return {row["name"] for row in map_payload(area=area, **filters)["cameras"]}

		self.assertEqual(names(), {shown.name, old.name, bare.name})
		self.assertEqual(names(fov_state="missing"), {bare.name})
		self.assertEqual(names(fov_state="has"), {shown.name, old.name})
		self.assertEqual(names(fov_state="unverified"), {old.name})
		self.assertEqual(names(importance="High"), {shown.name})
		self.assertEqual(names(bbox="45,12,46,13"), {shown.name, old.name, bare.name})
		self.assertEqual(names(bbox="50,12,51,13"), set())
		self.assertRaises(frappe.ValidationError, names, fov_state="other")
		self.assertRaises(frappe.ValidationError, names, bbox="1,2,x,4")

	def test_the_editor_saves_only_view_fields_and_no_older_copy(self):
		camera = view_camera()
		loaded = fov_api.camera_view(camera.name)
		saved = fov_api.save_view(
			camera.name, {**at(90, 30), "bearing_deg": 90, "mark_verified": 1}, loaded["modified"]
		)
		self.assertEqual(saved["values"]["bearing_deg"], 90)
		self.assertEqual(saved["verified_by"], "Administrator")
		self.assertNotEqual(saved["values"]["longitude"], str(LON))
		with self.assertRaises(frappe.TimestampMismatchError):
			fov_api.save_view(camera.name, {"bearing_deg": 10}, loaded["modified"])
		with self.assertRaises(frappe.ValidationError):
			fov_api.save_view(camera.name, {"password": "x"}, saved["modified"])
		frappe.set_user(make_user("CAM Viewer"))
		with self.assertRaises(frappe.PermissionError):
			fov_api.save_view(camera.name, {"bearing_deg": 10}, saved["modified"])

	def test_area_coverage_counts_scenarios_without_saving_them(self):
		area = make_area()
		side = 0.002
		frappe.db.set_value(
			"Camera Area",
			area,
			"area_geometry",
			json.dumps({"type": "Polygon", "coordinates": [square(LON - side / 2, LAT - side / 2, side)]}),
		)
		doc = frappe.get_doc("Camera Area", area)
		doc.append("coverage_targets", {"target_type": "Gate", **at(0, 50)})
		doc.append("coverage_targets", {"target_type": "Road", **at(180, 50)})
		doc.append("coverage_targets", {"target_type": "Yard"})
		doc.save()
		empty = fov_api.area_coverage(area=area)
		self.assertEqual(empty["covered_pct"], 0)
		camera = view_camera()
		now = fov_api.area_coverage(area=area)
		self.assertAlmostEqual(now["covered_m2"], 7854, delta=250)
		self.assertEqual([row["state"] for row in now["targets"]], ["seen", "gap", "no_position"])
		scenario = {
			"latitude": LAT, "longitude": LON, "fov_shape": "Wedge", "bearing_deg": 180,
			"horizontal_fov_deg": 90, "view_range_m": 100,
		}  # fmt: skip
		planned = fov_api.area_coverage(area=area, scenario=[scenario])
		self.assertGreater(planned["covered_pct"], planned["without_scenario"]["covered_pct"])
		self.assertEqual([row["state"] for row in planned["targets"]][:2], ["seen", "seen"])
		self.assertEqual(frappe.db.count("Camera", {"latitude": str(LAT)}), 1)
		camera.status = "Inactive"
		camera.save()
		self.assertEqual(fov_api.area_coverage(area=area)["covered_pct"], 0)

	def test_coverage_of_a_boundary_and_of_an_area_without_outline(self):
		boundary = make_boundary(make_dataset().name, unique("B"), square(LON - 0.001, LAT - 0.001, 0.002))
		view_camera()
		self.assertGreater(fov_api.area_coverage(boundary=boundary.name)["covered_pct"], 5)
		self.assertRaises(frappe.ValidationError, fov_api.area_coverage, area=make_area())
		self.assertRaises(frappe.ValidationError, fov_api.area_coverage)

	def test_a_limited_user_gets_no_answer_about_hidden_cameras(self):
		area, other = make_area(), make_area()
		view_camera(area=area)
		hidden = view_camera(area=other, serial_number="SN-HIDDEN")
		user = make_user("CAM Operator")
		allow_only(user, "Camera Area", area)
		frappe.set_user(user)
		found = json.dumps(
			[
				fov_api.cameras_seeing_point(*(float(value) for value in fov.destination(LAT, LON, 0, 20))),
				fov_api.map_views("45.4,12.4,45.6,12.6", 16),
			],
			default=str,
		)
		self.assertNotIn(hidden.name, found)
		self.assertIn(area, found)
		hints = json.dumps(
			fov_api.possible_duplicates(serial_number="sn-hidden", latitude=str(LAT), longitude=str(LON))
		)
		self.assertNotIn(hidden.name, hints)
		self.assertIn("serial number", hints)

	def test_a_viewer_can_look_at_a_view_without_a_warning(self):
		camera = view_camera()
		frappe.set_user(make_user("CAM Viewer"))
		frappe.clear_messages()
		self.assertFalse(fov_api.camera_view(camera.name)["can_write"])
		self.assertEqual(frappe.get_message_log(), [])
		self.assertRaises(frappe.PermissionError, fov_api.save_view, camera.name, {"bearing_deg": 1}, "")

	def test_values_that_are_no_view_are_refused_and_change_nothing(self):
		camera = view_camera()
		nan, inf = float("nan"), float("inf")
		line = {"type": "LineString", "coordinates": [[1, 1], [2, 2]]}
		text = {"type": "Polygon", "coordinates": [[[1, "a"], [2, 2], [2, 1], [1, 1]]]}
		bow = {"type": "Polygon", "coordinates": [[[1, 1], [2, 2], [2, 1], [1, 2], [1, 1]]]}
		for values in (
			{"bearing_deg": "abc"},
			{"bearing_deg": nan},
			{"bearing_deg": -1},
			{"view_range_m": inf},
			{"horizontal_fov_deg": 361},
			{"latitude": "91"},
			{"latitude": ""},
			{"blind_sectors": ["x"]},
			{"blind_sectors": "x"},
			{"fov_shape": "Polygon", "fov_geometry": line},
			{"fov_shape": "Polygon", "fov_geometry": text},
			{"fov_shape": "Polygon", "fov_geometry": bow},
			{"fov_shape": "Polygon", "fov_geometry": "{bad"},
		):
			with self.subTest(values):
				self.assertRaises(
					frappe.ValidationError, fov_api.save_view, camera.name, values, str(camera.modified)
				)
		stored = frappe.get_doc("Camera", camera.name)
		self.assertEqual(
			(str(stored.modified), stored.fov_geometry), (str(camera.modified), camera.fov_geometry)
		)
		self.assertRaises(frappe.ValidationError, fov_api.compare_cameras, [{"a": 1}, {"b": 2}])

	def test_guests_get_nothing(self):
		frappe.set_user("Guest")
		for call in (
			lambda: fov_api.map_views("1,1,2,2"),
			lambda: fov_api.cameras_seeing_point("1", "1"),
			lambda: fov_api.parse_position("1,1"),
			lambda: fov_api.possible_duplicates("x"),
		):
			self.assertRaises(frappe.PermissionError, call)

	def test_comparison(self):
		first, second = view_camera(), view_camera(bearing_deg=45)
		result = fov_api.compare_cameras([first.name, second.name])
		self.assertAlmostEqual(result["pairs"][0]["share_of_first_pct"], 50, delta=2)
		self.assertNotIn("password", json.dumps(result).lower())
		self.assertRaises(frappe.ValidationError, fov_api.compare_cameras, [first.name])
