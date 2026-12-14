"""Install app-owned Number Cards and repair Dashboard Chart fixtures during migrate."""

from __future__ import annotations

import glob
import json
import os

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
	with open(path, encoding="utf-8") as fixture_file:
		charts = json.load(fixture_file)

	created = 0
	for values in charts:
		name = values.get("name") or values.get("chart_name")
		if not name or frappe.db.exists("Dashboard Chart", name):
			continue
		frappe.get_doc(values).insert(ignore_permissions=True)
		created += 1

	frappe.logger().info("Camera Archive Management Dashboard Charts restored: %s", created)
	return created
