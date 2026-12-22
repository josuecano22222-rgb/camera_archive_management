"""Movements on the map: time window, limits, order and corrected events."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import map as map_api
from camera_archive_management.api import natural_earth as natural_earth_api
from camera_archive_management.tests.factory import (
	amend_event,
	make_area,
	make_camera,
	make_event,
	make_vehicle,
	site_timezone,
)


class MapMovementTestCase(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")

	def movements(self, **arguments) -> list[str]:
		payload = map_api.map_payload(camera_status="all", **arguments)
		return [movement["name"] for movement in payload["movements"]]


class TestMapTimeWindow(MapMovementTestCase):
	"""``detected_at`` is stored in site time while the browser sends an instant in UTC."""

	def window(self, camera: str, start: str, end: str) -> list[str]:
		return self.movements(camera=camera, start=start, end=end)

	def test_last_24_hours_on_a_riyadh_site(self):
		camera = make_camera().name
		# 12:00 UTC is 15:00 in Riyadh, so this window is 14:59 to 15:01 a day later.
		newest = make_event(camera, "2026-03-02 14:59:00").name
		oldest = make_event(camera, "2026-03-01 15:01:00").name
		make_event(camera, "2026-03-01 14:59:00")
		make_event(camera, "2026-03-02 15:01:00")
		with site_timezone("Asia/Riyadh"):
			self.assertCountEqual(
				self.window(camera, "2026-03-01T12:00:00.000Z", "2026-03-02T12:00:00.000Z"),
				[newest, oldest],
			)

	def test_last_24_hours_on_a_new_york_site(self):
		camera = make_camera().name
		# 12:00 UTC is 07:00 in New York in winter.
		inside = make_event(camera, "2026-01-15 06:59:00").name
		make_event(camera, "2026-01-15 11:59:00")
		with site_timezone("America/New_York"):
			self.assertEqual(
				self.window(camera, "2026-01-14T12:00:00.000Z", "2026-01-15T12:00:00.000Z"), [inside]
			)

	def test_other_offsets_describe_the_same_instant(self):
		with site_timezone("Asia/Riyadh"):
			for value in ("2026-03-02T12:00:00Z", "2026-03-02T15:00:00+03:00", "2026-03-02T07:00:00-05:00"):
				self.assertEqual(map_api._parse_map_datetime(value), datetime(2026, 3, 2, 15, 0))

	def test_values_without_an_offset_are_site_time(self):
		with site_timezone("Asia/Riyadh"):
			self.assertEqual(map_api._parse_map_datetime("2026-03-02T10:00:00"), datetime(2026, 3, 2, 10, 0))
			self.assertEqual(
				map_api._parse_map_datetime("2026-03-02", end_of_day=True),
				datetime(2026, 3, 2, 23, 59, 59),
			)

	def test_the_repeated_hour_when_clocks_go_back_is_kept(self):
		# New York turned back from 02:00 to 01:00 on 2026-11-01, at 06:00 UTC.
		camera = make_camera().name
		first_pass = make_event(camera, "2026-11-01 01:50:00").name
		second_pass = make_event(camera, "2026-11-01 01:10:00").name
		with site_timezone("America/New_York"):
			# From 01:40 before the change until 01:20 after it.
			names = self.window(camera, "2026-11-01T05:40:00Z", "2026-11-01T06:20:00Z")
			self.assertCountEqual(names, [first_pass, second_pass])

	def test_the_skipped_hour_when_clocks_go_forward(self):
		with site_timezone("America/New_York"):
			self.assertEqual(map_api._parse_map_datetime("2026-03-08T06:59:00Z"), datetime(2026, 3, 8, 1, 59))
			self.assertEqual(map_api._parse_map_datetime("2026-03-08T07:00:00Z"), datetime(2026, 3, 8, 3, 0))


class TestMapLimits(MapMovementTestCase):
	def test_the_limit_keeps_the_newest_movements_and_says_so(self):
		camera = make_camera().name
		events = [make_event(camera, f"2026-02-0{day} 12:00:00").name for day in range(1, 6)]
		with patch.object(map_api, "MAX_EVENTS", 3):
			payload = map_api.map_payload(camera=camera)
		self.assertEqual([row["name"] for row in payload["movements"]], [events[4], events[3], events[2]])
		self.assertEqual(payload["truncated"], {"cameras": False, "movements": True})
		self.assertEqual(payload["limits"]["movements"], 3)

	def test_a_result_that_fits_exactly_is_not_reported_as_cut(self):
		camera = make_camera().name
		for day in range(1, 4):
			make_event(camera, f"2026-02-0{day} 12:00:00")
		with patch.object(map_api, "MAX_EVENTS", 3):
			payload = map_api.map_payload(camera=camera)
		self.assertEqual(len(payload["movements"]), 3)
		self.assertFalse(payload["truncated"]["movements"])

	def test_the_camera_limit_does_not_drop_movements(self):
		area = make_area()
		names = [make_camera(area=area).name for _ in range(4)]
		events = [make_event(name, "2026-02-01 12:00:00").name for name in names]
		with patch.object(map_api, "MAX_CAMERAS", 2):
			payload = map_api.map_payload(area=area)
		self.assertEqual(len(payload["cameras"]), 2)
		self.assertTrue(payload["truncated"]["cameras"])
		self.assertCountEqual([row["name"] for row in payload["movements"]], events)


class TestCorrectedEvents(MapMovementTestCase):
	"""An amended event leaves its cancelled original in the table."""

	def test_map_shows_a_corrected_event_once(self):
		vehicle = make_vehicle().name
		event = make_event(make_camera().name, "2026-02-01 12:00:00", vehicle=vehicle)
		amended = amend_event(event, motion_type="Exit")
		self.assertEqual(self.movements(vehicle=vehicle), [amended.name])
		# The original stays out of the map even when it is asked for by name.
		self.assertEqual(self.movements(event=event.name), [])

	def test_a_cancelled_event_without_correction_disappears(self):
		vehicle = make_vehicle().name
		event = make_event(make_camera().name, "2026-02-01 12:00:00", vehicle=vehicle)
		event.cancel()
		self.assertEqual(self.movements(vehicle=vehicle), [])

	def test_drafts_stay_visible(self):
		vehicle = make_vehicle().name
		draft = make_event(make_camera().name, "2026-02-01 12:00:00", vehicle=vehicle, submit=False)
		self.assertEqual(self.movements(vehicle=vehicle), [draft.name])

	def test_list_map_counts_a_corrected_event_once(self):
		vehicle = make_vehicle().name
		event = make_event(make_camera().name, "2026-02-01 12:00:00", vehicle=vehicle)
		amended = amend_event(event)
		payload = map_api.get_custom_map_coords("Motion Event", filters={"name": amended.name})
		self.assertEqual(payload["features"][0]["properties"]["vehicle_movement_count"], 1)

	def test_country_overlay_counts_a_corrected_event_once(self):
		camera = make_camera().name
		amend_event(make_event(camera, "2026-02-01 12:00:00"))
		counts = natural_earth_api._movement_country_counts({camera: "NL"})
		self.assertEqual(counts, {"NL": 1})
