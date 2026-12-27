"""Camera location job tests: Siraj resolves geography; Camera owns its writes."""

from __future__ import annotations

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import spatial
from camera_archive_management.camera_archive_management.doctype.camera.camera import Camera
from camera_archive_management.jobs import geo
from camera_archive_management.tasks.reconcile import requeue_pending_work
from camera_archive_management.tests.factory import (
	make_boundary,
	make_camera,
	make_dataset,
	make_siraj_boundary,
	make_user,
	square,
)


class SerializationFailure(Exception):
	pgcode = "40001"


class TestCameraLookup(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, self.original_user)
		self.boundary = make_siraj_boundary(square(-40, -60, 10))
		self.result = {
			"boundary": {"name": self.boundary.name, "code": self.boundary.pcode},
			"provenance": "local_boundary",
			"confidence": 0.95,
			"ambiguous": False,
		}

	def run_lookup(self, *names, overwrite=False):
		with patch.object(geo, "get_dataset"), patch.object(geo, "resolve_point", return_value=self.result):
			return geo.resolve_camera_batch(list(names), overwrite=overwrite, requested_by="Administrator")

	def stored(self, name):
		return frappe.db.get_value(
			"Camera", name, ["siraj_boundary", "lookup_ambiguous", "lookup_source"], as_dict=True
		)

	def test_unambiguous_boundary_and_provenance_are_written_to_camera(self):
		camera = make_camera(latitude="-52", longitude="-32")
		self.assertEqual(self.run_lookup(camera.name), {"updated": 1, "skipped": 0, "failed": 0})
		row = self.stored(camera.name)
		self.assertEqual(
			(row.siraj_boundary, row.lookup_ambiguous, row.lookup_source),
			(self.boundary.name, 0, "local_boundary"),
		)

	def test_no_match_clears_only_when_overwrite_is_explicit(self):
		camera = make_camera(siraj_boundary=self.boundary.name)
		self.result = {"boundary": None, "provenance": "no_local_match", "confidence": 0, "ambiguous": False}
		self.assertEqual(self.run_lookup(camera.name)["skipped"], 1)
		self.assertEqual(self.stored(camera.name).siraj_boundary, self.boundary.name)
		self.assertEqual(self.run_lookup(camera.name, overwrite=True)["updated"], 1)
		self.assertIsNone(self.stored(camera.name).siraj_boundary)

	def test_ambiguous_siraj_result_preserves_an_existing_boundary(self):
		camera = make_camera(siraj_boundary=self.boundary.name)
		self.result["ambiguous"] = True
		self.assertEqual(self.run_lookup(camera.name, overwrite=True)["updated"], 1)
		row = self.stored(camera.name)
		self.assertEqual((row.siraj_boundary, row.lookup_ambiguous), (self.boundary.name, 1))

	def test_historical_archive_links_are_not_rewritten(self):
		dataset = make_dataset()
		boundary = make_boundary(dataset.name, "legacy-boundary", square(-40, -60, 10))
		area = frappe.get_doc(
			{
				"doctype": "Geo Admin Area",
				"dataset": dataset.name,
				"code": "legacy-area",
				"label": "Legacy area",
				"level": 1,
			}
		).insert(ignore_permissions=True)
		camera = make_camera(geo_boundary=boundary.name, geo_admin_area=area.name)
		self.assertEqual(self.run_lookup(camera.name)["skipped"], 1)
		self.assertEqual(self.run_lookup(camera.name, overwrite=True)["updated"], 1)
		row = frappe.db.get_value("Camera", camera.name, ["geo_boundary", "geo_admin_area"], as_dict=True)
		self.assertEqual((row.geo_boundary, row.geo_admin_area), (boundary.name, area.name))

	def test_cameras_without_positions_or_names_are_skipped(self):
		blank = make_camera(latitude="", longitude="")
		wrong = make_camera(latitude="-52", longitude="-32")
		frappe.db.set_value("Camera", wrong.name, "latitude", "north")
		self.assertEqual(self.run_lookup(blank.name, wrong.name, "No such camera")["skipped"], 3)

	def test_one_camera_that_cannot_be_saved_does_not_undo_the_others(self):
		first, broken, last = (make_camera(latitude="-52", longitude="-32") for _ in range(3))
		original = Camera.save

		def save(camera, *args, **kwargs):
			if camera.name == broken.name:
				raise ValueError("Camera cannot save")
			return original(camera, *args, **kwargs)

		with patch.object(Camera, "save", save), patch.object(frappe, "log_error") as log:
			self.assertEqual(
				self.run_lookup(first.name, broken.name, last.name), {"updated": 2, "skipped": 0, "failed": 1}
			)
		log.assert_called_once()
		self.assertIn(broken.name, log.call_args.kwargs["message"])
		self.assertEqual(self.stored(first.name).siraj_boundary, self.boundary.name)
		self.assertEqual(self.stored(last.name).siraj_boundary, self.boundary.name)

	def test_database_conflict_is_left_to_the_worker(self):
		camera = make_camera()
		for error, seen in (
			(frappe.QueryDeadlockError, frappe.QueryDeadlockError),
			(SerializationFailure, frappe.RetryBackgroundJobError),
		):
			with (
				self.subTest(error=error),
				patch.object(geo, "get_dataset"),
				patch.object(geo, "resolve_point", side_effect=error),
			):
				with self.assertRaises(seen):
					geo.resolve_camera_batch([camera.name], requested_by="Administrator")

	def test_geo_administrator_changes_only_camera_lookup_fields(self):
		camera = make_camera(address="Old quay 1", description="Do not touch")
		fields = ["camera_name", "status", "address", "description", "latitude", "longitude", "account"]
		before = frappe.db.get_value("Camera", camera.name, fields)
		frappe.set_user(make_user("CAM Geo Administrator"))
		with patch.object(frappe, "enqueue") as enqueue, patch.object(spatial, "get_dataset"):
			answer = spatial.queue_camera_resolution(json.dumps([camera.name]))
		self.assertEqual((answer["queued"], answer["count"]), (True, 1))
		job = enqueue.call_args.kwargs
		with patch.object(geo, "get_dataset"), patch.object(geo, "resolve_point", return_value=self.result):
			geo.resolve_camera_batch(
				job["camera_names"], job["dataset"], job["overwrite"], job["requested_by"]
			)
		self.assertEqual(self.stored(camera.name).siraj_boundary, self.boundary.name)
		self.assertEqual(frappe.db.get_value("Camera", camera.name, fields), before)

	def test_legacy_import_and_recovery_do_not_run_archive_geography(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Siraj Research"):
			geo.import_geo_dataset("legacy")
		with patch.object(frappe, "enqueue") as enqueue:
			self.assertIsNone(requeue_pending_work())
		enqueue.assert_not_called()


if __name__ == "__main__":
	import unittest

	unittest.main()
