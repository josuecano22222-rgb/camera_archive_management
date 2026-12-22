"""Dataset imports and the location lookup for many cameras."""

from __future__ import annotations

import json
import sys
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import spatial
from camera_archive_management.geo.resolver import resolve_point
from camera_archive_management.jobs import geo
from camera_archive_management.tasks.reconcile import requeue_pending_work
from camera_archive_management.tests.factory import (
	make_boundary,
	make_camera,
	make_dataset,
	make_user,
	square,
)


class SerializationFailure(Exception):
	"""What PostgreSQL reports when two transactions change the same row."""

	pgcode = "40001"


def feature(code: str, *rings: list, level: int = 1, **properties) -> dict:
	return {
		"type": "Feature",
		"id": f"source-{code}",
		"properties": {"code": code, "name": f"Name of {code}", "level": level, **properties},
		"geometry": {"type": "Polygon", "coordinates": list(rings)},
	}


class TestDatasetImport(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.dataset = make_dataset()

	def run_import(self, *features: dict):
		"""Attach a file, queue the import like a user does, and run the job."""
		content = json.dumps({"type": "FeatureCollection", "features": features})
		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{frappe.generate_hash(length=8)}.geojson",
				"content": content,
				"is_private": 1,
				"attached_to_doctype": "Geo Dataset",
				"attached_to_name": self.dataset.name,
			}
		).insert(ignore_permissions=True)
		self.dataset.reload()
		with patch.object(frappe, "enqueue") as enqueue:
			self.dataset.update({"source_file": file.file_url, "import_status": "Queued"})
			self.dataset.save(ignore_permissions=True)
		self.assertEqual(enqueue.call_args.args[0], "camera_archive_management.jobs.geo.import_geo_dataset")
		self.assertEqual(enqueue.call_args.kwargs["dataset_name"], self.dataset.name)
		geo.import_geo_dataset(self.dataset.name)
		self.dataset.reload()
		return self.dataset

	def boundary(self, code: str):
		return frappe.get_doc("Geo Boundary", {"dataset": self.dataset.name, "boundary_code": code})

	def edges(self, code: str) -> tuple[float, ...]:
		boundary = self.boundary(code)
		return tuple(float(boundary.get(side)) for side in ("west", "south", "east", "north"))

	def last_report(self) -> str:
		filters = {
			"reference_doctype": "Geo Dataset",
			"reference_name": self.dataset.name,
			"comment_type": "Info",
		}
		return frappe.get_all("Comment", filters, pluck="content", order_by="creation desc, name desc")[0]

	def found_at(self, longitude: float, latitude: float) -> str | None:
		result = resolve_point(str(latitude), str(longitude), dataset=self.dataset.name)
		return result["boundary"]["code"] if result["boundary"] else None

	def test_an_import_creates_the_boundaries(self):
		admin_area = frappe.get_doc(
			{
				"doctype": "Geo Admin Area",
				"dataset": self.dataset.name,
				"code": "ADM-1",
				"label": "First area",
				"level": 1,
			}
		).insert(ignore_permissions=True)
		dataset = self.run_import(
			feature("CITY", square(-30, -50), level=1, parent_code="LAND", admin_area_code="ADM-1"),
			feature("LAND", square(-31, -51, 5), level=0),
		)
		self.assertEqual((dataset.import_status, dataset.import_error), ("Complete", None))
		self.assertEqual((dataset.feature_count, dataset.index_version), (2, 1))
		city = self.boundary("CITY")
		self.assertEqual(city.parent_boundary, self.boundary("LAND").name)
		self.assertEqual((city.admin_area, city.source_kind), (admin_area.name, "Imported"))
		self.assertEqual(self.found_at(-29.5, -49.5), "CITY")
		self.assertEqual(self.found_at(-27, -47), "LAND")
		self.assertIn("2 boundaries added, 0 changed, 0 unchanged", self.last_report())

	def test_a_new_version_of_the_file_replaces_the_shapes(self):
		self.run_import(feature("MOVED", square(-30, -50)), feature("GONE", square(-20, -50)))
		before = self.boundary("MOVED")
		camera = make_camera(latitude="-49.5", longitude="-29.5", geo_boundary=before.name)

		dataset = self.run_import(
			feature("MOVED", square(-40, -60), name="New name", level=2), feature("NEW", square(-10, -50))
		)

		self.assertEqual((dataset.import_status, dataset.feature_count), ("Complete", 2))
		self.assertEqual(dataset.index_version, 2)
		after = self.boundary("MOVED")
		self.assertEqual(after.name, before.name, "Cameras keep their link")
		self.assertEqual(frappe.db.get_value("Camera", camera.name, "geo_boundary"), before.name)
		self.assertEqual((after.label, after.level), ("New name", 2))
		self.assertEqual(self.edges("MOVED"), (-40, -60, -39, -59))
		self.assertEqual((after.centroid_lat, after.centroid_lon), ("-59.500000", "-39.500000"))
		self.assertEqual(len(after.geometries), 1)
		self.assertIsNone(self.found_at(-29.5, -49.5))
		self.assertEqual(self.found_at(-39.5, -59.5), "MOVED")
		self.assertEqual(self.found_at(-9.5, -49.5), "NEW")
		self.assertEqual(self.found_at(-19.5, -49.5), "GONE")
		self.assertIn("1 boundaries added, 1 changed, 0 unchanged", self.last_report())
		self.assertIn("Not in the file, and kept: GONE", self.last_report())

	def test_the_same_file_changes_nothing(self):
		features = (feature("SAME", square(-30, -50)), feature("HOLE", square(-20, -50, 5), square(-18, -48)))
		self.run_import(*features)
		name = self.boundary("SAME").name
		frappe.db.set_value("Geo Boundary", name, "modified", "2026-01-01 00:00:00", update_modified=False)
		self.run_import(*features)
		self.assertEqual(str(self.boundary("SAME").modified), "2026-01-01 00:00:00")
		self.assertIn("0 boundaries added, 0 changed, 2 unchanged", self.last_report())

	def test_what_a_person_has_checked_is_kept(self):
		self.run_import(feature("CHECKED", square(-30, -50)), feature("OTHER", square(-20, -50)))
		checked = self.boundary("CHECKED")
		checked.source_kind = "Verified"
		checked.save(ignore_permissions=True)
		self.run_import(feature("CHECKED", square(-40, -60)), feature("OTHER", square(-21, -50)))
		self.assertEqual(self.edges("CHECKED"), (-30, -50, -29, -49))
		self.assertEqual(self.edges("OTHER"), (-21, -50, -20, -49))
		self.assertIn("marked as Manual, Verified or Disputed: CHECKED", self.last_report())

	def test_links_set_by_hand_survive_a_file_without_them(self):
		self.run_import(feature("LAND", square(-31, -51, 5), level=0), feature("CITY", square(-30, -50)))
		city = self.boundary("CITY")
		city.parent_boundary = self.boundary("LAND").name
		city.save(ignore_permissions=True)
		self.run_import(feature("CITY", square(-30, -50, 2)))
		self.assertEqual(self.boundary("CITY").parent_boundary, self.boundary("LAND").name)
		self.assertEqual(self.edges("CITY"), (-30, -50, -28, -48))

	def test_a_wrong_file_changes_nothing_and_says_what_is_wrong(self):
		self.run_import(feature("KEPT", square(-30, -50)))
		open_ring = square(-20, -50)[:-1]
		for wrong, message in (
			(feature("BAD", open_ring), "Feature 1 has an invalid geometry: Polygon rings must be closed"),
			(feature("BAD", square(-20, -50), level="x"), "Feature 1 requires an integer level property."),
			(feature("KEPT", square(-20, -50)), "Duplicate boundary code"),
			(feature("BAD", square(-20, -50), parent_code="NOBODY"), "Unknown parent_code"),
		):
			with self.subTest(message=message):
				dataset = self.run_import(feature("KEPT", square(-40, -60)), wrong)
				self.assertEqual(dataset.import_status, "Failed")
				self.assertIn(message, dataset.import_error)
				self.assertEqual(self.edges("KEPT"), (-30, -50, -29, -49))
				self.assertEqual((dataset.index_version, dataset.feature_count), (1, 1))

	def test_an_unexpected_error_is_logged_without_the_data(self):
		frappe.db.delete("Error Log")
		with patch.object(geo, "dumps_geojson", side_effect=RuntimeError("disk full")):
			dataset = self.run_import(feature("CONFIDENTIAL", square(-30, -50)))
		self.assertEqual(dataset.import_status, "Failed")
		self.assertIn("see the Error Log", dataset.import_error)
		log = frappe.get_last_doc("Error Log")
		self.assertEqual(log.method, "Geo Dataset import failed")
		self.assertIn("disk full", log.error)
		self.assertNotIn("CONFIDENTIAL", log.error)

	def test_a_conflict_is_left_to_the_worker_which_tries_again(self):
		for error, seen_by_the_worker in (
			(frappe.QueryDeadlockError, frappe.QueryDeadlockError),
			(frappe.QueryTimeoutError, frappe.QueryTimeoutError),
			(SerializationFailure, frappe.RetryBackgroundJobError),
		):
			with self.subTest(error=error.__name__), patch.object(geo, "dumps_geojson", side_effect=error):
				with self.assertRaises(seen_by_the_worker):
					self.run_import(feature("ANY", square(-30, -50)))
				self.assertNotEqual(
					frappe.db.get_value("Geo Dataset", self.dataset.name, "import_status"), "Failed"
				)

	def test_only_queued_datasets_are_queued_again(self):
		waiting = make_dataset()
		frappe.db.set_value("Geo Dataset", waiting.name, "import_status", "Queued")
		done = make_dataset()
		frappe.db.set_value("Geo Dataset", done.name, "import_status", "Failed")
		with patch.object(frappe, "enqueue") as enqueue:
			requeue_pending_work()
		names = {call.kwargs["dataset_name"] for call in enqueue.call_args_list}
		self.assertIn(waiting.name, names)
		self.assertNotIn(done.name, names)


