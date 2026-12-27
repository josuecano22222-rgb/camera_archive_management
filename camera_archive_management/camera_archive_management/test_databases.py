"""MariaDB and PostgreSQL give the same answers. Each test here once failed on one of the two.

Every expectation holds for both databases, so this module has to run on both of them.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.desk.reportview import build_match_conditions
from frappe.handler import execute_cmd
from frappe.model.naming import getseries
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, get_datetime, set_request, today

from camera_archive_management.api import charts, reference
from camera_archive_management.api import map as map_api
from camera_archive_management.api.accounts import get_account_cameras
from camera_archive_management.api.camera_bundle import (
	build_camera_bundle,
	import_camera_bundle,
	import_camera_bundle_content,
)
from camera_archive_management.api.spatial import (
	queue_camera_resolution,
	queue_geo_dataset_import,
	resolve_coordinates,
	search_locations,
)
from camera_archive_management.camera_archive_management.report.area_security_overview import (
	area_security_overview,
)
from camera_archive_management.camera_archive_management.report.camera_activity_report import (
	camera_activity_report,
)
from camera_archive_management.camera_archive_management.report.camera_coverage import camera_coverage
from camera_archive_management.camera_archive_management.report.camera_fleet_summary import (
	camera_fleet_summary,
)
from camera_archive_management.camera_archive_management.report.geo_location_quality import (
	geo_location_quality,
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
from camera_archive_management.geo import siraj
from camera_archive_management.geo.resolver import resolve_point
from camera_archive_management.patches.v1_0 import (
	migrate_camera_location_catalogs,
	remove_archive_doctypes,
	rename_geo_settings,
)
from camera_archive_management.setup.seed import seed_core_reference_data
from camera_archive_management.tests.factory import (
	allow_only,
	make_area,
	make_boundary,
	make_camera,
	make_dataset,
	make_event,
	make_siraj_boundary,
	make_user,
	make_vehicle,
	square,
	unique,
)
from camera_archive_management.utils.database import (
	_prepare_number_series,
	contains_text,
	find_same,
	fold,
	is_postgres,
	refuse_same_name,
	refuse_same_text,
	repeat_after_conflict,
	same_text,
	transaction_was_undone,
)

DAY = "2026-02-01"
NOON = f"{DAY} 12:00:00"


class DatabaseTestCase(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.hash = frappe.generate_hash(length=8)

	def insert(self, doctype: str, **values):
		return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)

	def request(self, method: str, path: str, **form) -> None:
		"""Pretend to answer a request."""
		for name in ("request", "form_dict"):
			self.addCleanup(setattr, frappe.local, name, getattr(frappe.local, name, None))
		set_request(method=method, path=path)
		frappe.local.form_dict = frappe._dict(form)

	def assert_refused(self, action, *messages: str) -> None:
		"""Expect an error that a person understands. A failed statement must not spoil the transaction."""
		frappe.db.savepoint("refused")
		frappe.clear_messages()
		with self.assertRaises((frappe.ValidationError, frappe.DuplicateEntryError)) as caught:
			action()
		frappe.db.rollback(save_point="refused")
		shown = " ".join(str(message.message) for message in frappe.get_message_log()) + str(caught.exception)
		for message in messages:
			self.assertIn(message, shown)


class TestSameText(DatabaseTestCase):
	"""The spellings that MariaDB takes for the same text."""

	SAME = (
		("Gate", "GATE"),
		("Zürich", "zurich"),
		("Straße", "STRASSE"),
		("Œuvre", "oeuvre"),
		("شارع المَلك", "شارع الملك"),
		("كاميرا ١٢", "كاميرا 12"),
		("Σοφός", "ΣΟΦΟΣ"),
		("Ёлка", "елка"),
		("no\u200bbreak", "nobreak"),
		("spaces at the end", "spaces at the end  "),
	)
	DIFFERENT = (("أحمد", "احمد"), ("й", "и"), ("Łódź", "Lodz"), ("Hall", " Hall"), ("a b", "ab"), ("1", "2"))

	def test_the_database_and_python_agree(self):
		for pairs, same in ((self.SAME, True), (self.DIFFERENT, False)):
			for stored, wanted in pairs:
				with self.subTest(stored=stored, wanted=wanted):
					# The beginning keeps the pairs apart, and does not hide a space at the end.
					stored, wanted = f"{self.hash} {stored}", f"{self.hash} {wanted}"
					name = self.insert("Camera", camera_name=stored, naming_series="CAM-.####").name
					found = find_same("Camera", {"camera_name": wanted})
					self.assertEqual(found, name if same else None)
					self.assertEqual(find_same("Camera", {"camera_name": wanted}, other_than=name), None)
					self.assertEqual(fold(stored) == fold(wanted), same)
					frappe.db.delete("Camera", {"name": name})

	def test_a_part_of_a_text_is_found_in_any_spelling(self):
		camera = make_camera(camera_name=f"Überseehafen {self.hash} Straße")
		table = frappe.qb.DocType("Camera")
		for part, found in (
			("SEEHAFEN", True),
			(f"UBERSEEHAFEN {self.hash.upper()}", True),
			("hafen str", False),
		):
			with self.subTest(part=part):
				filters = [{"name": camera.name}, contains_text(table.camera_name, part)]
				self.assertEqual(bool(frappe.get_all("Camera", filters=filters)), found)
		filters = [same_text(table.camera_name, camera.camera_name.upper())]
		self.assertEqual(frappe.get_all("Camera", filters=filters, pluck="name"), [camera.name])


class TestUniqueTexts(DatabaseTestCase):
	def test_a_name_exists_once_in_any_spelling(self):
		for doctype, fieldname in (
			("Camera Account", "account_name"),
			("Camera Category", "category_name"),
			("Camera Type", "type_name"),
			("Vehicle Type", "type_name"),
		):
			with self.subTest(doctype=doctype):
				self.insert(doctype, **{fieldname: f"Gäte {self.hash}"})
				second = f"GATE {self.hash.upper()}"
				self.assert_refused(
					lambda: self.insert(doctype, **{fieldname: second}), second, "already exists"
				)
				other = self.insert(doctype, **{fieldname: f"Other {self.hash}"}).name
				self.assert_refused(lambda: frappe.rename_doc(doctype, other, second), "select another name")
				# The same record can change its own spelling.
				self.assertEqual(frappe.rename_doc(doctype, f"Gäte {self.hash}", second), second)

	def test_a_unique_field_has_one_record_in_any_spelling(self):
		for make, fieldname, label in (
			(make_camera, "camera_name", "Camera Name"),
			(make_camera, "registration_code", "Registration Code"),
			(make_vehicle, "vehicle_name", "Vehicle Name"),
			(make_vehicle, "vehicle_number", "Vehicle Number"),
		):
			with self.subTest(fieldname=fieldname):
				first = make(**{fieldname: f"Gäte {self.hash}"})
				second = f"GATE {self.hash.upper()}"
				self.assert_refused(lambda: make(**{fieldname: second}), label, "must be unique")
				other = make()
				other.set(fieldname, second)
				self.assert_refused(lambda: other.save(ignore_permissions=True), label, "must be unique")
				first.reload()
				first.set(fieldname, second)
				first.save(ignore_permissions=True)
				self.assertEqual(first.get(fieldname), second)

	def test_a_number_for_a_unique_text(self):
		"""An API client can send one."""
		self.assertEqual(str(make_camera(registration_code=1234567).registration_code), "1234567")
		self.assert_refused(
			lambda: make_camera(registration_code=1234567), "Registration Code", "must be unique"
		)

	def test_a_place_exists_once_in_its_parent(self):
		country, elsewhere = "Netherlands", "Belgium"
		place = f"Île {self.hash}"
		governorate = self.insert("CAM Governorate", governorate_name=place, country=country)
		city = self.insert("CAM City", city_name=place, governorate=governorate.name)
		self.insert("CAM Street", street_name=place, city=city.name)
		second = f"ILE {self.hash.upper()}"
		for doctype, fieldname, parent in (
			("CAM Governorate", "governorate_name", {"country": country}),
			("CAM City", "city_name", {"governorate": governorate.name}),
			("CAM Street", "street_name", {"city": city.name}),
		):
			with self.subTest(doctype=doctype):
				self.assert_refused(
					lambda: self.insert(doctype, **{fieldname: second}, **parent), "already exists"
				)
		# Elsewhere the same name is allowed, and then the ID also names the parent.
		other = self.insert("CAM Governorate", governorate_name=second, country=elsewhere)
		self.assertEqual(other.name, f"{second} - {elsewhere}")

	def test_a_code_exists_once_in_its_dataset(self):
		dataset = make_dataset().name
		ring = square(10, 10)
		self.assertEqual(make_boundary(dataset, "nl-é", ring).boundary_code, "nl-é")
		self.assert_refused(lambda: make_boundary(dataset, "NL-E", ring), "already exists")
		self.assertEqual(make_boundary(make_dataset().name, "NL-E", ring).boundary_code, "NL-E")
		area = {"doctype": "Geo Admin Area", "dataset": dataset, "label": "Area", "level": 1}
		place = {"doctype": "Geo Gazetteer Place", "dataset": dataset, "place_name": "Place"}
		place.update(latitude="10", longitude="10")
		for values, fieldname in ((area, "code"), (place, "place_code")):
			with self.subTest(doctype=values["doctype"]):
				frappe.get_doc({**values, fieldname: "nl-é"}).insert(ignore_permissions=True)
				second = frappe.get_doc({**values, fieldname: "NL-E"})
				self.assert_refused(lambda: second.insert(ignore_permissions=True), "already exists")

	def test_a_camera_from_a_bundle_gets_a_free_name(self):
		camera = make_camera(camera_name=f"Gäte {self.hash}")
		bundle = build_camera_bundle(camera.name)
		camera.camera_name = f"GATE {self.hash}"
		camera.save(ignore_permissions=True)
		copy = import_camera_bundle_content(bundle)
		self.assertEqual(frappe.db.get_value("Camera", copy, "camera_name"), f"Gäte {self.hash} (imported)")

	def test_reference_data_is_not_added_beside_another_spelling(self):
		seed_core_reference_data()
		frappe.rename_doc("Vehicle Type", "Bicycle", "BICYCLE")
		self.assertEqual(seed_core_reference_data()["vehicle_types"], 0)


class TestUpgrades(DatabaseTestCase):
	def test_an_upgrade_makes_one_place_of_all_spellings(self):
		"""Version 1 kept the places of a camera as text, which people had typed."""
		places = (
			("Switzerland", f"Zürich {self.hash}", f"Zürich {self.hash}"),
			("SWITZERLAND", f"Zurich {self.hash}", f"ZURICH  {self.hash}"),
			("Curacao", f"Willemstad {self.hash}", None),
		)
		cameras = [make_camera().name for _place in places]
		for camera, (country, province, city) in zip(cameras, places, strict=True):
			frappe.db.set_value("Camera", camera, {"country": country, "province": province, "city": city})
		migrate_camera_location_catalogs.execute()
		fields = ["country", "province", "city"]
		stored = [frappe.db.get_value("Camera", camera, fields) for camera in cameras]
		zurich = f"Zürich {self.hash}"
		self.assertEqual(stored[:2], [("Switzerland", zurich, zurich)] * 2)
		self.assertEqual(stored[2], ("Curaçao", f"Willemstad {self.hash}", None))

	def test_the_old_settings_record_gets_its_new_name(self):
		"""Frappe renames a Single with the statement below, which PostgreSQL does not understand by itself."""

		def rename(_doctype: str, old: str, new: str, **_options) -> None:
			frappe.db.sql("update tabSingles set doctype=%s where doctype=%s", (new, old))

		old = frappe.qb.into("Singles").columns("doctype", "field", "value")
		old.insert("Geo Settings", "legacy_field", "750").run()
		with (
			patch.object(rename_geo_settings, "_doctype_app", return_value="camera_archive_management"),
			patch.object(frappe.db, "exists", side_effect=lambda _doctype, name: name == "Geo Settings"),
			patch.object(frappe, "rename_doc", side_effect=rename),
		):
			rename_geo_settings.execute()
		Singles = frappe.qb.DocType("Singles")
		query = frappe.qb.from_(Singles).select(Singles.doctype).where(Singles.field == "legacy_field")
		self.assertEqual(query.run(pluck=True), ["CAM Geo Settings"])

	def test_an_option_stays_switched_on_when_its_settings_move(self):
		"""Version 1.0.0 had these in Archive Settings. Single records keep every value as text."""
		stored = {"enable_nearby_camera_alerts": "1", "nearby_camera_radius": "750"}
		with (
			patch.object(remove_archive_doctypes, "_motion_settings_values", return_value=stored),
			patch.object(frappe.db, "exists", return_value=True),
		):
			remove_archive_doctypes._preserve_motion_settings()
		settings = frappe.get_doc("CAM Geo Settings")
		self.assertEqual({field: str(settings.get(field)) for field in stored}, stored)


class TestSearches(DatabaseTestCase):
	"""Filters find a record in the spelling of a saved link, an API call or a person."""

	def setUp(self):
		super().setUp()
		self.area = make_area(name=f"Überseehafen {self.hash}")
		self.camera_type = self.insert("Camera Type", type_name=f"Dôme {self.hash}").name
		self.vehicle_type = self.insert("Vehicle Type", type_name=f"Lkw {self.hash}").name
		self.camera = make_camera(area=self.area, camera_type=self.camera_type, status="Maintenance").name
		self.vehicle = make_vehicle(vehicle_type=self.vehicle_type, status="Inactive").name
		frappe.db.set_value("Camera", self.camera, "lookup_source", "local_boundary")
		self.event = make_event(self.camera, NOON, vehicle=self.vehicle, motion_type="Exit").name
		self.unknown = make_event(self.camera, NOON).name
		# Another camera, vehicle and event, which no filter may find.
		make_event(make_camera(area=make_area()).name, NOON, vehicle=make_vehicle().name)

	def test_reports(self):
		area = {"camera_area": f"UBERSEEHAFEN {self.hash}"}
		direction = {"motion_type": "EXIT"}
		for report, filters, column, expected in (
			(area_security_overview, area, "camera_area", {self.area}),
			(camera_activity_report, {**area, "status": "maintenance"}, "camera", {self.camera}),
			(camera_coverage, {**area, "camera_type": f"DOME {self.hash}"}, "group_value", {self.area}),
			(camera_coverage, {**area, "lookup_source": "Local_Boundary"}, "group_value", {self.area}),
			(camera_fleet_summary, area, "group", {self.area}),
			(geo_location_quality, {**area, "lookup_source": "LOCAL_BOUNDARY"}, "name", {self.camera}),
			(motion_event_log, {"camera": self.camera.lower(), **direction}, "name", {self.event}),
			(unidentified_movement_report, area, "name", {self.unknown}),
			(vehicle_activity_report, {"vehicle": self.vehicle.lower()}, "vehicle", {self.vehicle}),
			(
				vehicle_activity_report,
				{"vehicle_type": f"LKW {self.hash}", "status": "INACTIVE"},
				"vehicle",
				{self.vehicle},
			),
			(vehicle_movement_timeline, {**area, **direction}, "name", {self.event}),
		):
			with self.subTest(report=report.__name__, filters=filters):
				rows = report.execute(dict(filters))[1]
				self.assertEqual({row[column] for row in rows}, expected)

	def test_reference_links_search_seeded_names_in_both_languages(self):
		from frappe.desk.search import search_link

		seed_core_reference_data()
		custom = self.insert("Camera Type", type_name=f"A Fixed {self.hash}").name
		old = getattr(frappe.local, "lang", None)
		self.addCleanup(setattr, frappe.local, "lang", old)
		frappe.local.lang = "ar"
		self.assertEqual(frappe._("Fixed"), "ثابتة")
		for text in ("Fixed", "fixed", "ثابتة"):
			with self.subTest(text=text):
				rows = search_link("Camera Type", text, filters={"is_active": 1}, page_length=20)
				self.assertEqual(rows[0]["value"], "Fixed")
				self.assertTrue(all(row["value"] == "Fixed" or row["value"] == custom for row in rows))
		for text in ("Van", "شاحنة خفيفة"):
			with self.subTest(text=text):
				rows = search_link("Vehicle Type", text, filters={"is_active": 1})
				self.assertEqual(rows[0]["value"], "Van")
		rows = search_link("Camera Type", custom, filters={"is_active": 1})
		self.assertEqual(rows[0]["value"], custom)
		self.assertEqual(rows[0]["label"], custom)
		self.assertEqual(search_link("Camera Type", "Fixed", filters={"name": "Fixed", "is_active": 0}), [])
		self.assertEqual(reference.search_reference("Camera Type", "Fixed", as_dict=True)[0]["name"], "Fixed")
		if not frappe.db.exists("Camera Type", "ثابتة"):
			self.insert("Camera Type", type_name="ثابتة")
		rows = search_link("Camera Type", "ثابتة", filters={"is_active": 1}, page_length=20)
		self.assertEqual([row["value"] for row in rows], ["ثابتة", "Fixed"])

	def test_map(self):
		dates = {"start": DAY, "end": DAY, "camera_status": "all"}
		for filters in (
			{"camera": self.camera.lower()},
			{"vehicle": self.vehicle.lower()},
			{"area": f"UBERSEEHAFEN {self.hash}"},
			{"event": self.event.lower()},
		):
			with self.subTest(filters=filters):
				payload = map_api.map_payload(**filters, **dates)
				self.assertIn(self.event, {row["name"] for row in payload["movements"]})
				self.assertLessEqual({row["camera"] for row in payload["movements"]}, {self.camera})

	def test_cameras_of_an_account(self):
		account = self.insert("Camera Account", account_name=f"Privé {self.hash}").name
		place = f"Curaçao {self.hash}"
		governorate = self.insert("CAM Governorate", governorate_name=place, country="Netherlands").name
		city = self.insert("CAM City", city_name=place, governorate=governorate).name
		street = self.insert("CAM Street", street_name=place, city=city).name
		where = {"country": "Netherlands", "province": governorate, "city": city, "street": street}
		inside = make_camera(account=account, importance="High", camera_type=self.camera_type, **where)
		make_camera(account=account)  # Without any of these.
		spelling = f"CURACAO {self.hash.upper()}"
		for filters in (
			{"country": "NETHERLANDS"},
			{"province": spelling},
			{"city": spelling, "country": "netherlands"},
			{"street": spelling, "city": spelling, "province": spelling},
			{"priority": "HIGH"},
			{"type": f"DOME {self.hash}", "status": "active"},
		):
			with self.subTest(filters=filters):
				rows = get_account_cameras(f"PRIVE {self.hash}", **filters)
				self.assertEqual([row.name for row in rows], [inside.name])
		for field in ("province", "city", "street"):
			with self.subTest(unknown=field):
				self.assertEqual(get_account_cameras(account, **{field: "No such place"}), [])

	def test_names_in_other_api_calls(self):
		boundary = make_siraj_boundary(square(10, 10))
		dataset = boundary.dataset
		camera = self.camera.lower()
		with (
			patch.object(frappe.db, "get_single_value", return_value=dataset),
			patch.object(
				siraj, "read", return_value={"dataset": dataset, "admin_chain": {}, "provenance": []}
			),
		):
			self.assertEqual(fold(resolve_coordinates("10", "10", dataset=dataset)["dataset"]), dataset)
		with (
			patch.object(frappe.db, "get_single_value", return_value=dataset),
			patch.object(frappe, "enqueue") as enqueue,
		):
			queue_camera_resolution([camera], dataset=dataset)
		self.assertTrue(frappe.db.exists("Camera", enqueue.call_args.kwargs["camera_names"][0]))
		self.assert_refused(lambda: queue_geo_dataset_import(dataset), "Siraj Research")
		self.assertEqual(import_camera_bundle_content(build_camera_bundle(camera), camera), self.camera)

	def test_places(self):
		boundary = make_siraj_boundary(square(10, 10))
		place = f"Zürich {self.hash}"
		area = f"Kanton Zürich {self.hash}"
		response = {
			"places": [{"name_en": place, "point": ["10", "10"]}],
			"regions": [{"name_en": area, "centroid": ["10", "10"]}],
		}
		for query in (place, f"zurich {self.hash}", f"ZÜRICH {self.hash.upper()}"):
			with (
				self.subTest(query=query),
				patch.object(
					siraj, "module", return_value=SimpleNamespace(parse_coordinate_query=lambda value: None)
				),
				patch.object(siraj, "read", return_value=response) as read,
				patch(
					"camera_archive_management.api.spatial.natural_earth.search_countries", return_value=[]
				),
			):
				self.assertEqual([row["label"] for row in search_locations(query)], [place, area])
				self.assertEqual([call.kwargs["query"] for call in read.call_args_list], [query, query])
				self.assertTrue(frappe.db.exists("Boundary Dataset", boundary.dataset))


class TestNumbersInText(DatabaseTestCase):
	"""Coordinates are texts. One that is no number must not stop a query over all records."""

	NO_NUMBERS = ("", " ", "abc", "52,5", "1e2", "-", ".", "9" * 40, None)

	def test_a_camera_without_a_position_does_not_stop_other_cameras(self):
		camera = make_camera(latitude="-71", longitude="-41").name
		near = make_camera(latitude="-71.0001", longitude="-41").name
		for value in self.NO_NUMBERS:
			with self.subTest(value=value):
				broken = make_camera(latitude="-71", longitude="-41.0001").name
				frappe.db.set_value("Camera", broken, {"latitude": value, "longitude": value})
				event = make_event(camera, NOON)
				self.assertEqual([row.camera for row in event.nearby_cameras], [near])

	def test_a_position_that_was_cleared_in_the_form(self):
		camera = make_camera(latitude="-72", longitude="-42")
		camera.update({"latitude": "", "longitude": "", "location": None})
		camera.save(ignore_permissions=True)
		self.assertTrue(make_event(make_camera(latitude="-72", longitude="-42").name, NOON).name)

	def test_a_place_or_boundary_without_a_position_does_not_stop_a_lookup(self):
		boundary = make_siraj_boundary(square(-41, -71))
		for value in self.NO_NUMBERS:
			with self.subTest(value=value):
				response = {
					"dataset": boundary.dataset,
					"admin_chain": {},
					"candidates": [{"pcode": "GOOD"}, {"pcode": "BROKEN", "distance_m": value}],
					"nearest_place": {"name_en": "Good", "pcode": "GOOD"},
					"provenance": [],
				}
				with (
					patch.object(frappe.db, "get_single_value", return_value=boundary.dataset),
					patch.object(siraj, "read", return_value=response),
				):
					result = resolve_point("-70.5", "-40.5", dataset=boundary.dataset)
				self.assertEqual([row["code"] for row in result["candidates"]], ["GOOD", "BROKEN"])
				self.assertEqual(result["nearest_place"]["place_name"], "Good")


class TestPermissionsWithNumbers(DatabaseTestCase):
	def test_an_area_name_that_looks_like_sql(self):
		"""Frappe changes "=10" in SQL text for PostgreSQL, also inside a quoted name."""
		area = make_area(name=f"Site =10 to =20, 100% 'A' {self.hash}")
		camera = make_camera(area=area).name
		event = make_event(camera, NOON).name
		other = make_event(make_camera(area=make_area()).name, NOON).name
		user = make_user("CAM Viewer")
		allow_only(user, "CAM City", area)
		frappe.set_user(user)
		self.assertIn("=10", build_match_conditions("Camera", user=user))
		# Non-strict Frappe User Permissions intentionally allow cameras with no city. A restored
		# site can have such records; only assert that this test's explicitly hidden event is absent.
		visible = frappe.get_list("Motion Event", pluck="name", limit=0)
		self.assertIn(event, visible)
		self.assertNotIn(other, visible)
		self.assertEqual(
			frappe.get_list("Motion Event", filters={"name": ["in", [event, other]]}, pluck="name"), [event]
		)
		self.assertEqual([row["name"] for row in motion_event_log.execute({"camera": camera})[1]], [event])
		self.assertEqual(
			sum(row["total_events"] for row in camera_activity_report.execute({"camera": camera})[1]), 1
		)
		payload = map_api.map_payload(camera=camera, start=DAY, end=DAY)
		self.assertEqual([row["name"] for row in payload["movements"]], [event])


class TestCharts(DatabaseTestCase):
	"""Frappe v16 cannot sort chart data on PostgreSQL. The app does it for its own DocTypes."""

	def setUp(self):
		super().setUp()
		if is_postgres():
			# It groups a few rows by sorting them, which would hide a missing order. Many rows it does not.
			for option in ("enable_sort", "enable_indexscan", "enable_bitmapscan"):
				frappe.db.sql(f"set local {option} = off")
				self.addCleanup(frappe.db.sql, f"set local {option} = on")

	def chart(self, document_type: str, filters: list, **values) -> dict:
		"""Return the data of a new chart in the way the workspace asks for it."""
		chart = frappe.get_doc(
			{
				"doctype": "Dashboard Chart",
				"chart_name": unique("Test chart"),
				"document_type": document_type,
				"type": "Bar",
				"filters_json": json.dumps(filters),
				**values,
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.cache.delete_value, f"chart-data:{chart.name}")
		self.request(
			"POST",
			"/api/method/frappe.desk.doctype.dashboard_chart.dashboard_chart.get",
			chart_name=chart.name,
			refresh=1,
		)
		for hook in frappe.get_hooks("before_request", app_name="camera_archive_management"):
			frappe.get_attr(hook)()
		return execute_cmd("frappe.desk.doctype.dashboard_chart.dashboard_chart.get")

	def test_movements_are_counted_on_their_own_day(self):
		camera = make_camera().name
		other = make_camera().name
		# In an order that is neither the one of time nor of the names.
		days = {-3: 2, -20: 1, -1: 3, -9: 4}
		for offset, count in days.items():
			for hour in range(count):
				make_event(camera, f"{add_days(today(), offset)} {8 + hour:02}:30:00")
				make_event(other, f"{add_days(today(), offset)} {9 + hour:02}:30:00")
		data = self.chart(
			"Motion Event",
			[["Motion Event", "camera", "=", camera]],
			chart_type="Count",
			based_on="detected_at",
			timeseries=1,
			timespan="Last Month",
			time_interval="Daily",
		)
		values = dict(zip(data["dates"], data["datasets"][0]["values"], strict=True))
		self.assertEqual(
			{day: value for day, value in values.items() if value},
			{add_days(today(), offset): count for offset, count in days.items()},
		)
		self.assertEqual(list(values), sorted(values))

	def test_the_average_of_each_period(self):
		camera = make_camera().name
		for day, confidence in (("2026-01-05", 0.2), ("2026-03-02", 1), ("2026-01-28", 0.4)):
			event = make_event(camera, f"{day} 10:00:00")
			frappe.db.set_value("Motion Event", event.name, "location_confidence_snapshot", confidence)
		data = self.chart(
			"Motion Event",
			[["Motion Event", "camera", "=", camera]],
			chart_type="Average",
			value_based_on="location_confidence_snapshot",
			based_on="detected_at",
			timeseries=1,
			timespan="Select Date Range",
			from_date="2026-01-01",
			to_date="2026-03-31",
			time_interval="Monthly",
		)
		self.assertEqual(data["dates"], ["2026-01-01", "2026-02-01", "2026-03-01"])
		self.assertEqual([round(value, 6) for value in data["datasets"][0]["values"]], [0.3, 0, 1])

	def test_the_largest_groups_come_first(self):
		areas = {make_area(): count for count in (2, 5, 1, 4, 3)}
		for area, count in areas.items():
			for _index in range(count):
				make_camera(area=area)
		data = self.chart(
			"Camera",
			[["Camera", "city", "in", list(areas)]],
			chart_type="Group By",
			group_by_type="Count",
			group_by_based_on="city",
		)
		self.assertEqual(data["datasets"][0]["values"], [5, 4, 3, 2, 1])
		self.assertEqual(data["labels"], sorted(areas, key=areas.get, reverse=True))

	def test_fixed_camera_groups_are_translated_without_changing_counts(self):
		old = getattr(frappe.local, "lang", None)
		self.addCleanup(setattr, frappe.local, "lang", old)
		frappe.local.lang = "ar"
		counts = {"Active": 3, "Inactive": 2, "Maintenance": 1}
		cameras = [make_camera(status=status).name for status, count in counts.items() for _ in range(count)]
		data = self.chart(
			"Camera",
			[["Camera", "name", "in", cameras]],
			chart_type="Group By",
			group_by_type="Count",
			group_by_based_on="status",
		)
		self.assertEqual(data["labels"], ["نشطة", "غير نشطة", "صيانة"])
		self.assertEqual(data["datasets"][0]["values"], [3, 2, 1])
		self.assertEqual(data["datasets"][0]["name"], frappe.local.form_dict.chart_name)
		chart_name = frappe.local.form_dict.chart_name
		frappe.local.lang = "en"
		english = charts.get(chart_name=chart_name, refresh=0)
		self.assertEqual(english["labels"], ["Active", "Inactive", "Maintenance"])
		self.assertEqual(english["datasets"][0]["values"], [3, 2, 1])
		frappe.local.lang = "ar"
		self.assertEqual(charts.get(chart_name=chart_name, refresh=0)["labels"], data["labels"])

	def test_charts_of_other_doctypes_are_left_to_frappe(self):
		values = {"chart_type": "Count", "based_on": "creation", "timespan": "Last Year"}
		with patch(
			"frappe.desk.doctype.dashboard_chart.dashboard_chart.get", return_value={"labels": []}
		) as original:
			self.assertEqual(
				self.chart("User", [], timeseries=1, time_interval="Yearly", **values), {"labels": []}
			)
		self.assertEqual(original.call_args.kwargs["refresh"], 1)

	def test_camera_and_siraj_dispatch_both_keep_camera_dates_ordered(self):
		camera = make_camera().name
		for day, count in (("2026-01-05", 2), ("2026-01-28", 1), ("2026-01-12", 3)):
			for hour in range(count):
				make_event(camera, f"{day} {8 + hour:02}:00:00")
		chart = self.insert(
			"Dashboard Chart",
			chart_name=unique("Dispatch chart"),
			document_type="Motion Event",
			chart_type="Count",
			type="Bar",
			based_on="detected_at",
			timeseries=1,
			timespan="Select Date Range",
			from_date="2026-01-01",
			to_date="2026-01-31",
			time_interval="Daily",
			filters_json=json.dumps([["Motion Event", "camera", "=", camera]]),
		)
		self.addCleanup(frappe.cache.delete_value, f"chart-data:{chart.name}")
		self.request("POST", "/api/method/frappe.desk.doctype.dashboard_chart.dashboard_chart.get")
		charts.install()
		wrapped = charts.dashboard_chart.get_chart_config
		charts.install()
		self.assertIs(charts.dashboard_chart.get_chart_config, wrapped)
		siraj_get = frappe.get_attr("siraj_research.api.charts.get_chart")
		for endpoint in (charts.get, siraj_get):
			with self.subTest(endpoint=endpoint.__module__):
				data = endpoint(chart_name=chart.name, refresh=1)
				values = dict(zip(data["dates"], data["datasets"][0]["values"], strict=True))
				self.assertEqual(list(values), sorted(values))
				self.assertEqual(
					{day: value for day, value in values.items() if value},
					{
						"2026-01-05": 2,
						"2026-01-12": 3,
						"2026-01-28": 1,
					},
				)


class TestOrder(DatabaseTestCase):
	def test_cameras_that_were_never_looked_up_come_last(self):
		area = make_area()
		moments = {"Never 2": None, "Early": "2026-01-01", "Late": "2026-01-02", "Never 1": None}
		for label, moment in moments.items():
			camera = make_camera(area=area, camera_name=f"{label} {self.hash}").name
			frappe.db.set_value("Camera", camera, "lookup_resolved_at", moment and get_datetime(moment))
		rows = geo_location_quality.execute({"camera_area": area})[1]
		found = [row["camera_name"].removesuffix(f" {self.hash}") for row in rows]
		self.assertEqual(found, ["Late", "Early", "Never 1", "Never 2"])


class TestConflicts(DatabaseTestCase):
	class SerializationFailure(Exception):
		"""What PostgreSQL reports when two transactions change the same row."""

		pgcode = "40001"

	class DeadlockDetected(Exception):
		pgcode = "40P01"

	def test_a_job_is_repeated_after_a_conflict(self):
		def job(error: Exception) -> None:
			raise error

		for error, expected in (
			(self.SerializationFailure(), frappe.RetryBackgroundJobError),
			(self.DeadlockDetected(), frappe.RetryBackgroundJobError),
			(frappe.QueryDeadlockError(), frappe.QueryDeadlockError),
			(ValueError(), ValueError),
		):
			with self.subTest(error=type(error).__name__), self.assertRaises(expected):
				repeat_after_conflict(job)(error)
			self.assertEqual(transaction_was_undone(error), not isinstance(error, ValueError))

	def test_the_checks_for_a_second_spelling_wait_for_each_other(self):
		"""So that two requests at the same moment cannot both save a spelling of one name.

		MariaDB refuses the second one through its unique index. PostgreSQL has no such key, because
		*Unique* can be taken off a field in Customize Form, so the checks are held one at a time.
		"""
		doc = frappe.new_doc("Camera Category")
		doc.category_name = f"Gate {frappe.generate_hash(length=8)}"
		with (
			patch("camera_archive_management.utils.database.find_same", return_value=None),
			patch.object(frappe.db, "sql") as sql,
		):
			refuse_same_text(doc)
			# A rename takes the same lock before it compares the names.
			refuse_same_name(frappe._dict(doctype="Camera Category"), None, "Gate 1", doc.category_name)
		if is_postgres():
			self.assertEqual(sql.call_count, 2)
			self.assertIn("pg_advisory_xact_lock", str(sql.call_args_list[0]))
		else:
			self.assertFalse(sql.called)

	def test_maintenance_mode_still_answers(self):
		"""It sends nothing before a request in a read-only transaction, which cannot change its level."""
		self.request("POST", "/api/resource/Motion Event")
		with patch.object(frappe.db, "multisql") as level:
			with frappe.db.read_only():
				self.run_before_request_hooks()
				# The transaction still answers: a statement that fails would abort it on PostgreSQL.
				self.assertGreaterEqual(frappe.db.count("Camera"), 0)
			frappe.flags.read_only = True
			try:
				self.run_before_request_hooks()
			finally:
				frappe.flags.read_only = False
		self.assertFalse(level.called)

	def run_before_request_hooks(self) -> None:
		for hook in frappe.get_hooks("before_request", app_name="camera_archive_management"):
			frappe.get_attr(hook)()

	def test_an_absent_number_series_is_created_without_resetting_an_existing_one(self):
		with (
			patch("camera_archive_management.utils.database.NamingSeries") as naming,
			patch.object(frappe.db, "sql", return_value=()) as sql,
			patch.object(frappe.db, "multisql") as insert,
		):
			naming.return_value.get_prefix.return_value = "CASE-2026-"
			self.assertTrue(_prepare_number_series({"Camera Incident Case"}))
			self.assertIn("tabSeries", sql.call_args.args[0])
			self.assertEqual(insert.call_args.args[1], ("CASE-2026-",))
			self.assertIn("ignore", insert.call_args.args[0]["mariadb"])
			self.assertIn("on conflict", insert.call_args.args[0]["postgres"])
			insert.reset_mock()
			sql.return_value = (("CASE-2026-",),)
			self.assertFalse(_prepare_number_series({"Camera Incident Case"}))
			insert.assert_not_called()

	def test_the_database_keeps_a_counter_created_by_another_request(self):
		prefix = f"CAM-TEST-{self.hash}-"
		with patch("camera_archive_management.utils.database.NamingSeries") as naming:
			naming.return_value.get_prefix.return_value = prefix
			self.assertTrue(_prepare_number_series({"Camera Incident Case"}))
			self.assertEqual(getseries(prefix, 4), "0001")
			self.assertEqual(getseries(prefix, 4), "0002")
			self.assertFalse(_prepare_number_series({"Camera Incident Case"}))
			# Simulate a second request that saw no row before the first request inserted it.
			query = frappe.db.sql

			def stale_check(statement, values=(), **kwargs):
				if isinstance(statement, str) and statement.startswith("select name from `tabSeries`"):
					return ()
				return query(statement, values, **kwargs)

			with patch.object(frappe.db, "sql", side_effect=stale_check):
				self.assertTrue(_prepare_number_series({"Camera Incident Case"}))
			self.assertEqual(getseries(prefix, 4), "0003")

	def test_first_case_number_is_committed_on_an_older_mariadb(self):
		self.request("POST", "/api/resource/Camera%20Incident%20Case")
		with (
			patch("camera_archive_management.utils.database.is_postgres", return_value=False),
			patch("camera_archive_management.utils.database.NamingSeries") as naming,
			patch.object(
				frappe.db,
				"sql",
				side_effect=lambda query, *args, **kwargs: (("innodb_snapshot_isolation", "OFF"),)
				if query.startswith("show variables")
				else (),
			),
			patch.object(frappe.db, "multisql") as write,
			patch.object(frappe.db, "commit") as commit,
		):
			naming.return_value.get_prefix.return_value = "CASE-2026-"
			self.run_before_request_hooks()
			self.assertEqual(write.call_count, 1)
			self.assertIn("insert ignore", write.call_args.args[0]["mariadb"])
			commit.assert_called_once_with()

	def test_requests_that_need_the_next_number_wait_for_each_other(self):
		"""Which requests do so. That it helps is checked on a running site in CI."""
		event = {"doctype": "Motion Event", "camera": "CAM-0001"}
		case = {"doctype": "Camera Incident Case", "title": "Concurrent case"}
		for method, path, form, waits in (
			("POST", "/api/resource/Motion Event", {}, True),
			("POST", "/api/v2/document/CAM Vehicle", {}, True),
			("POST", "/api/resource/Camera%20Incident%20Case", {}, True),
			("POST", "/api/v1/resource/Camera Incident Case", {}, True),
			("POST", "/api/v2/document/Camera Incident Case", {}, True),
			("POST", "/api/method/frappe.client.insert", {"doc": event}, True),
			("POST", "/api/method/frappe.client.insert_many", {"docs": json.dumps([event, case])}, True),
			("POST", "/api/method/frappe.desk.form.save.savedocs", {"doc": json.dumps(case)}, True),
			("POST", "/", {"cmd": "frappe.client.insert", "doctype": "Camera Incident Case"}, True),
			("POST", f"/api/method/{import_camera_bundle.__module__}.import_camera_bundle", {}, True),
			("POST", "/api/method/camera_archive_management.api.camera_table.import_cameras", {}, True),
			("POST", "/api/method/camera_archive_management.api.events.import_events", {}, True),
			("POST", "/api/method/camera_archive_management.api.events.create_sequence", {}, True),
			("POST", "/api/v1/method/camera_archive_management.api.events.create_sequence", {}, True),
			("POST", "/api/v2/method/camera_archive_management.api.events.create_sequence", {}, True),
			("GET", "/api/resource/Motion Event", {}, False),
			("PUT", "/api/resource/Motion Event/MOT-00001", {}, False),
			("POST", "/api/resource/Camera Account", {}, False),
			("POST", "/api/method/frappe.desk.reportview.get", {"doctype": "Camera"}, False),
			("POST", "/api/resource/ToDo", {}, False),
		):
			setting = (("innodb_snapshot_isolation", "ON"),)
			with (
				self.subTest(method=method, path=path),
				patch.object(
					frappe.db,
					"sql",
					side_effect=lambda query, *args, **kwargs: setting
					if query.startswith("show variables")
					else (("existing counter",),),
				),
				patch.object(frappe.db, "multisql") as level,
				patch.object(frappe.db, "commit") as commit,
			):
				self.request(method, path, **form)
				for hook in frappe.get_hooks("before_request", app_name="camera_archive_management"):
					frappe.get_attr(hook)()
				self.assertEqual((level.called, commit.called), (waits, waits))
