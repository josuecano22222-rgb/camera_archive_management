"""Event entry and import, tracks, suggestions, incident cases, legal hold and the export log."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from camera_archive_management.api import camera_table, cases, events, map_views
from camera_archive_management.tests.factory import (
	allow_only,
	make_area,
	make_camera,
	make_event,
	make_user,
	make_vehicle,
	unique,
)
from camera_archive_management.utils.settings import DEFAULTS


def make_case(*exhibits, **values):
	return frappe.get_doc(
		{
			"doctype": "Camera Incident Case",
			"title": unique("Test case"),
			"status": "Open",
			"severity": "Medium",
			"exhibits": list(exhibits),
			**values,
		}
	).insert()


class Base(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		# The tests of a class share one transaction, and these count what is at one place.
		frappe.db.savepoint("one_test")
		self.addCleanup(frappe.db.rollback, save_point="one_test")
		# An administrator may have changed these on the site that runs the tests.
		for field, value in DEFAULTS.items():
			frappe.db.set_single_value("CAM Geo Settings", field, value)
		self.addCleanup(frappe.clear_document_cache, "CAM Geo Settings")
		self.addCleanup(frappe.set_user, "Administrator")


class TestEvents(Base):
	def csv(self, *lines: str) -> str:
		return "\n".join(["Camera,Date,Type,Plate,People", *lines])

	def test_the_preview_names_every_problem_and_saves_nothing(self):
		camera, vehicle = make_camera(), make_vehicle(vehicle_number=unique("P"))
		content = self.csv(
			f"{camera.camera_name},2026-01-02 10:00,Entry,{vehicle.vehicle_number},2",
			f"{camera.name},2026-01-02 10:00,entry,{vehicle.name},2",
			"Nowhere,2026-01-02 10:00,Entry,,",
			f"{camera.name},02/01/2026,Sideways,XX,many",
			f"{camera.name},2999-01-01,Exit,,",
		)
		before = frappe.db.count("Motion Event")
		result = events.preview_event_import(content)
		self.assertEqual((result["total"], result["ready"], result["duplicates"]), (5, 1, 1))
		self.assertEqual([len(row["errors"]) for row in result["rows"]], [0, 0, 1, 4, 1])
		self.assertEqual(frappe.db.count("Motion Event"), before)
		self.assertRaises(frappe.ValidationError, events.import_events, content)
		done = events.import_events(content, skip_errors=1)
		self.assertEqual((done["created"], done["skipped"]), (1, 4))
		event = frappe.get_doc("Motion Event", done["names"][0])
		self.assertEqual(
			(event.event_source, event.vehicle, event.person_count), ("Imported", vehicle.name, 2)
		)
		# The same file again adds nothing.
		self.assertEqual(events.import_events(content, skip_errors=1)["created"], 0)

	def test_import_needs_the_right_to_create_events(self):
		frappe.set_user(make_user("CAM Viewer"))
		self.assertRaises(frappe.PermissionError, events.preview_event_import, self.csv("x,y,z,,"))

	def test_a_sequence_gets_one_track_and_events_can_be_regrouped(self):
		first, second = make_camera(), make_camera(latitude="52.31")
		frappe.set_user(make_user("CAM Operator"))
		result = events.create_sequence(
			[
				{"camera": second.name, "motion_type": "Exit", "detected_at": "2026-01-02 10:05:00"},
				{"camera": first.name, "motion_type": "Entry", "detected_at": "2026-01-02 10:00:00"},
			],
			submit=1,
		)
		found = events.search_events(track_id=result["track_id"])["events"]
		self.assertEqual([row.camera for row in found], [first.name, second.name])
		self.assertEqual({row.docstatus for row in found}, {1})
		events.set_track([result["events"][0]], remove=1)
		self.assertEqual(len(events.search_events(track_id=result["track_id"])["events"]), 1)
		self.assertRaises(frappe.ValidationError, events.set_track, result["events"], "<b>")
		self.assertRaises(
			frappe.ValidationError, events.create_sequence, [{"camera": first.name, "docstatus": 1}]
		)

	def test_a_viewer_cannot_change_tracks(self):
		event = make_event(make_camera().name, "2026-01-02 10:00:00")
		frappe.set_user(make_user("CAM Viewer"))
		self.assertRaises(frappe.PermissionError, events.set_track, [event.name])

	def test_search_by_place_and_text(self):
		event = make_event(
			make_camera(latitude="-5.5", longitude="-60.5").name,
			"2026-01-02 10:00:00",
			subject_description="Red jacket",
		)
		self.assertEqual(
			[row.name for row in events.search_events(bbox="-61,-6,-60,-5", text="JACKET")["events"]],
			[event.name],
		)
		self.assertFalse(events.search_events(bbox="-59,-6,-58,-5")["events"])
		self.assertFalse(events.search_events(bbox="-61,-6,-60,-5", text="100%")["events"])

	def test_next_camera_suggestions_explain_themselves(self):
		vehicle = make_vehicle()
		start = make_camera(latitude="-7.50", longitude="-60.5")
		middle = make_camera(latitude="-7.495", longitude="-60.5")
		ahead = make_camera(latitude="-7.49", longitude="-60.5")
		make_camera(latitude="-7.40", longitude="-60.5")
		make_event(start.name, "2026-01-02 10:00:00", vehicle=vehicle.name)
		event = make_event(middle.name, "2026-01-02 10:02:00", vehicle=vehicle.name)
		later = make_event(ahead.name, "2026-01-02 10:04:00")
		result = events.next_cameras(event.name)
		self.assertAlmostEqual(result["direction_deg"], 0, delta=0.5)
		self.assertEqual([row["camera"] for row in result["suggestions"]], [ahead.name, start.name])
		self.assertEqual(result["suggestions"][0]["event"].name, later.name)
		self.assertIn("time_gap", {row["factor"] for row in result["suggestions"][0]["reasons"]})

	def test_a_late_entry_gives_a_warning_and_is_saved(self):
		frappe.clear_messages()
		camera = make_camera().name
		make_event(camera, str(add_to_date(now_datetime(), hours=-1)))
		self.assertFalse(frappe.get_message_log())
		self.assertTrue(make_event(camera, "2020-01-01 10:00:00").name)
		self.assertIn("days ago", json.dumps(frappe.get_message_log(), default=str))
		frappe.clear_messages()


class TestCases(Base):
	def test_exhibits_are_numbered_and_checked(self):
		event = make_event(make_camera().name, "2026-01-02 10:00:00")
		case = make_case({"motion_event": event.name}, {"camera": event.camera, "exhibit_label": "EX-001"})
		self.assertEqual([row.exhibit_label for row in case.exhibits], ["EX-002", "EX-001"])
		self.assertEqual(case.exhibits[0].camera, event.camera)
		self.assertEqual(cases.add_exhibits(case.name, events=[event.name])["added"], 0)
		for rows in (
			[{}],
			[{"motion_event": event.name}] * 2,
			[
				{"camera": event.camera, "exhibit_label": "A"},
				{"motion_event": event.name, "exhibit_label": "a"},
			],
		):
			with self.assertRaises(frappe.ValidationError):
				make_case(*rows)

	def test_a_legal_hold_keeps_the_evidence(self):
		event = make_event(make_camera().name, "2026-01-02 10:00:00")
		other = make_event(event.camera, "2026-01-02 11:00:00")
		photo = frappe.get_doc(
			{
				"doctype": "File", "file_name": f"{frappe.generate_hash(length=8)}.txt", "content": "proof",
				"is_private": 1, "attached_to_doctype": "Motion Event", "attached_to_name": event.name,
			}
		).insert()  # fmt: skip
		case = make_case({"motion_event": event.name})
		self.assertRaises(frappe.ValidationError, case.update({"legal_hold": 1}).save)
		case.reload()
		analyst = make_user("CAM Analyst")
		frappe.set_user(analyst)
		held = frappe.get_doc("Camera Incident Case", case.name)
		held.update({"legal_hold": 1, "legal_hold_reason": "Court"})
		self.assertRaises(frappe.PermissionError, held.save)
		frappe.set_user("Administrator")
		case.update({"legal_hold": 1, "legal_hold_reason": "Court"}).save()
		event.reload()
		for action in (event.cancel, case.delete, photo.delete):
			with self.subTest(action), self.assertRaises(frappe.ValidationError):
				action()
		event.reload()
		case.reload()
		case.exhibits = []
		self.assertRaises(frappe.ValidationError, case.save)
		other.reload()
		other.cancel()
		case.reload()
		case.update({"legal_hold": 0}).save()
		event.reload()
		event.cancel()

	def test_a_held_file_cannot_be_moved_away_and_then_deleted(self):
		event = make_event(make_camera().name, "2026-01-02 10:00:00")
		proof = frappe.get_doc(
			{
				"doctype": "File", "file_name": "p.txt", "content": unique("proof"), "is_private": 1,
				"attached_to_doctype": "Motion Event", "attached_to_name": event.name,
			}
		).insert()  # fmt: skip
		case = make_case({"motion_event": event.name})
		case.update({"legal_hold": 1, "legal_hold_reason": "Court"}).save()
		other = make_event(make_camera().name, "2026-01-02 10:00:00")
		for change in (
			{"attached_to_doctype": None, "attached_to_name": None},
			{"attached_to_name": other.name},
			{"content_hash": "0" * 32},
		):
			with self.subTest(change):
				proof.reload()
				self.assertRaises(frappe.ValidationError, proof.update(change).save)
		proof.reload()
		proof.file_name = "renamed.txt"
		proof.save()
		case.update({"legal_hold": 0}).save()
		proof.update({"attached_to_doctype": None, "attached_to_name": None}).save()
		proof.delete()

	def hold(self, *exhibits):
		return make_case(*exhibits, legal_hold=1, legal_hold_reason="Court")

	def test_a_merge_does_not_get_around_a_legal_hold(self):
		"""A merge moved the exhibit to the other record first, so the deletion found no case."""
		event, other = (
			make_event(make_camera().name, "2026-01-02 10:00:00", submit=False) for _number in range(2)
		)
		case = self.hold({"motion_event": event.name})
		manager = make_user("CAM Archive Manager")
		for user in (manager, "Administrator"):
			frappe.set_user(user)
			for doctype, old, new in (
				("Motion Event", event.name, other.name),
				("Camera", event.camera, other.camera),
			):
				with self.subTest(user=user, doctype=doctype):
					self.assertRaisesRegex(
						frappe.ValidationError, case.name, frappe.rename_doc, doctype, old, new, merge=True
					)
					self.assertTrue(frappe.db.exists(doctype, old))
		# A record that no case holds can still be merged, also into a held one.
		spare = make_camera().name
		frappe.rename_doc("Camera", spare, event.camera, merge=True)
		self.assertFalse(frappe.db.exists("Camera", spare))
		case.reload()
		self.assertEqual([row.motion_event for row in case.exhibits], [event.name])

	def test_an_exhibit_cannot_be_changed_without_its_case(self):
		"""The API of Frappe writes one table row without its parent, which skipped every check."""
		area = make_area()
		camera = make_camera(area=area).name
		event, other = (make_event(camera, f"2026-01-02 1{hour}:00:00").name for hour in range(2))
		hidden = make_event(make_camera(area=make_area()).name, "2026-01-02 10:00:00").name
		case = self.hold({"motion_event": event})
		open_case = make_case({"motion_event": other})
		user = make_user("CAM Analyst")
		allow_only(user, "Camera Area", area)
		frappe.set_user(user)
		for target, value in ((case, other), (open_case, hidden)):
			with self.subTest(case=target.name):
				row = frappe.get_doc("Case Event Link", target.exhibits[0].name)
				row.motion_event = value
				self.assertRaises(frappe.PermissionError, row.save)
		added = {"parent": open_case.name, "parenttype": "Camera Incident Case", "parentfield": "exhibits"}
		new_row = frappe.get_doc({"doctype": "Case Event Link", "motion_event": hidden, **added})
		self.assertRaises(frappe.PermissionError, new_row.insert)
		frappe.set_user("Administrator")
		row = frappe.get_doc("Case Event Link", case.exhibits[0].name)
		self.assertRaises(frappe.PermissionError, row.delete)
		# Through the case it works, and the case applies its rules.
		open_case.reload()
		open_case.exhibits = []
		open_case.save()

	def test_a_held_draft_keeps_what_it_says(self):
		event = make_event(make_camera().name, "2026-01-02 10:00:00", submit=False)
		case = self.hold({"motion_event": event.name})
		for change in (
			{"detected_at": "2026-01-01 09:00:00"},
			{"camera": make_camera().name},
			{"subject_description": "Somebody else"},
			{"evidence_file": "/private/files/other.jpg"},
		):
			with self.subTest(change):
				event.reload()
				self.assertRaisesRegex(frappe.ValidationError, case.name, event.update(change).save)
		event.reload()
		event.update({"subject_description": "", "importance": "High", "track_id": "T1"}).save()
		event.submit()
		self.assertEqual(event.docstatus, 1)

	def test_the_list_of_files_leaves_out_records_that_are_hidden(self):
		"""Frappe refused the file itself, and listed its name and the name of the event."""
		area, other = make_area(), make_area()
		files = {}
		for label, place in (("seen", area), ("hidden", other)):
			event = make_event(make_camera(area=place).name, "2026-01-02 10:00:00")
			case = make_case({"motion_event": event.name})
			for doc in (event, case, frappe.get_doc("Camera", event.camera)):
				file = frappe.get_doc(
					{
						"doctype": "File", "file_name": f"{unique('f')}.txt", "content": unique("text"),
						"is_private": 1, "attached_to_doctype": doc.doctype, "attached_to_name": doc.name,
					}
				).insert()  # fmt: skip
				files[file.name] = (label, doc.doctype)

		def listed(user: str) -> list:
			frappe.set_user(user)
			names = frappe.get_list("File", {"name": ["in", list(files)]}, pluck="name", limit=0)
			frappe.set_user("Administrator")
			return sorted(files[name] for name in names)

		user = make_user("CAM Analyst")
		self.assertEqual(listed(user), sorted(files.values()))
		allow_only(user, "Camera Area", area)
		self.assertEqual(listed(user), [row for row in sorted(files.values()) if row[0] == "seen"])

	def test_a_bundle_with_an_unreadable_event_is_refused(self):
		camera, mine, other = make_camera().name, make_vehicle().name, make_vehicle().name
		case = make_case(
			*(
				{"motion_event": make_event(camera, "2026-01-02 10:00:00", vehicle=v).name}
				for v in (mine, other)
			)
		)
		user = make_user("CAM Analyst")
		allow_only(user, "CAM Vehicle", mine)
		frappe.set_user(user)
		self.assertRaisesRegex(frappe.PermissionError, "EX-002", cases.export_case, case.name)

	def test_malformed_lists_are_refused(self):
		case, camera = make_case(), make_camera().name
		for call in (
			lambda: cases.add_exhibits(case.name, events=[{"a": 1}]),
			lambda: events.set_track([{"a": 1}]),
			lambda: events.create_sequence([{"camera": camera, "detected_at": "zz", "motion_type": "Entry"}]),
			lambda: events.create_sequence([{"camera": camera, "motion_type": "Entry"}]),
		):
			self.assertRaises(frappe.ValidationError, call)

	def test_an_archived_case_is_read_only_until_it_is_taken_out(self):
		case = make_case()
		case.is_archived = 1
		self.assertRaises(frappe.ValidationError, case.save)
		case.reload()
		case.update({"status": "Closed", "is_archived": 1}).save()
		case.title = "Other"
		self.assertRaises(frappe.ValidationError, case.save)
		case.reload()
		case.is_archived = 0
		case.save()

	def test_the_bundle_proves_its_content_and_the_export_is_logged(self):
		camera = make_camera(username="agent", password="topsecret", ip_address="10.9.8.7")
		event = make_event(camera.name, "2026-01-02 10:00:00", notes="<script>x</script>")
		frappe.get_doc(
			{
				"doctype": "File", "file_name": "../a b.txt", "content": unique("evidence"), "is_private": 1,
				"attached_to_doctype": "Motion Event", "attached_to_name": event.name,
			}
		).insert()  # fmt: skip
		case = make_case({"motion_event": event.name})
		frappe.set_user(make_user("CAM Analyst"))
		cases.export_case(case.name)
		content = frappe.local.response.filecontent
		archive = zipfile.ZipFile(io.BytesIO(content))
		manifest = json.loads(archive.read("manifest.json"))
		self.assertEqual(
			{row["path"] for row in manifest["files"]} | {"manifest.json", "SHA256SUMS"},
			set(archive.namelist()),
		)
		for row in manifest["files"]:
			self.assertEqual(hashlib.sha256(archive.read(row["path"])).hexdigest(), row["sha256"])
			self.assertNotIn("..", row["path"])
		self.assertTrue(any(name.startswith("files/EX-001/") for name in archive.namelist()))
		everything = b"".join(archive.read(name) for name in archive.namelist())
		for secret in (b"topsecret", b"10.9.8.7", b"<script>"):
			self.assertNotIn(
				secret,
				everything.replace(b"\\u003cscript", b"")
				if secret != b"<script>"
				else archive.read("report.html"),
			)
		frappe.set_user("Administrator")
		entry = frappe.get_last_doc("CAM Export Log", {"reference_name": case.name})
		self.assertEqual(entry.sha256, hashlib.sha256(content).hexdigest())
		entry.what = "changed"
		self.assertRaises(frappe.PermissionError, entry.save)
		self.assertRaises(frappe.PermissionError, entry.delete)

	def test_a_case_with_a_hidden_camera_is_hidden(self):
		area, other = make_area(), make_area()
		seen = make_case({"camera": make_camera(area=area).name})
		mixed = make_case({"camera": make_camera(area=area).name}, {"camera": make_camera(area=other).name})
		user = make_user("CAM Analyst")
		allow_only(user, "Camera Area", area)
		hidden_event = make_event(make_camera(area=other).name, "2026-01-02 10:00:00")
		frappe.set_user(user)
		names = frappe.get_list("Camera Incident Case", pluck="name", limit=0)
		self.assertIn(seen.name, names)
		self.assertNotIn(mixed.name, names)
		self.assertRaises(frappe.PermissionError, cases.case_timeline, mixed.name)
		self.assertRaises(frappe.PermissionError, cases.add_exhibits, seen.name, events=[hidden_event.name])

	def test_operators_and_viewers_have_no_cases(self):
		case = make_case()
		for role in ("CAM Viewer", "CAM Operator", "CAM Geo Administrator"):
			frappe.set_user(make_user(role))
			self.assertRaises(frappe.PermissionError, cases.export_case, case.name)
			frappe.set_user("Administrator")


class TestCameraTable(Base):
	def test_import_checks_and_adds_a_view_where_the_numbers_allow(self):
		area, taken = make_area(), make_camera(serial_number=unique("SN"))
		names = [unique("Row") for _ in range(4)]
		content = "\n".join(
			[
				"Name;Lat;Lon;Bearing;FOV;Range;Area;Serial;Status",
				f"{names[0]};31.9;35.9;90;60;40,5;{area};{taken.serial_number.lower()};active",
				f"{names[1]};31.9;35.9;;;;;;",
				f"{names[2]};95;35.9;;;;Nowhere;;Broken",
				f"{taken.camera_name.upper()};1;1;;;;;;",
				f"{names[0]};1;1;;;;;;",
			]
		)
		preview = camera_table.preview_camera_import(content)
		self.assertEqual((preview["ready"], preview["with_errors"], preview["duplicates"]), (2, 1, 2))
		self.assertEqual(preview["with_warnings"], 1)
		self.assertRaises(frappe.ValidationError, camera_table.import_cameras, content)
		done = camera_table.import_cameras(content, skip_errors=1)
		first, second = (frappe.get_doc("Camera", name) for name in done["names"])
		self.assertEqual((first.fov_enabled, first.view_range_m, first.fov_source), (1, 40.5, "Imported"))
		self.assertEqual((second.fov_enabled, second.location_source), (0, "Imported"))

	def test_an_export_can_be_imported_again_and_holds_no_secrets(self):
		camera = make_camera(
			username="agent", password="topsecret", ip_address="10.9.8.7", area=make_area(), description="=1+1",
			fov_enabled=1, bearing_deg=0, horizontal_fov_deg=60, view_range_m=30,
		)  # fmt: skip
		user = make_user("CAM Analyst")
		frappe.set_user(user)
		for file_format in ("csv", "json", "geojson"):
			camera_table.export_cameras(file_format, area=camera.area)
			text = frappe.local.response.filecontent.decode("utf-8")
			self.assertIn(camera.camera_name, text)
			self.assertNotIn("topsecret", text)
			self.assertNotIn("10.9.8.7", text)
			if file_format == "csv":
				table = text
			else:
				json.loads(text)
		self.assertEqual(frappe.db.count("CAM Export Log", {"user": user}), 3)
		frappe.set_user("Administrator")
		copied = camera_table.import_cameras(table.replace(camera.camera_name, unique("Copy")))
		copy = frappe.get_doc("Camera", copied["names"][0])
		self.assertEqual((copy.fov_enabled, copy.bearing_deg, copy.description), (1, 0, "=1+1"))
		self.assertEqual(copy.fov_geometry, camera.fov_geometry)

	def test_an_operator_imports_but_does_not_export(self):
		frappe.set_user(make_user("CAM Operator"))
		self.assertEqual(camera_table.import_cameras(f"Name\n{unique('Op')}")["created"], 1)
		self.assertRaises(frappe.PermissionError, camera_table.export_cameras)

	def test_the_identity_card_links_to_the_record_only(self):
		camera = make_camera(password="topsecret", username="x", serial_number="S1")
		card = camera_table.camera_card(camera.name)
		self.assertIn("<svg", card["qr_svg"])
		self.assertTrue(card["url"].endswith(camera.name))
		self.assertNotIn("topsecret", json.dumps(card))


class TestMapViews(Base):
	def test_views_are_private_and_replaced_by_name(self):
		first, second = make_user("CAM Viewer"), make_user("CAM Viewer")
		frappe.set_user(first)
		name = map_views.save_view("Gate", {"zoom": 3}, is_default=1)["name"]
		self.assertEqual(map_views.save_view("gate", {"zoom": 4})["name"], name)
		map_views.save_view("Yard", {"zoom": 5}, is_default=1)
		map_views.save_view("Road", {"zoom": 5}, is_default=1)
		self.assertEqual([row.view_name for row in map_views.list_views() if row.is_default], ["Road"])
		self.assertRaises(frappe.ValidationError, map_views.save_view, "x", "[]")
		frappe.set_user(second)
		self.assertFalse(map_views.list_views())
		self.assertRaises(frappe.PermissionError, map_views.delete_view, name)
		self.assertFalse(frappe.get_list("CAM Map View", limit=0))