class TestCameraLookup(IntegrationTestCase):
	"""A country with a lake in the middle, an island in the lake, and two regions that overlap."""

	def setUp(self):
		super().setUp()
		self.dataset = make_dataset().name
		self.boundaries = {
			boundary.boundary_code: boundary.name
			for boundary in (
				make_boundary(self.dataset, "COUNTRY", square(-40, -60, 10), square(-36, -56, 2), level=0),
				make_boundary(self.dataset, "ISLAND", square(-35.5, -55.5), level=1),
				make_boundary(self.dataset, "WEST", square(-39, -59, 2), level=1),
				make_boundary(self.dataset, "EAST", square(-38, -59, 2), level=1),
			)
		}

	def camera(self, longitude: str, latitude: str, **values) -> str:
		return make_camera(longitude=longitude, latitude=latitude, **values).name

	def run_lookup(self, *names: str, overwrite: bool = False) -> dict:
		return geo.resolve_camera_batch(list(names), self.dataset, overwrite, "Administrator")

	def stored(self, name: str) -> tuple[str | None, int, str]:
		row = frappe.db.get_value(
			"Camera", name, ["geo_boundary", "lookup_ambiguous", "lookup_source"], as_dict=True
		)
		codes = {boundary: code for code, boundary in self.boundaries.items()}
		return codes.get(row.geo_boundary, row.geo_boundary), row.lookup_ambiguous, row.lookup_source

	def test_holes_overlaps_and_borders(self):
		expected = {
			(-32, -52): ("COUNTRY", False),
			(-35.8, -55.8): (None, False),  # in the lake
			(-35, -55): ("ISLAND", False),
			(-38.5, -58): ("WEST", False),
			(-37.5, -58): ("EAST", True),  # in both regions
			(-39, -58): ("WEST", False),  # on the border
			(-50, -50): (None, False),
		}
		for library in ("shapely", "Python"):
			hidden = {} if library == "shapely" else {"shapely": None, "shapely.geometry": None}
			for (longitude, latitude), (code, ambiguous) in expected.items():
				with (
					self.subTest(library=library, point=(longitude, latitude)),
					patch.dict(sys.modules, hidden),
				):
					result = resolve_point(str(latitude), str(longitude), dataset=self.dataset)
					found = result["boundary"]["code"] if result["boundary"] else None
					self.assertEqual(result["ambiguous"], ambiguous)
					if ambiguous:
						self.assertEqual({row["code"] for row in result["candidates"]}, {"WEST", "EAST"})
					else:
						self.assertEqual(found, code)

	def test_a_damaged_boundary_does_not_stop_the_others(self):
		"""The form refuses such shapes, but a restore or a script can leave them behind."""
		for damaged in (
			"no JSON",
			"[]",
			'{"type": "Polygon"}',
			'{"type": "Polygon", "coordinates": [["x"]]}',
		):
			with self.subTest(damaged=damaged):
				frappe.db.set_value(
					"Geo Boundary Geometry", {"parent": self.boundaries["WEST"]}, "geojson", damaged
				)
				result = resolve_point("-58", "-38.5", dataset=self.dataset)
				self.assertEqual(result["boundary"]["code"], "COUNTRY")

	def test_one_camera_that_cannot_be_saved_does_not_undo_the_others(self):
		first, broken, last = (self.camera("-32", "-52") for _number in range(3))
		frappe.db.set_value("Camera", broken, "status", "No such status")
		frappe.db.delete("Error Log")
		self.assertEqual(self.run_lookup(first, broken, last), {"updated": 2, "skipped": 0, "failed": 1})
		for name in (first, last):
			self.assertEqual(self.stored(name), ("COUNTRY", 0, "local_boundary"))
		self.assertIsNone(self.stored(broken)[0])
		log = frappe.get_last_doc("Error Log")
		self.assertEqual(log.method, "Location lookup failed for 1 of 3 cameras")
		self.assertIn(broken, log.error)
		self.assertIn("No such status", log.error)

	def test_overwrite_follows_the_new_position(self):
		old = self.boundaries["ISLAND"]
		cases = {
			"another boundary": ("-32", "-52", ("COUNTRY", 0, "local_boundary")),
			"nowhere": ("-50", "-50", (None, 0, "no_local_match")),
			"two regions, and the old link is neither": ("-37.5", "-58", (None, 1, "local_boundary")),
		}
		for case, (longitude, latitude, expected) in cases.items():
			with self.subTest(case=case):
				name = self.camera(longitude, latitude, geo_boundary=old)
				self.run_lookup(name, overwrite=True)
				self.assertEqual(self.stored(name), expected)

	def test_a_choice_between_two_regions_is_kept(self):
		name = self.camera("-37.5", "-58", geo_boundary=self.boundaries["EAST"])
		self.run_lookup(name, overwrite=True)
		self.assertEqual(self.stored(name), ("EAST", 1, "local_boundary"))

	def test_the_admin_area_follows_the_boundary(self):
		areas = {}
		for code in ("OLD", "ISLAND"):
			area = {
				"doctype": "Geo Admin Area",
				"dataset": self.dataset,
				"code": code,
				"label": code,
				"level": 1,
			}
			areas[code] = frappe.get_doc(area).insert(ignore_permissions=True).name
		frappe.db.set_value("Geo Boundary", self.boundaries["ISLAND"], "admin_area", areas["ISLAND"])

		def area_after(longitude: str, latitude: str, boundary: str) -> str | None:
			name = self.camera(
				longitude, latitude, geo_boundary=self.boundaries[boundary], geo_admin_area=areas["OLD"]
			)
			self.run_lookup(name, overwrite=True)
			return frappe.db.get_value("Camera", name, "geo_admin_area")

		self.assertEqual(area_after("-35", "-55", "COUNTRY"), areas["ISLAND"])
		self.assertIsNone(area_after("-32", "-52", "ISLAND"))
		self.assertEqual(area_after("-32", "-52", "COUNTRY"), areas["OLD"], "Same place, so it still fits")

	def test_links_stay_without_overwrite(self):
		name = self.camera("-32", "-52", geo_boundary=self.boundaries["ISLAND"])
		self.assertEqual(self.run_lookup(name)["skipped"], 1)
		self.assertEqual(self.stored(name)[0], "ISLAND")

	def test_cameras_without_a_position_are_skipped(self):
		blank = self.camera("", "")
		wrong = self.camera("-32", "-52")
		frappe.db.set_value("Camera", wrong, "latitude", "north")
		self.assertEqual(self.run_lookup(blank, wrong, "No such camera")["skipped"], 3)

	def test_a_deadlock_is_left_to_the_worker_which_tries_again(self):
		name = self.camera("-32", "-52")
		with patch.object(geo, "resolve_point", side_effect=frappe.QueryDeadlockError):
			with self.assertRaises(frappe.QueryDeadlockError):
				self.run_lookup(name)

	def test_the_nearest_place_is_the_fallback(self):
		place = {
			"doctype": "Geo Gazetteer Place",
			"dataset": self.dataset,
			"place_code": "BUOY",
			"place_name": "Buoy",
			"latitude": "-50.01",
			"longitude": "-50",
		}
		frappe.get_doc(place).insert(ignore_permissions=True)
		near = resolve_point("-50", "-50", dataset=self.dataset, radius_m=2000)
		self.assertEqual(
			(near["provenance"], near["nearest_place"]["place_name"]), ("local_gazetteer", "Buoy")
		)
		self.assertAlmostEqual(near["nearest_place"]["distance_m"], 1112, delta=2)
		self.assertIsNone(resolve_point("-50", "-50", dataset=self.dataset, radius_m=1000)["nearest_place"])

	def test_a_geo_administrator_changes_the_location_fields_only(self):
		name = self.camera("-32", "-52", address="Old quay 1", description="Do not touch")
		fields = [
			"camera_name",
			"status",
			"address",
			"description",
			"latitude",
			"longitude",
			"area",
			"account",
		]
		before = frappe.db.get_value("Camera", name, fields)
		frappe.set_user(make_user("CAM Geo Administrator"))
		self.addCleanup(frappe.set_user, "Administrator")
		with patch.object(frappe, "enqueue") as enqueue:
			answer = spatial.queue_camera_resolution(json.dumps([name]), dataset=self.dataset)
		self.assertEqual((answer["queued"], answer["count"]), (True, 1))
		job = enqueue.call_args.kwargs
		geo.resolve_camera_batch(job["camera_names"], job["dataset"], job["overwrite"], job["requested_by"])
		self.assertEqual(self.stored(name)[0], "COUNTRY")
		self.assertEqual(frappe.db.get_value("Camera", name, fields), before)

	def test_a_wrong_dataset_is_refused_before_the_job(self):
		name = self.camera("-32", "-52")
		with patch.object(frappe, "enqueue") as enqueue:
			with self.assertRaises(frappe.ValidationError):
				spatial.queue_camera_resolution(json.dumps([name]), dataset="No such dataset")
		enqueue.assert_not_called()
