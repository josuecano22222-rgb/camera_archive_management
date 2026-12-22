"""Counts in the movement reports: corrected events, large archives and permissions."""

from __future__ import annotations

import random
from datetime import datetime, timedelta

import frappe
from frappe.desk.doctype.number_card.number_card import get_result
from frappe.tests import IntegrationTestCase

from camera_archive_management.camera_archive_management.report.area_security_overview import (
	area_security_overview,
)
from camera_archive_management.camera_archive_management.report.camera_activity_report import (
	camera_activity_report,
)
from camera_archive_management.camera_archive_management.report.motion_event_log import motion_event_log
from camera_archive_management.camera_archive_management.report.unidentified_movement_report import (
	unidentified_movement_report,
)
from camera_archive_management.camera_archive_management.report.vehicle_activity_report import (
	vehicle_activity_report,
)
from camera_archive_management.camera_archive_management.report.vehicle_movement_timeline import (
	vehicle_movement_timeline,
)
from camera_archive_management.setup.dashboard import sync_number_cards
from camera_archive_management.tests.factory import (
	allow_only,
	amend_event,
	make_area,
	make_camera,
	make_event,
	make_user,
	make_vehicle,
)
from camera_archive_management.utils.movement_statistics import movement_statistics
from camera_archive_management.utils.reporting import movement_filters


def bulk_events(rows: list[dict]) -> None:
	"""Insert submitted events directly, because thousands of form saves take minutes."""
	fields = ["name", "docstatus", "creation", "camera", "vehicle", "motion_type", "detected_at"]
	stamp = frappe.generate_hash(length=8)
	frappe.db.bulk_insert(
		"Motion Event",
		fields,
		[
			(
				f"BULK-{stamp}-{index}",
				row.get("docstatus", 1),
				"2026-01-01 00:00:00",
				row["camera"],
				row.get("vehicle"),
				row.get("motion_type", "Entry"),
				row["detected_at"],
			)
			for index, row in enumerate(rows)
		],
	)


def summary(result) -> dict:
	return {entry["label"]: entry["value"] for entry in result[4]}


