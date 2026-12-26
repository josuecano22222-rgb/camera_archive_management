"""Every role can use the pages and reports that name it, and gets no more than that."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.desk.query_report import get_report_doc, run
from frappe.desk.search import search_link
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import map as map_api
from camera_archive_management.api import spatial
from camera_archive_management.tests.factory import (
	allow_only,
	make_area,
	make_camera,
	make_event,
	make_user,
	make_vehicle,
)

MODULE_ROOT = Path(__file__).parent
ROLES = ("CAM Viewer", "CAM Operator", "CAM Analyst", "CAM Archive Manager", "CAM Geo Administrator")
LINK_FILTER = re.compile(r'fieldtype:\s*"Link",\s*options:\s*"([^"]+)"')


def doctype_definition(name: str) -> dict:
	folder = name.lower().replace(" ", "_")
	return json.loads((MODULE_ROOT / "doctype" / folder / f"{folder}.json").read_text(encoding="utf-8"))


class TestRoleAccess(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.camera = make_camera(area=make_area())
		make_event(self.camera.name, "2026-02-01 12:00:00", vehicle=make_vehicle().name)
		self.users = {role: make_user(role) for role in ROLES}

	def listed(self, doctype: str) -> list[tuple[str, str]]:
		"""Return (record, role) for each role that a report or page of this app names."""
		records = frappe.get_all(doctype, {"module": "Camera Archive Management"}, pluck="name")
		rows = frappe.get_all(
			"Has Role",
			filters={"parenttype": doctype, "parent": ["in", records], "role": ["in", ROLES]},
			fields=["parent", "role"],
			order_by="parent asc, role asc",
			limit=0,
		)
		self.assertTrue(rows)
		return [(row.parent, row.role) for row in rows]

	def test_each_role_opens_every_report_that_names_it(self):
		for name, role in self.listed("Report"):
			with self.subTest(report=name, role=role):
				frappe.set_user(self.users[role])
				report = get_report_doc(name)
				self.assertTrue(frappe.has_permission(report.ref_doctype, "report"))
				if report.report_type == "Script Report":
					self.assertIn("result", run(name, filters={}, ignore_prepared_report=True))
				else:
					self.assertTrue(frappe.get_list(report.ref_doctype, limit=1))

	def test_each_role_can_use_the_filters_of_its_reports(self):
		for name, role in self.listed("Report"):
			folder = frappe.scrub(name)
			script = MODULE_ROOT / "report" / folder / f"{folder}.js"
			doctypes = LINK_FILTER.findall(script.read_text(encoding="utf-8")) if script.exists() else []
			for doctype in doctypes:
				with self.subTest(report=name, role=role, filter=doctype):
					frappe.set_user(self.users[role])
					search_link(doctype, "")

	def test_each_role_opens_every_page_that_names_it(self):
		for name, role in self.listed("Page"):
			with self.subTest(page=name, role=role):
				frappe.set_user(self.users[role])
				self.assertTrue(frappe.get_doc("Page", name).is_permitted())
				payload = map_api.map_payload(camera=self.camera.name)
				self.assertEqual([row["name"] for row in payload["cameras"]], [self.camera.name])
				self.assertEqual(len(payload["movements"]), 1)

	def test_geo_administrators_and_analysts_only_read_the_archive(self):
		for role in ("CAM Geo Administrator", "CAM Analyst"):
			for doctype in ("Camera", "Motion Event", "CAM Vehicle", "Camera Type"):
				with self.subTest(role=role, doctype=doctype):
					for action in ("write", "create", "delete", "submit", "share"):
						self.assertFalse(
							frappe.has_permission(doctype, action, user=self.users[role]), action
						)
			# Restricted Camera fields have permission level 1.
			levels = frappe.get_meta("Camera").get_permlevel_access("read", user=self.users[role])
			self.assertEqual(levels, [0])
		for action in ("read", "create", "write"):
			self.assertTrue(
				frappe.has_permission("CAM City", action, user=self.users["CAM Geo Administrator"])
			)
		self.assertTrue(frappe.has_permission("CAM City", "read", user=self.users["CAM Analyst"]))
		self.assertFalse(frappe.has_permission("CAM City", "write", user=self.users["CAM Analyst"]))

	def test_shipped_permissions_and_locality_catalogs(self):
		shipped = {
			json.loads(path.read_text(encoding="utf-8"))["name"]
			for path in MODULE_ROOT.glob("doctype/*/*.json")
		}
		self.assertNotIn("Camera Area", shipped)
		for doctype in ("CAM Governorate", "CAM City", "CAM Street"):
			definition = doctype_definition(doctype)
			roles = {row["role"]: row for row in definition["permissions"]}
			self.assertTrue(roles["CAM Viewer"].get("read"))
			self.assertFalse(roles["CAM Viewer"].get("write"))
			self.assertTrue(roles["CAM Geo Administrator"].get("write"))
			self.assertTrue(roles["System Manager"].get("write"))


class TestBulkLookupAccess(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.camera = make_camera()

	def queue(self, *names: str):
		with patch.object(frappe, "enqueue") as enqueue:
			spatial.queue_camera_resolution(json.dumps(names))
		return enqueue

	def test_a_geo_administrator_can_queue_it(self):
		frappe.set_user(make_user("CAM Geo Administrator"))
		self.assertEqual(self.queue(self.camera.name).call_args.kwargs["camera_names"], [self.camera.name])

	def test_other_roles_cannot_even_when_they_may_edit_cameras(self):
		frappe.set_user(make_user("CAM Archive Manager"))
		with self.assertRaises(frappe.PermissionError):
			self.queue(self.camera.name)

	def test_a_camera_out_of_reach_is_refused(self):
		user = make_user("CAM Geo Administrator")
		allow_only(user, "Camera", make_camera().name)
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			self.queue(self.camera.name)
