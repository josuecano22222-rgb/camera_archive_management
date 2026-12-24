"""The two reports that tell where cameras and facts are missing."""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.camera_archive_management.report.camera_data_quality import (
	camera_data_quality,
)
from camera_archive_management.camera_archive_management.report.coverage_gap_report import (
	coverage_gap_report,
)
from camera_archive_management.tests.factory import make_area, make_camera


class TestCoverageReports(IntegrationTestCase):
	def setUp(self):
		self.area = make_area()
		doc = frappe.get_doc("Camera Area", getattr(self.area, "name", self.area))
		doc.area_geometry = frappe.as_json(
			{
				"type": "Polygon",
				"coordinates": [
					[[20.0, 10.0], [20.002, 10.0], [20.002, 10.002], [20.0, 10.002], [20.0, 10.0]]
				],
			}
		)
		doc.append("coverage_targets", {"target_type": "Gate", "latitude": "10.0002", "longitude": "20.0002"})
		doc.append("coverage_targets", {"target_type": "Yard", "latitude": "10.0018", "longitude": "20.0018"})
		doc.append("coverage_targets", {"target_type": "Road"})
		doc.save()
		self.area = doc.name
		self.camera = make_camera(
			area=self.area,
			latitude="10.0001",
			longitude="20.0001",
			fov_enabled=1,
			fov_shape="360",
			view_range_m=50,
		)

	def test_gap_report_separates_seen_missed_and_unplaced_targets(self):
		_columns, rows, _message, chart, summary = coverage_gap_report.execute({"camera_area": self.area})
		self.assertEqual([row["result"] for row in rows[1:]], ["Covered", "Not covered", "No position"])
		self.assertTrue(0 < rows[0]["covered_pct"] < 100)
		self.assertEqual([row["value"] for row in summary], [1, 1, 1])
		self.assertEqual(chart["data"]["labels"], [self.area])

		only = coverage_gap_report.execute({"camera_area": self.area, "only_gaps": 1})[1]
		self.assertNotIn("Covered", [row["result"] for row in only])

	def test_gap_report_finds_areas_without_a_filter(self):
		rows = coverage_gap_report.execute({})[1]
		self.assertIn(self.area, {row["area"] for row in rows})

	def test_quality_report_names_what_is_missing(self):
		bare = make_camera(area=self.area, latitude="", longitude="")
		rows = camera_data_quality.execute({"camera_area": self.area})[1]
		problems = {row["camera"]: row["problems"] for row in rows}
		self.assertIn("No coordinates", problems[bare.name])
		self.assertIn("Field of view not verified", problems[self.camera.name])
		self.assertNotIn("No coordinates", problems[self.camera.name])

		rows = camera_data_quality.execute({"camera_area": self.area, "problem": "view"})[1]
		self.assertEqual([row["camera"] for row in rows], [bare.name])
