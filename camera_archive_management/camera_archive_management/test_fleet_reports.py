"""The reports about cameras and their locations, on known cameras."""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.camera_archive_management.report.camera_coverage import camera_coverage
from camera_archive_management.camera_archive_management.report.camera_fleet_summary import (
	camera_fleet_summary,
)
from camera_archive_management.camera_archive_management.report.geo_location_quality import (
	geo_location_quality,
)
from camera_archive_management.tests.factory import allow_only, make_area, make_camera, make_user


def summary(report, filters: dict) -> dict:
	return {str(card["label"]): card["value"] for card in report.execute(dict(filters))[4]}


class TestFleetReports(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.area = make_area()
		self.cameras = {
			"located": make_camera(area=self.area),
			"equator": make_camera(area=self.area, latitude="0", longitude="0"),
			"ambiguous": make_camera(area=self.area, status="Maintenance"),
			"never located": make_camera(area=self.area, latitude=None, longitude=None),
			"position cleared": make_camera(area=self.area, status="Inactive"),
		}
		frappe.db.set_value("Camera", self.cameras["ambiguous"].name, "lookup_ambiguous", 1)
		# This is what the form leaves behind when somebody empties both fields.
		cleared = {"latitude": "", "longitude": "", "location": None}
		frappe.db.set_value("Camera", self.cameras["position cleared"].name, cleared)
		self.filters = {"camera_area": self.area}

	def names(self, **filters) -> set[str]:
		rows = geo_location_quality.execute({**self.filters, **filters})[1]
		labels = {camera.name: label for label, camera in self.cameras.items()}
		return {labels[row["name"]] for row in rows}

	def test_all_reports_agree_on_missing_coordinates(self):
		for report in (camera_coverage, camera_fleet_summary, geo_location_quality):
			with self.subTest(report=report.__name__):
				self.assertEqual(summary(report, self.filters)["Missing Coordinates"], 2)

	def test_the_figures_of_an_area(self):
		expected = {
			"total_cameras": 5,
			"active": 3,
			"inactive": 1,
			"maintenance": 1,
			"with_coordinates": 3,
			"missing_coordinates": 2,
			"ambiguous_location": 1,
		}
		for report in (camera_coverage, camera_fleet_summary):
			with self.subTest(report=report.__name__):
				rows = report.execute(dict(self.filters))[1]
				self.assertEqual(len(rows), 1)
				self.assertEqual({field: rows[0][field] for field in expected}, expected)
		self.assertEqual(camera_coverage.execute(dict(self.filters))[1][0]["coordinate_coverage_pct"], 60)

	def test_every_way_to_group_counts_each_camera_once(self):
		for report, groups in (
			(camera_coverage, camera_coverage.GROUP_BY_MAP),
			(camera_fleet_summary, ("Camera Area", "Camera Type", "Status")),
		):
			for group in groups:
				with self.subTest(report=report.__name__, group=group):
					rows = report.execute({**self.filters, "group_by": group})[1]
					self.assertEqual(sum(row["total_cameras"] for row in rows), 5)
		by_status = camera_coverage.execute({**self.filters, "group_by": "Status"})[1]
		self.assertEqual(
			{row["group_value"]: row["total_cameras"] for row in by_status},
			{"Active": 3, "Inactive": 1, "Maintenance": 1},
		)

	def test_the_filters_find_cameras_that_need_work(self):
		self.assertEqual(self.names(only_missing_coordinates=1), {"never located", "position cleared"})
		self.assertEqual(self.names(only_ambiguous=1), {"ambiguous"})
		self.assertEqual(self.names(only_missing_admin_area=1), set(self.cameras))
		self.assertEqual(self.names(status="Maintenance"), {"ambiguous"})
		coverage = camera_coverage.execute({**self.filters, "only_missing_coordinates": 1})[1]
		self.assertEqual((coverage[0]["total_cameras"], coverage[0]["coordinate_coverage_pct"]), (2, 0))

	def test_the_reports_count_only_cameras_within_reach(self):
		elsewhere = make_area()
		make_camera(area=elsewhere)
		user = make_user("CAM Viewer")
		allow_only(user, "Camera Area", self.area)
		for person, visible in (("Administrator", 1), (user, 0)):
			frappe.set_user(person)
			for report, total in (
				(camera_coverage, "Total Cameras"),
				(camera_fleet_summary, "Total Cameras"),
				(geo_location_quality, "Cameras"),
			):
				with self.subTest(report=report.__name__, person=person):
					self.assertEqual(summary(report, self.filters)[total], 5)
					self.assertEqual(summary(report, {"camera_area": elsewhere})[total], visible)