class MovementReportTestCase(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")


class TestCorrectedEventsInReports(MovementReportTestCase):
	def test_every_report_counts_a_corrected_event_once(self):
		area = make_area()
		camera = make_camera(area=area).name
		vehicle = make_vehicle().name
		amended = amend_event(make_event(camera, "2026-02-01 12:00:00", vehicle=vehicle), motion_type="Exit")

		row = camera_activity_report.execute({"camera": camera})[1][0]
		self.assertEqual((row["total_events"], row["entries"], row["exits"]), (1, 0, 1))
		row = vehicle_activity_report.execute({"vehicle": vehicle})[1][0]
		self.assertEqual((row["total_events"], row["entries"], row["exits"]), (1, 0, 1))
		row = area_security_overview.execute({"camera_area": area})[1][0]
		self.assertEqual((row["total_events"], row["entries"], row["exits"]), (1, 0, 1))
		names = [row["name"] for row in vehicle_movement_timeline.execute({"vehicle": vehicle})[1]]
		self.assertEqual(names, [amended.name])
		names = [row["name"] for row in motion_event_log.execute({"vehicle": vehicle})[1]]
		self.assertEqual(names, [amended.name])

	def test_an_event_identified_by_a_correction_is_no_longer_unidentified(self):
		camera = make_camera().name
		event = make_event(camera, "2026-02-01 12:00:00")
		self.assertEqual(len(unidentified_movement_report.execute({"camera": camera})[1]), 1)
		amend_event(event, vehicle=make_vehicle().name)
		self.assertEqual(unidentified_movement_report.execute({"camera": camera})[1], [])

	def test_the_movements_number_card_leaves_out_cancelled_events(self):
		sync_number_cards()
		card = frappe.get_doc("Number Card", "Recorded Movements")
		filters = frappe.parse_json(card.filters_json)
		before = get_result(card.as_dict(), filters)
		amend_event(make_event(make_camera().name, "2026-02-01 12:00:00"))
		self.assertEqual(get_result(card.as_dict(), filters), before + 1)


class TestLargeMovementArchive(MovementReportTestCase):
	"""More events than the reports used to read (20,000) before they applied their filters."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.quiet_area, cls.busy_area = make_area(), make_area()
		cls.quiet_camera = make_camera(area=cls.quiet_area).name
		cls.busy_camera = make_camera(area=cls.busy_area).name
		cls.quiet_vehicle, cls.busy_vehicle = make_vehicle().name, make_vehicle().name
		start = datetime(2026, 5, 1)
		bulk_events(
			[
				{
					"camera": cls.busy_camera,
					"vehicle": cls.busy_vehicle,
					"motion_type": "Entry" if index % 2 else "Exit",
					"detected_at": start + timedelta(seconds=index),
				}
				for index in range(21000)
			]
			+ [
				{
					"camera": cls.quiet_camera,
					"vehicle": cls.quiet_vehicle,
					"detected_at": f"2026-04-0{day} 08:00:00",
				}
				for day in (1, 2, 3)
			]
		)

	def test_older_events_of_a_quiet_camera_are_counted(self):
		result = camera_activity_report.execute({"camera_area": self.quiet_area})
		self.assertEqual(result[1][0]["total_events"], 3)
		self.assertEqual(str(result[1][0]["last_event"]), "2026-04-03 08:00:00")
		self.assertNotIn("Partial Results (limit 20000)", summary(result))

	def test_all_events_of_a_busy_camera_are_counted(self):
		row = camera_activity_report.execute({"camera": self.busy_camera})[1][0]
		self.assertEqual((row["total_events"], row["entries"], row["exits"]), (21000, 10500, 10500))
		self.assertEqual((row["unique_vehicles"], row["unidentified_events"]), (1, 0))

	def test_vehicle_and_area_totals_are_complete(self):
		rows = {row["vehicle"]: row for row in vehicle_activity_report.execute({})[1]}
		self.assertEqual(rows[self.quiet_vehicle]["total_events"], 3)
		self.assertEqual(rows[self.quiet_vehicle]["last_camera"], self.quiet_camera)
		self.assertEqual(rows[self.busy_vehicle]["total_events"], 21000)

		result = area_security_overview.execute({})
		rows = {row["camera_area"]: row for row in result[1]}
		self.assertEqual(rows[self.quiet_area]["total_events"], 3)
		self.assertEqual(rows[self.busy_area]["total_events"], 21000)
		self.assertGreaterEqual(summary(result)["Events"], 21003)

	def test_the_date_filter_covers_whole_days(self):
		filters = {"camera": self.quiet_camera, "from_date": "2026-04-02", "to_date": "2026-04-03"}
		self.assertEqual(camera_activity_report.execute(filters)[1][0]["total_events"], 2)


class TestMovementStatistics(MovementReportTestCase):
	def test_the_database_counts_like_a_loop_over_the_events(self):
		"""Compare with a plain count over random events, including blank and missing values."""
		randomizer = random.Random(20261221)
		areas = [make_area(), make_area(), None]
		cameras = {make_camera(area=area).name: area for area in areas for _ in range(2)}
		vehicles = [make_vehicle().name for _ in range(4)] + [None, ""]
		events = [
			{
				"camera": randomizer.choice(list(cameras)),
				"vehicle": randomizer.choice(vehicles),
				"motion_type": randomizer.choice(["Entry", "Exit"]),
				"detected_at": datetime(2026, 6, 1) + timedelta(minutes=randomizer.randrange(5000)),
				"docstatus": randomizer.choice([0, 1, 1, 2]),
			}
			for _ in range(600)
		]
		bulk_events(events)
		filters = {**movement_filters(None, None), "camera": ["in", list(cameras)]}
		keys = {
			"camera": lambda event: event["camera"],
			"vehicle": lambda event: event["vehicle"] or "",
			"area": lambda event: cameras[event["camera"]] or "",
			None: lambda event: "",
		}
		for group_by, key in keys.items():
			expected = {}
			for event in events:
				if event["docstatus"] < 2:
					expected.setdefault(key(event), []).append(event)
			statistics = movement_statistics(filters, group_by)
			self.assertEqual(set(statistics), set(expected), group_by)
			for name, group in expected.items():
				self.assertEqual(
					statistics[name],
					{
						"total_events": len(group),
						"entries": sum(event["motion_type"] == "Entry" for event in group),
						"exits": sum(event["motion_type"] == "Exit" for event in group),
						"identified_events": sum(bool(event["vehicle"]) for event in group),
						"unique_vehicles": len({event["vehicle"] for event in group if event["vehicle"]}),
						"unique_cameras": len({event["camera"] for event in group}),
						"last_event": max(event["detected_at"] for event in group),
					},
				)

	def test_no_events_give_zero_totals(self):
		statistics = movement_statistics({"camera": "no such camera"})[""]
		self.assertEqual((statistics.total_events, statistics.entries, statistics.exits), (0, 0, 0))
		self.assertEqual(movement_statistics({"camera": "no such camera"}, "camera"), {})

	def test_the_area_filter_ignores_case_like_the_database(self):
		area = make_area()
		for place in (area, make_area()):
			make_event(make_camera(area=place).name, "2026-02-01 12:00:00")
		for spelling in (area, area.lower(), area.upper(), f"{area} "):
			with self.subTest(spelling=spelling):
				rows = area_security_overview.execute({"camera_area": spelling})[1]
				counts = [(row["camera_area"], row["total_cameras"], row["total_events"]) for row in rows]
				self.assertEqual(counts, [(area, 1, 1)])

	def test_the_last_place_of_a_vehicle_comes_from_its_latest_event(self):
		first, last = make_camera(address="First"), make_camera(address="Last")
		vehicle, other = make_vehicle().name, make_vehicle().name
		make_event(last.name, "2026-02-03 12:00:00", vehicle=vehicle)
		make_event(first.name, "2026-02-02 12:00:00", vehicle=vehicle)
		# Another vehicle passed the first camera at exactly the same moment.
		make_event(first.name, "2026-02-03 12:00:00", vehicle=other)
		rows = {row["vehicle"]: row for row in vehicle_activity_report.execute({})[1]}
		self.assertEqual((rows[vehicle]["last_camera"], rows[vehicle]["last_address"]), (last.name, "Last"))
		self.assertEqual(rows[vehicle]["cameras_seen"], 2)
		self.assertEqual(rows[other]["last_camera"], first.name)


class TestReportPermissions(MovementReportTestCase):
	def test_counts_only_include_records_the_user_may_read(self):
		own_area, other_area = make_area(), make_area()
		own_camera = make_camera(area=own_area).name
		other_camera = make_camera(area=other_area).name
		vehicle = make_vehicle().name
		make_event(own_camera, "2026-02-01 12:00:00", vehicle=vehicle)
		make_event(other_camera, "2026-02-02 12:00:00", vehicle=vehicle)
		user = make_user("CAM Archive Manager")
		allow_only(user, "Camera", own_camera)
		frappe.set_user(user)

		rows = camera_activity_report.execute({})[1]
		self.assertEqual([(row["camera"], row["total_events"]) for row in rows], [(own_camera, 1)])
		row = vehicle_activity_report.execute({"vehicle": vehicle})[1][0]
		self.assertEqual((row["total_events"], row["last_camera"]), (1, own_camera))
		rows = {row["camera_area"]: row for row in area_security_overview.execute({})[1]}
		self.assertEqual(rows[own_area]["total_events"], 1)
		self.assertEqual((rows[other_area]["total_events"], rows[other_area]["total_cameras"]), (0, 0))

	def test_a_user_without_movement_access_gets_no_counts(self):
		frappe.set_user(make_user("Desk User"))
		with self.assertRaises(frappe.PermissionError):
			movement_statistics({})
