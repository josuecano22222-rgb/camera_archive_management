from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from camera_archive_management.tests.factory import (
	amend_event,
	make_area,
	make_camera,
	make_event,
	make_vehicle,
)


class TestMotionEvent(IntegrationTestCase):
	def test_snapshots_camera_location_and_keeps_it_immutable(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Snapshot test camera",
				"status": "Active",
				"importance": "Critical",
				"address": "Manual address",
				"latitude": "52.3",
				"longitude": "4.9",
				"location": '{"type":"Point","coordinates":[4.9,52.3]}',
				"camera_photos_json": "[]",
				"nearby_cameras": [],
			}
		).insert(ignore_permissions=True)
		event = frappe.get_doc(
			{
				"doctype": "Motion Event",
				"naming_series": "MOT-.#####",
				"camera": camera.name,
				"motion_type": "Entry",
				"detected_at": add_to_date(now_datetime(), days=-1),
			}
		).insert(ignore_permissions=True)

		self.assertEqual(event.address_snapshot, "Manual address")
		self.assertEqual(str(event.latitude_snapshot), "52.3")
		self.assertEqual(str(event.longitude_snapshot), "4.9")
		self.assertEqual(event.location_source_snapshot, "manual")
		self.assertEqual(event.location_snapshot, camera.location)
		self.assertEqual(event.importance, "Critical")
		original_location_snapshot = event.location_snapshot

		camera.latitude = "52.4"
		camera.longitude = "5.0"
		camera.location = '{"type":"Point","coordinates":[5.0,52.4]}'
		camera.save(ignore_permissions=True)
		event.reload()
		self.assertEqual(str(event.latitude_snapshot), "52.3")
		self.assertEqual(str(event.longitude_snapshot), "4.9")
		self.assertEqual(event.location_snapshot, original_location_snapshot)

		event.notes = "Additional description"
		event.save(ignore_permissions=True)
		event.latitude_snapshot = "52.4"
		with self.assertRaises(frappe.PermissionError):
			event.save(ignore_permissions=True)

	def test_event_captures_cameras_within_configured_alert_radius(self):
		settings = frappe.get_single("CAM Geo Settings")
		settings.enable_nearby_camera_alerts = 1
		settings.nearby_camera_radius = 200
		settings.save(ignore_permissions=True)

		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Nearby alert source camera",
				"status": "Active",
				"latitude": "-70.123",
				"longitude": "-40.456",
				"camera_photos_json": "[]",
			}
		).insert(ignore_permissions=True)
		nearby = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Nearby alert target camera",
				"status": "Active",
				"latitude": "-70.124",
				"longitude": "-40.456",
				"camera_photos_json": "[]",
			}
		).insert(ignore_permissions=True)

		event = frappe.get_doc(
			{
				"doctype": "Motion Event",
				"naming_series": "MOT-.#####",
				"camera": camera.name,
				"motion_type": "Entry",
				"detected_at": add_to_date(now_datetime(), days=-1),
			}
		).insert(ignore_permissions=True)

		nearby_rows = {row.camera: row for row in event.nearby_cameras}
		self.assertIn(nearby.name, nearby_rows)
		self.assertLessEqual(nearby_rows[nearby.name].distance_m, 200)
		self.assertFalse(nearby_rows[nearby.name].note)

	def test_event_includes_explicitly_connected_camera_even_outside_radius(self):
		settings = frappe.get_single("CAM Geo Settings")
		settings.enable_nearby_camera_alerts = 1
		settings.nearby_camera_radius = 100
		settings.save(ignore_permissions=True)

		source = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Connected alert source camera",
				"status": "Active",
				"latitude": "-70.123",
				"longitude": "-40.456",
				"camera_photos_json": "[]",
			}
		).insert(ignore_permissions=True)
		connected = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Connected camera outside radius",
				"status": "Active",
				"latitude": "-69.9",
				"longitude": "-40.456",
				"camera_photos_json": "[]",
				"nearby_cameras": [{"camera": source.name, "note": "Shared intersection"}],
			}
		).insert(ignore_permissions=True)

		event = frappe.get_doc(
			{
				"doctype": "Motion Event",
				"naming_series": "MOT-.#####",
				"camera": source.name,
				"motion_type": "Exit",
				"detected_at": add_to_date(now_datetime(), days=-1),
			}
		).insert(ignore_permissions=True)

		connected_rows = {row.camera: row for row in event.nearby_cameras}
		self.assertIn(connected.name, connected_rows)
		self.assertGreater(connected_rows[connected.name].distance_m, 100)
		self.assertEqual(connected_rows[connected.name].note, "Configured connection: Shared intersection")

	def test_explicit_importance_is_preserved_and_future_events_are_rejected(self):
		camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Importance and future-time test camera",
				"status": "Active",
				"importance": "Critical",
				"camera_photos_json": "[]",
			}
		).insert(ignore_permissions=True)
		past = add_to_date(now_datetime(), days=-1)
		event = frappe.get_doc(
			{
				"doctype": "Motion Event",
				"naming_series": "MOT-.#####",
				"camera": camera.name,
				"motion_type": "Entry",
				"detected_at": past,
				"importance": "Low",
			}
		).insert(ignore_permissions=True)
		self.assertEqual(event.importance, "Low")

		default_camera = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Default importance test camera",
				"status": "Active",
				"camera_photos_json": "[]",
			}
		).insert(ignore_permissions=True)
		default_event = frappe.get_doc(
			{
				"doctype": "Motion Event",
				"naming_series": "MOT-.#####",
				"camera": default_camera.name,
				"motion_type": "Entry",
				"detected_at": past,
			}
		).insert(ignore_permissions=True)
		default_importance = (
			frappe.db.get_single_value("CAM Geo Settings", "default_motion_importance") or "Medium"
		)
		self.assertEqual(default_event.importance, default_importance)

		future = frappe.get_doc(
			{
				"doctype": "Motion Event",
				"naming_series": "MOT-.#####",
				"camera": camera.name,
				"motion_type": "Exit",
				"detected_at": add_to_date(now_datetime(), seconds=60),
			}
		)
		with self.assertRaises(frappe.ValidationError):
			future.insert(ignore_permissions=True)
		self.assertFalse(frappe.db.exists("Motion Event", future.name))

	def test_event_includes_multiple_connected_cameras_outside_radius(self):
		settings = frappe.get_single("CAM Geo Settings")
		settings.enable_nearby_camera_alerts = 1
		settings.nearby_camera_radius = 100
		settings.save(ignore_permissions=True)

		source = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Multi-connected alert source camera",
				"status": "Active",
				"latitude": "-71.123",
				"longitude": "-41.456",
				"camera_photos_json": "[]",
			}
		).insert(ignore_permissions=True)
		connected_a = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Multi-connected peer A",
				"status": "Active",
				"latitude": "-70.9",
				"longitude": "-41.456",
				"camera_photos_json": "[]",
				"nearby_cameras": [{"camera": source.name, "note": "North approach"}],
			}
		).insert(ignore_permissions=True)
		connected_b = frappe.get_doc(
			{
				"doctype": "Camera",
				"naming_series": "CAM-.####",
				"camera_name": "Multi-connected peer B",
				"status": "Active",
				"latitude": "-70.8",
				"longitude": "-41.456",
				"camera_photos_json": "[]",
				"nearby_cameras": [{"camera": source.name, "note": "South approach"}],
			}
		).insert(ignore_permissions=True)

		event = frappe.get_doc(
			{
				"doctype": "Motion Event",
				"naming_series": "MOT-.#####",
				"camera": source.name,
				"motion_type": "Entry",
				"detected_at": add_to_date(now_datetime(), days=-1),
			}
		).insert(ignore_permissions=True)

		connected_rows = {row.camera: row for row in event.nearby_cameras}
		self.assertIn(connected_a.name, connected_rows)
		self.assertIn(connected_b.name, connected_rows)
		self.assertEqual(connected_rows[connected_a.name].note, "Configured connection: North approach")
		self.assertEqual(connected_rows[connected_b.name].note, "Configured connection: South approach")


