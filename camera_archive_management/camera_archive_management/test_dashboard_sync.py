from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.patches.v1_0 import replace_untouched_workspace
from camera_archive_management.setup.dashboard import repair_workspace_chart_blocks, workspace_file

NAME = "Camera Archive Management"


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


class TestWorkspaceOfAnOlderVersion(IntegrationTestCase):
	"""Version 1.x left a layout whose record looks newer than any file and whose charts do not show."""

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("workspace")
		self.addCleanup(frappe.clear_document_cache, "Workspace", NAME)
		self.addCleanup(frappe.db.rollback, save_point="workspace")
		workspace = frappe.get_doc("Workspace", NAME)
		self.shipped = json.loads(workspace.content)
		names = {row.label: row.chart_name for row in workspace.charts}
		blocks = [
			{"id": f"old{index}", "type": "chart", "data": {"chart_name": name, "col": 6}}
			for index, name in enumerate(names.values())
		]
		blocks.append({"id": "note", "type": "paragraph", "data": {"text": "Kept", "col": 12}})
		self.set_layout(blocks, creation="2030-01-01 10:00:00", modified="2030-01-01 10:00:00")

	def set_layout(self, blocks: list, **values) -> None:
		values["content"] = json.dumps(blocks)
		frappe.db.set_value("Workspace", NAME, values, update_modified=False)

	def blocks(self) -> list[dict]:
		return json.loads(frappe.db.get_value("Workspace", NAME, "content"))

	def hidden_charts(self) -> set[str]:
		labels = {row.label for row in frappe.get_doc("Workspace", NAME).charts}
		return {block["data"]["chart_name"] for block in self.blocks() if block["type"] == "chart"} - labels

	def test_an_untouched_layout_is_replaced(self):
		self.assertEqual(len(self.hidden_charts()), 5)
		replace_untouched_workspace.execute()
		self.assertEqual(self.blocks(), self.shipped)
		self.assertEqual(self.hidden_charts(), set())
		# From now on the dates are those of the file, so the next version can update it.
		file = json.loads(workspace_file().read_text(encoding="utf-8"))
		modified = frappe.db.get_value("Workspace", NAME, "modified")
		self.assertEqual(modified, frappe.utils.get_datetime(file["modified"]))

	def test_an_edited_layout_is_kept_and_its_charts_appear(self):
		frappe.db.set_value("Workspace", NAME, "modified", "2030-02-01 10:00:00", update_modified=False)
		replace_untouched_workspace.execute()
		self.assertEqual(len(self.hidden_charts()), 5)
		self.assertEqual(repair_workspace_chart_blocks(), 5)
		self.assertEqual(self.hidden_charts(), set())
		self.assertEqual([block["id"] for block in self.blocks()], [f"old{n}" for n in range(5)] + ["note"])

	def test_the_shipped_layout_needs_no_repair(self):
		self.set_layout(self.shipped)
		frappe.clear_document_cache("Workspace", NAME)
		self.assertEqual(repair_workspace_chart_blocks(), 0)
