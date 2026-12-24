"""User Permissions limit people to a part of the archive, whichever way they look at it."""

from __future__ import annotations

import frappe
from frappe.permissions import add_permission
from frappe.tests import IntegrationTestCase
from frappe.utils.nestedset import NestedSetChildExistsError, NestedSetRecursionError

from camera_archive_management.api import map as map_api
from camera_archive_management.api.camera_bundle import (
	build_camera_bundle,
	export_camera_bundle,
	import_camera_bundle_content,
)
from camera_archive_management.camera_archive_management.report.area_security_overview import (
	area_security_overview,
)
from camera_archive_management.camera_archive_management.report.camera_activity_report import (
	camera_activity_report,
)
from camera_archive_management.camera_archive_management.report.motion_event_log import motion_event_log
from camera_archive_management.patches.v1_0 import rebuild_area_trees
from camera_archive_management.tests.factory import (
	allow_only,
	make_area,
	make_camera,
	make_dataset,
	make_event,
	make_user,
	unique,
)

DAY = {"from_date": "2026-02-01", "to_date": "2026-02-01"}
TREES = {"Camera Area": "parent_camera_area", "Geo Admin Area": "parent_area"}


def make_admin_area(dataset: str, parent: str | None = None) -> str:
	area = frappe.get_doc(
		{
			"doctype": "Geo Admin Area",
			"dataset": dataset,
			"code": unique("CODE"),
			"label": unique("Admin area"),
			"level": 1,
			"parent_area": parent,
		}
	)
	return area.insert(ignore_permissions=True).name


