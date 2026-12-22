from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.camera_archive_management.report.camera_activity_report import (
	camera_activity_report,
)
from camera_archive_management.camera_archive_management.report.vehicle_activity_report import (
	vehicle_activity_report,
)
from camera_archive_management.tests.factory import load_meta
from camera_archive_management.utils.reporting import add_limit_warning, take_limited_rows


class TestReportMetadataFilters(IntegrationTestCase):
	"""An empty metadata match must never turn off the report's event restriction."""

	def setUp(self):
		super().setUp()
		load_meta("Camera", "Camera Area", "CAM Vehicle", "Vehicle Type")

	def test_limited_rows_report_whether_the_result_was_truncated(self):
		self.assertEqual(take_limited_rows([1, 2, 3], 3), ([1, 2, 3], False))
		self.assertEqual(take_limited_rows([1, 2, 3, 4], 3), ([1, 2, 3], True))
		summary = []
		add_limit_warning(summary, 3, True)
		self.assertEqual(summary[0]["indicator"], "orange")
		self.assertEqual(summary[0]["value"], 3)

	def test_motion_event_log_is_a_permission_aware_script_report(self):
		root = Path(__file__).resolve().parent
		metadata = json.loads((root / "report" / "motion_event_log" / "motion_event_log.json").read_text())
		implementation = (root / "report" / "motion_event_log" / "motion_event_log.py").read_text()
		self.assertEqual(metadata["report_type"], "Script Report")
		self.assertNotIn("query", metadata)
		self.assertIn('frappe.get_list(\n\t\t"Motion Event"', implementation)

	def test_camera_activity_does_not_return_events_when_camera_filter_matches_none(self):
		event = frappe._dict(name="EV-OUTSIDE", camera="CAM-OUTSIDE", vehicle=None, motion_type="Entry")

		def get_list(doctype, **kwargs):
			if doctype == "Camera":
				self.assertEqual(kwargs["filters"], {"area": "Nonmatching Area", "status": "Inactive"})
				return []
			if doctype == "Motion Event":
				return [event]
			self.fail(f"Unexpected list query for {doctype}")

		with patch.object(frappe, "get_list", side_effect=get_list):
			_, data, _, _, summary = camera_activity_report.execute(
				{"camera_area": "Nonmatching Area", "status": "Inactive"}
			)
		self.assertEqual(data, [])
		self.assertEqual(summary[0]["value"], 0)

	def test_vehicle_activity_does_not_return_events_when_vehicle_filter_matches_none(self):
		event = frappe._dict(
			name="EV-OUTSIDE",
			vehicle="VEH-OUTSIDE",
			camera="CAM-1",
			motion_type="Entry",
			detected_at="2026-01-01 10:00:00",
			address_snapshot="outside scope",
		)

		def get_list(doctype, **kwargs):
			if doctype == "CAM Vehicle":
				self.assertEqual(
					kwargs["filters"], {"vehicle_type": "Nonmatching Type", "status": "Inactive"}
				)
				return []
			if doctype == "Motion Event":
				return [event]
			self.fail(f"Unexpected list query for {doctype}")

		with patch.object(frappe, "get_list", side_effect=get_list):
			_, data, _, _, summary = vehicle_activity_report.execute(
				{"vehicle_type": "Nonmatching Type", "status": "Inactive"}
			)
		self.assertEqual(data, [])
		self.assertEqual(summary[0]["value"], 0)