class TestCorrectedMotionEvent(IntegrationTestCase):
	"""An event tells what its camera saw at that time, also after the event or camera changed."""

	def setUp(self):
		super().setUp()
		settings = frappe.get_single("CAM Geo Settings")
		settings.update({"enable_nearby_camera_alerts": 1, "nearby_camera_radius": 200})
		settings.save(ignore_permissions=True)

	def move(self, camera, latitude: str, longitude: str, **changes) -> None:
		camera.reload()
		camera.update({"latitude": latitude, "longitude": longitude, "location": None, **changes})
		camera.save(ignore_permissions=True)

	def test_amending_keeps_the_place_where_the_event_happened(self):
		first_area, second_area = make_area(), make_area()
		camera = make_camera(latitude="-60.1", longitude="-30.1", area=first_area, address="Old gate")
		neighbour = make_camera(latitude="-60.1001", longitude="-30.1")
		event = make_event(camera.name, "2026-02-01 12:00:00")
		self.assertEqual([row.camera for row in event.nearby_cameras], [neighbour.name])

		self.move(camera, "-61.5", "-31.5", city=second_area, address="New gate", camera_name="Moved camera")
		amended = amend_event(event, motion_type="Exit", vehicle=make_vehicle().name)

		self.assertEqual(amended.motion_type, "Exit")
		self.assertEqual((amended.latitude_snapshot, amended.longitude_snapshot), ("-60.1", "-30.1"))
		self.assertEqual(amended.camera_name_snapshot, event.camera_name_snapshot)
		self.assertEqual(amended.administrative_area_snapshot, first_area)
		self.assertEqual(amended.address_snapshot, "Old gate")
		self.assertEqual(amended.location_snapshot, event.location_snapshot)
		self.assertEqual([row.camera for row in amended.nearby_cameras], [neighbour.name])
		self.assertEqual(amended.nearby_cameras[0].distance_m, event.nearby_cameras[0].distance_m)

	def test_an_amendment_of_an_amendment_keeps_it_too(self):
		camera = make_camera(latitude="-60.2", longitude="-30.2")
		event = make_event(camera.name, "2026-02-01 12:00:00")
		self.move(camera, "-61.2", "-31.2")
		amended = amend_event(event)
		self.move(camera, "-62.2", "-32.2")
		self.assertEqual(amend_event(amended).latitude_snapshot, "-60.2")

	def test_an_amendment_cannot_bring_its_own_location(self):
		event = make_event(make_camera(latitude="-60.3").name, "2026-02-01 12:00:00")
		amended = amend_event(event, latitude_snapshot="10", address_snapshot="Somewhere else")
		self.assertEqual(amended.latitude_snapshot, "-60.3")
		self.assertEqual(amended.address_snapshot, event.address_snapshot)

	def test_amending_to_another_camera_describes_that_camera(self):
		wrong = make_camera(latitude="-60.4", longitude="-30.4", address="Wrong gate")
		make_camera(latitude="-60.4001", longitude="-30.4")
		right = make_camera(latitude="-50.4", longitude="-20.4", address="Right gate")
		neighbour = make_camera(latitude="-50.4001", longitude="-20.4")
		amended = amend_event(make_event(wrong.name, "2026-02-01 12:00:00"), camera=right.name)
		self.assertEqual(amended.latitude_snapshot, "-50.4")
		self.assertEqual(amended.address_snapshot, "Right gate")
		self.assertEqual(amended.camera_name_snapshot, right.camera_name)
		self.assertEqual([row.camera for row in amended.nearby_cameras], [neighbour.name])

	def test_a_duplicate_is_a_new_event_at_the_present_place(self):
		"""Duplicate, unlike Amend, leaves out ``no_copy`` fields."""
		camera = make_camera(latitude="-60.7", longitude="-30.7")
		make_camera(latitude="-60.7001", longitude="-30.7")
		event = make_event(camera.name, "2026-02-01 12:00:00")
		self.move(camera, "-51.7", "-21.7")
		neighbour = make_camera(latitude="-51.7001", longitude="-21.7")
		duplicate = frappe.copy_doc(event, ignore_no_copy=False).insert(ignore_permissions=True)
		self.assertEqual(duplicate.latitude_snapshot, "-51.7")
		self.assertEqual([row.camera for row in duplicate.nearby_cameras], [neighbour.name])

	def test_changing_the_camera_of_a_draft_describes_the_new_camera(self):
		first = make_camera(latitude="-60.5", longitude="-30.5", address="First gate")
		make_camera(latitude="-60.5001", longitude="-30.5")
		second = make_camera(latitude="-50.5", longitude="-20.5", address="Second gate")
		neighbour = make_camera(latitude="-50.5001", longitude="-20.5")
		draft = make_event(first.name, "2026-02-01 12:00:00", submit=False)
		draft.camera = second.name
		draft.save(ignore_permissions=True)
		draft.reload()
		self.assertEqual(draft.latitude_snapshot, "-50.5")
		self.assertEqual(draft.address_snapshot, "Second gate")
		self.assertEqual(draft.camera_name_snapshot, second.camera_name)
		self.assertEqual([row.camera for row in draft.nearby_cameras], [neighbour.name])

	def test_a_draft_keeps_its_snapshot_when_only_the_camera_record_changed(self):
		camera = make_camera(latitude="-60.6", longitude="-30.6")
		draft = make_event(camera.name, "2026-02-01 12:00:00", submit=False)
		self.move(camera, "-61.6", "-31.6")
		draft.notes = "Checked"
		draft.save(ignore_permissions=True)
		draft.submit()
		self.assertEqual(draft.latitude_snapshot, "-60.6")

	def test_the_camera_of_a_submitted_event_stays_fixed(self):
		event = make_event(make_camera().name, "2026-02-01 12:00:00")
		event.camera = make_camera().name
		with self.assertRaises(frappe.UpdateAfterSubmitError):
			event.save(ignore_permissions=True)
