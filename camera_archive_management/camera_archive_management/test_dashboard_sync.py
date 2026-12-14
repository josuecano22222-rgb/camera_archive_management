from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase


class TestWorkspaceDashboardData(IntegrationTestCase):
	"""The workspace's chart blocks must resolve to real, readable chart documents."""

	def test_workspace_dashboard_charts_exist_and_are_readable(self):
		workspace = frappe.get_doc("Workspace", "Camera Archive Management")
		self.assertEqual(len(workspace.charts), 5)
		for row in workspace.charts:
			with self.subTest(chart=row.chart_name):
				self.assertTrue(frappe.db.exists("Dashboard Chart", row.chart_name))
				self.assertTrue(
					frappe.has_permission("Dashboard Chart", doc=row.chart_name),
					f"Dashboard Chart is not readable: {row.chart_name}",
				)

	def test_after_migrate_restores_missing_app_charts_from_the_fixture(self):
		from camera_archive_management.setup.dashboard import sync_dashboard_charts

		fixture_path = Path(
			frappe.get_app_path("camera_archive_management", "fixtures", "dashboard_chart.json")
		)
		fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
		with (
			patch.object(frappe.db, "exists", side_effect=lambda doctype, name: False),
			patch.object(frappe, "get_doc", return_value=Mock(insert=Mock())) as get_doc,
		):
			self.assertEqual(sync_dashboard_charts(), len(fixture))
		self.assertEqual(get_doc.call_count, len(fixture))
		self.assertTrue(
			all(call.kwargs.get("ignore_permissions") for call in get_doc.return_value.insert.call_args_list)
		)

	def test_after_migrate_restores_missing_workspace_chart_links(self):
		from camera_archive_management.setup.dashboard import sync_workspace_charts

		fixture_path = Path(
			frappe.get_app_path(
				"camera_archive_management",
				"camera_archive_management",
				"workspace",
				"camera_archive_management",
				"camera_archive_management.json",
			)
		)
		fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
		workspace = Mock(charts=[frappe._dict(chart_name=fixture["charts"][0]["chart_name"])])
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe, "get_doc", return_value=workspace),
		):
			self.assertEqual(sync_workspace_charts(), len(fixture["charts"]) - 1)
		self.assertEqual(workspace.append.call_count, len(fixture["charts"]) - 1)
		self.assertEqual(workspace.save.call_args.kwargs, {"ignore_permissions": True})