class RecordAccessTestCase(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.records: dict[str, str] = {}

	def add_camera(self, label: str, **values) -> str:
		"""Make a camera with one event. The results of the tests name them by their label."""
		camera = make_camera(address=f"Address of {label}", **values)
		self.records[camera.name] = label
		event = make_event(camera.name, "2026-02-01 12:00:00")
		self.records[event.name] = label
		return camera.name

	def labels(self, names) -> list[str]:
		return sorted(self.records[name] for name in names if name in self.records)

	def visible(self, user: str) -> dict[str, list[str]]:
		"""Return what this user finds in lists, single records, the map and the reports."""
		frappe.set_user(user)
		cameras = [name for name in self.records if name.startswith("CAM-")]
		events = [name for name in self.records if name.startswith("MOT-")]
		payload = map_api.map_payload(start="2026-02-01", end="2026-02-01")
		activity = camera_activity_report.execute(dict(DAY))[1]
		log = motion_event_log.execute(dict(DAY))[1]
		found = {
			"camera list": frappe.get_list("Camera", {"name": ["in", cameras]}, pluck="name"),
			"event list": frappe.get_list("Motion Event", {"name": ["in", events]}, pluck="name"),
			"camera records": [name for name in cameras if frappe.has_permission("Camera", "read", name)],
			"event records": [name for name in events if frappe.has_permission("Motion Event", "read", name)],
			"map cameras": [row["name"] for row in payload["cameras"]],
			"map movements": [row["name"] for row in payload["movements"]],
			"activity report": [row["camera"] for row in activity if row.get("total_events")],
			"event log": [row["name"] for row in log],
		}
		frappe.set_user("Administrator")
		return {key: self.labels(names) for key, names in found.items()}

	def assert_sees(self, user: str, *labels: str) -> None:
		for place, found in self.visible(user).items():
			with self.subTest(place=place):
				self.assertEqual(found, sorted(labels))


class TestAreaAccess(RecordAccessTestCase):
	def setUp(self):
		super().setUp()
		self.north = make_area(is_group=1)
		self.harbour = make_area(parent=self.north, is_group=1)
		self.quay = make_area(parent=self.harbour)
		self.south = make_area(is_group=1)
		for label in ("north", "harbour", "quay", "south"):
			self.add_camera(label, area=getattr(self, label))
		self.user = make_user("CAM Viewer")

	def test_an_area_includes_the_areas_below_it(self):
		allow_only(self.user, "Camera Area", self.north)
		self.assert_sees(self.user, "harbour", "north", "quay")

	def test_an_area_does_not_include_the_one_above_it(self):
		allow_only(self.user, "Camera Area", self.quay)
		self.assert_sees(self.user, "quay")

	def test_descendants_can_be_left_out(self):
		allow_only(self.user, "Camera Area", self.north)
		frappe.db.set_value("User Permission", {"user": self.user}, "hide_descendants", 1)
		frappe.cache.hdel("user_permissions", self.user)
		self.assert_sees(self.user, "north")

	def test_people_without_limits_see_everything(self):
		self.assert_sees(self.user, "harbour", "north", "quay", "south")

	def test_a_moved_area_changes_the_access_at_once(self):
		allow_only(self.user, "Camera Area", self.north)
		self.assert_sees(self.user, "harbour", "north", "quay")
		harbour = frappe.get_doc("Camera Area", self.harbour)
		harbour.parent_camera_area = self.south
		harbour.save(ignore_permissions=True)
		self.assert_sees(self.user, "north")

	def test_a_new_area_is_included_at_once(self):
		allow_only(self.user, "Camera Area", self.north)
		self.assert_sees(self.user, "harbour", "north", "quay")
		self.add_camera("pier", area=make_area(parent=self.north))
		self.assert_sees(self.user, "harbour", "north", "pier", "quay")

	def test_area_names_with_special_characters(self):
		area = make_area()
		name = frappe.rename_doc("Camera Area", area, f'100% "B" O\'Neil \\ {area}', force=True)
		self.add_camera("special", area=name)
		allow_only(self.user, "Camera Area", name)
		self.assert_sees(self.user, "special")

	def test_the_area_report_covers_the_same_areas(self):
		allow_only(self.user, "Camera Area", self.north)
		frappe.set_user(self.user)
		rows = area_security_overview.execute(dict(DAY))[1]
		events = {row["camera_area"]: row["total_events"] for row in rows}
		self.assertEqual([events.get(area) for area in (self.north, self.harbour, self.quay)], [1, 1, 1])
		self.assertNotIn(self.south, events)

	def test_nearby_cameras_elsewhere_stay_hidden_on_the_map(self):
		inside = make_camera(latitude="-70.1", longitude="-40.1", area=self.north)
		neighbour = make_camera(latitude="-70.1001", longitude="-40.1", area=self.quay)
		outside = make_camera(latitude="-70.1", longitude="-40.1001", area=self.south)
		event = make_event(inside.name, "2026-02-01 12:00:00")
		self.assertEqual({row.camera for row in event.nearby_cameras}, {neighbour.name, outside.name})

		def nearby(user: str) -> set[str]:
			frappe.set_user(user)
			payload = map_api.map_payload(event=event.name)
			return {row["camera"] for row in payload["movements"][0]["nearby_cameras"]}

		self.assertEqual(nearby(self.user), {neighbour.name, outside.name})
		allow_only(self.user, "Camera Area", self.north)
		self.assertEqual(nearby(self.user), {neighbour.name})

	def test_an_operator_can_finish_an_event_near_another_area(self):
		"""The list of nearby cameras informs the operator. It must not take the event away."""
		border = make_camera(latitude="-70.2", longitude="-40.2", area=self.north)
		outside = make_camera(latitude="-70.2", longitude="-40.2001", area=self.south)
		values = {"doctype": "Motion Event", "motion_type": "Entry", "detected_at": "2026-02-01 13:00:00"}
		for doctype, name in (("Camera Area", self.north), ("Camera", border.name)):
			with self.subTest(limited_by=doctype):
				operator = make_user("CAM Operator")
				allow_only(operator, doctype, name)
				frappe.set_user(operator)
				event = frappe.get_doc({**values, "camera": border.name}).insert()
				self.assertEqual([row.camera for row in event.nearby_cameras], [outside.name])
				event = frappe.get_doc("Motion Event", event.name)
				event.check_permission("read")
				event.submit()
				self.assertEqual(event.docstatus, 1)
				frappe.set_user("Administrator")

	def test_an_operator_works_inside_the_area_only(self):
		operator = make_user("CAM Operator")
		allow_only(operator, "Camera Area", self.north)
		cameras = {label: name for name, label in self.records.items() if name.startswith("CAM-")}
		values = {"doctype": "Motion Event", "motion_type": "Entry", "detected_at": "2026-02-01 13:00:00"}
		frappe.set_user(operator)
		frappe.get_doc({**values, "camera": cameras["quay"]}).insert()
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc({**values, "camera": cameras["south"]}).insert()

		area = {"doctype": "Camera Area", "area_name": unique("Test area")}
		frappe.get_doc({**area, "parent_camera_area": self.harbour}).insert()
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc(
				{**area, "area_name": unique("Test area"), "parent_camera_area": self.south}
			).insert()


class TestOtherLimits(RecordAccessTestCase):
	def test_a_geographic_area_includes_the_areas_below_it(self):
		dataset = make_dataset().name
		country = make_admin_area(dataset)
		province = make_admin_area(dataset, country)
		city = make_admin_area(dataset, province)
		for label, area in (
			("country", country),
			("province", province),
			("city", city),
			("abroad", make_admin_area(dataset)),
		):
			self.add_camera(label, geo_admin_area=area)
		user = make_user("CAM Viewer")
		allow_only(user, "Geo Admin Area", province)
		self.assert_sees(user, "city", "province")

	def test_events_follow_every_limit_on_their_camera(self):
		mine, other = (
			frappe.get_doc({"doctype": "Camera Account", "account_name": unique("Account")})
			.insert(ignore_permissions=True)
			.name
			for _number in range(2)
		)
		self.add_camera("mine", account=mine)
		self.add_camera("other", account=other)
		user = make_user("CAM Viewer")
		allow_only(user, "Camera Account", mine)
		self.assert_sees(user, "mine")

	def test_limits_on_unrelated_records_change_nothing(self):
		self.add_camera("first")
		self.add_camera("second")
		user = make_user("CAM Viewer")
		allow_only(user, "Role", "CAM Viewer")
		self.assert_sees(user, "first", "second")

	def test_a_role_that_reads_events_but_no_cameras_keeps_its_access(self):
		role = frappe.get_doc({"doctype": "Role", "role_name": unique("Event clerk")})
		role.insert(ignore_permissions=True)
		self.addCleanup(frappe.clear_cache, doctype="Motion Event")
		add_permission("Motion Event", role.name)
		self.add_camera("any")
		user = make_user(role.name)
		frappe.set_user(user)
		events = [name for name in self.records if name.startswith("MOT-")]
		self.assertEqual(frappe.get_list("Motion Event", {"name": ["in", events]}, pluck="name"), events)
		self.assertTrue(frappe.has_permission("Motion Event", "read", events[0]))


class TestBundleAccess(IntegrationTestCase):
	"""Importing a Camera bundle follows the same limits as the form."""

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.north, self.south = make_area(), make_area()
		self.operator = make_user("CAM Operator")
		allow_only(self.operator, "Camera Area", self.north)

	def test_a_bundle_needs_the_export_permission(self):
		camera = make_camera(area=self.north).name
		frappe.set_user(make_user("CAM Operator"))
		self.addCleanup(frappe.set_user, "Administrator")
		with self.assertRaises(frappe.PermissionError):
			export_camera_bundle(camera)
		frappe.set_user("Administrator")
		frappe.set_user(make_user("CAM Viewer"))
		export_camera_bundle(camera)
		self.assertTrue(frappe.local.response.filecontent)
		self.assertTrue(frappe.db.exists("CAM Export Log", {"reference_name": camera}))

	def test_a_new_camera_stays_inside_the_area(self):
		inside = build_camera_bundle(make_camera(area=self.north).name)
		outside = build_camera_bundle(make_camera(area=self.south).name)
		frappe.set_user(self.operator)
		created = import_camera_bundle_content(inside)
		self.assertEqual(frappe.db.get_value("Camera", created, "area"), self.north)
		count = frappe.db.count("Camera")
		with self.assertRaises(frappe.PermissionError):
			import_camera_bundle_content(outside)
		self.assertEqual(frappe.db.count("Camera"), count)

	def test_an_import_cannot_move_a_camera_out_of_the_area(self):
		camera = make_camera(area=self.south)
		bundle = build_camera_bundle(camera.name)
		camera.area = self.north
		camera.save(ignore_permissions=True)
		frappe.set_user(self.operator)
		with self.assertRaises(frappe.PermissionError):
			import_camera_bundle_content(bundle, camera.name)
		self.assertEqual(frappe.db.get_value("Camera", camera.name, "area"), self.north)


class TestAreaTrees(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.dataset = make_dataset().name

	def make(self, doctype: str, parent: str | None = None) -> str:
		if doctype == "Camera Area":
			return make_area(parent=parent, is_group=1)
		return make_admin_area(self.dataset, parent)

	def forget_tree(self, doctype: str) -> None:
		"""Leave the table as version 2.2.0 did, which never filled these fields."""
		table = frappe.qb.DocType(doctype)
		frappe.qb.update(table).set(table.lft, 0).set(table.rgt, 0).set(table.old_parent, None).run()

	def below(self, doctype: str, name: str) -> set[str]:
		return set(frappe.db.get_descendants(doctype, name))

	def test_the_patch_builds_the_trees_of_an_older_version(self):
		for doctype in TREES:
			with self.subTest(doctype=doctype):
				top = self.make(doctype)
				middle = self.make(doctype, top)
				leaf, second_leaf = self.make(doctype, middle), self.make(doctype, middle)
				self.forget_tree(doctype)
				self.assertEqual(self.below(doctype, top), set())
				for _run in range(2):
					rebuild_area_trees.execute()
					self.assertEqual(self.below(doctype, top), {middle, leaf, second_leaf})
					self.assertEqual(self.below(doctype, middle), {leaf, second_leaf})
				other = self.make(doctype)
				self.assertEqual(self.below(doctype, other), set())
				self.assertEqual(self.below(doctype, top), {middle, leaf, second_leaf})

	def test_the_patch_names_areas_that_no_top_level_area_leads_to(self):
		for doctype, parent_field in TREES.items():
			with self.subTest(doctype=doctype):
				good = self.make(doctype)
				first = self.make(doctype)
				second = self.make(doctype, first)
				orphan = self.make(doctype)
				self.forget_tree(doctype)
				frappe.db.set_value(doctype, first, parent_field, second)
				frappe.db.set_value(doctype, orphan, parent_field, "No such area")
				frappe.db.delete("Error Log")
				rebuild_area_trees.execute()
				logs = frappe.get_all("Error Log", fields=["method", "error"], limit=0)
				named = {log.method: log.error.splitlines() for log in logs}
				named = named[f"{doctype}: areas without a valid parent"]
				self.assertTrue({first, second, orphan}.issubset(named))
				self.assertNotIn(good, named)
				self.assertGreater(frappe.db.get_value(doctype, good, "rgt"), 0)

				# Correcting the parent in the form brings the area back into the tree.
				repaired = frappe.get_doc(doctype, orphan)
				repaired.set(parent_field, good)
				repaired.save(ignore_permissions=True)
				self.assertEqual(self.below(doctype, good), {orphan})
				frappe.db.set_value(doctype, first, parent_field, None)

	def test_an_area_cannot_lie_below_itself(self):
		for doctype, parent_field in TREES.items():
			with self.subTest(doctype=doctype):
				top = self.make(doctype)
				bottom = self.make(doctype, self.make(doctype, top))
				area = frappe.get_doc(doctype, top)
				area.set(parent_field, bottom)
				frappe.db.savepoint("before_loop")
				with self.assertRaises(NestedSetRecursionError):
					area.save(ignore_permissions=True)
				frappe.db.rollback(save_point="before_loop")

	def test_an_area_with_others_below_it_is_not_deleted(self):
		for doctype in TREES:
			with self.subTest(doctype=doctype):
				top = self.make(doctype)
				self.make(doctype, top)
				with self.assertRaises(NestedSetChildExistsError):
					frappe.delete_doc(doctype, top, ignore_permissions=True)

	def test_renaming_an_area_keeps_the_ones_below_it(self):
		top = make_area(is_group=1)
		middle = make_area(parent=top, is_group=1)
		leaf = make_area(parent=middle)
		renamed = frappe.rename_doc("Camera Area", middle, unique("Renamed area"), force=True)
		self.assertEqual(self.below("Camera Area", top), {renamed, leaf})
		self.assertEqual(self.below("Camera Area", renamed), {leaf})
