"""Install app-owned Number Cards and repair Dashboard Chart fixtures during migrate."""

from __future__ import annotations

import glob
import json
import os
from pathlib import Path

import frappe


def sync_number_cards() -> int:
	"""Idempotently import standard Number Card JSON during migrate.

	Frappe v16's module importer (verified against v16.62.2 ``IMPORTABLE_DOCTYPES``)
	still does not walk a non-core app's ``number_card`` folder. Siraj-Research
	solves this by importing the app-owned records from an ``after_migrate`` hook;
	follow the same pattern rather than making the cards site fixtures.
	``force=1`` makes app updates authoritative while repeated migrations stay
	safe by record name.
	"""
	from frappe.modules.import_file import import_file_by_path

	base = frappe.get_app_path("camera_archive_management", "camera_archive_management")
	paths = sorted(glob.glob(os.path.join(base, "number_card", "*", "*.json")))
	for path in paths:
		import_file_by_path(path, force=1, ignore_version=True)

	frappe.logger().info("Camera Archive Management Number Cards synchronized: %s", len(paths))
	return len(paths)


def sync_dashboard_charts() -> int:
	"""Restore app-owned Dashboard Charts missing from existing/migrated sites.

	Dashboard Chart fixtures are the canonical source. Frappe's fixture importer is
	still used for normal synchronization; this additive after-migrate pass repairs
	only absent records, which otherwise make Workspace chart blocks resolve to
	empty wrappers. Existing chart customizations are left intact.
	"""
	path = frappe.get_app_path("camera_archive_management", "fixtures", "dashboard_chart.json")
	charts = json.loads(Path(path).read_text(encoding="utf-8"))

	created = 0
	for values in charts:
		name = values.get("name") or values.get("chart_name")
		if not name or frappe.db.exists("Dashboard Chart", name):
			continue
		frappe.get_doc(values).insert(ignore_permissions=True)
		created += 1

	frappe.logger().info("Camera Archive Management Dashboard Charts restored: %s", created)
	return created


def workspace_file() -> Path:
	return Path(
		frappe.get_app_path(
			"camera_archive_management",
			"camera_archive_management",
			"workspace",
			"camera_archive_management",
			"camera_archive_management.json",
		)
	)


def sync_workspace_charts() -> int:
	"""Restore missing Workspace chart links from the shipped Workspace JSON."""
	fixture = json.loads(workspace_file().read_text(encoding="utf-8"))
	if not frappe.db.exists("Workspace", fixture["name"]):
		return 0

	workspace = frappe.get_doc("Workspace", fixture["name"])
	present = {row.chart_name for row in workspace.charts}
	added = 0
	for row in fixture.get("charts", []):
		if row["chart_name"] in present:
			continue
		workspace.append("charts", {"chart_name": row["chart_name"], "label": row["label"]})
		present.add(row["chart_name"])
		added += 1

	if added:
		workspace.save(ignore_permissions=True)
	frappe.logger().info("Camera Archive Management Workspace charts restored: %s", added)
	return added


def repair_workspace_chart_blocks() -> int:
	"""Let the chart blocks of an edited 1.x layout find their charts.

	Frappe looks up the chart of a block by its label. Version 1.x wrote the name of the Dashboard
	Chart into the block instead, so the charts stayed invisible.
	"""
	name = "Camera Archive Management"
	if not frappe.db.exists("Workspace", name):
		return 0
	workspace = frappe.get_doc("Workspace", name)
	labels = {row.chart_name: row.label for row in workspace.charts}
	content = json.loads(workspace.content or "[]")
	repaired = 0
	for block in content:
		chart = block.get("data", {}).get("chart_name")
		if block.get("type") == "chart" and chart in labels and chart not in labels.values():
			block["data"]["chart_name"] = labels[chart]
			repaired += 1
	if repaired:
		workspace.content = json.dumps(content)
		workspace.save(ignore_permissions=True)
	return repaired
