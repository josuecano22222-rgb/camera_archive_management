"""New and upgraded sites get the same tables and reference data."""

from __future__ import annotations

import re
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.setup.database import MODULE, ensure_postgres_indexes
from camera_archive_management.setup.seed import seed_core_reference_data
from camera_archive_management.tests.factory import unique
from camera_archive_management.utils.database import is_postgres, same_text

COUNTRIES = "natural-earth-admin0-110m"
UNIQUE_KEYS = {
	"Geo Admin Area": ["dataset", "code"],
	"Geo Boundary": ["dataset", "boundary_code"],
	"Geo Gazetteer Place": ["dataset", "place_code"],
}
INDEXES = {
	"Motion Event": [["detected_at"], ["camera", "detected_at"], ["vehicle", "detected_at"]],
	"Camera": [["account"], ["area"], ["status"]],
	"Camera Area": [["parent_camera_area"]],
	"Geo Admin Area": [["parent_area"]],
	"CAM Vehicle": [["creation"]],
	"Camera Nearby Camera": [["parent"]],
	"Geo Boundary Geometry": [["parent"]],
	"Motion Event Nearby Camera": [["parent"]],
}


def indexes(doctype: str, unique: bool) -> list[list[str]]:
	"""Return the columns of each index in their order."""
	if is_postgres():
		rows = frappe.db.sql(
			"""select i.indexrelid as key_name, pg_get_indexdef(i.indexrelid, position, true) as term
			from pg_index i, generate_series(1, i.indnkeyatts) position
			where i.indrelid = %s::regclass and i.indisunique = %s order by position""",
			(f'"tab{doctype}"', unique),
			as_dict=True,
		)
		for row in rows:
			# A unique text is indexed without case and accents: rtrim(... normalize(column, NFKD) ...)
			folded_column = re.search(r"NORMALIZE\((\w+)", row.term)
			row.column_name = folded_column[1] if folded_column else row.term
	else:
		rows = frappe.db.sql(
			f"""select index_name as key_name, column_name as column_name from information_schema.statistics
			where table_schema = database() and table_name = 'tab{doctype}' and non_unique = {int(not unique)}
			order by seq_in_index""",
			as_dict=True,
		)
	columns: dict[str, list[str]] = {}
	for row in rows:
		columns.setdefault(row.key_name, []).append(row.column_name)
	return list(columns.values())


class TestTables(IntegrationTestCase):
	def test_every_site_has_the_unique_keys(self):
		for doctype, fields in UNIQUE_KEYS.items():
			with self.subTest(doctype=doctype):
				self.assertIn(fields, indexes(doctype, unique=True))

	def test_every_site_has_the_indexes(self):
		for doctype, expected in INDEXES.items():
			for fields in expected:
				with self.subTest(doctype=doctype, fields=fields):
					self.assertIn(fields, indexes(doctype, unique=False))

	def test_the_database_refuses_a_second_boundary_with_the_same_code(self):
		"""Two people can save the same code at the same moment, when neither sees the other's record."""
		seed_core_reference_data()
		boundary = {
			"doctype": "Geo Boundary",
			"dataset": frappe.db.get_value("Geo Dataset", {"dataset_id": COUNTRIES}),
			"boundary_code": unique("CODE"),
			"label": "Test boundary",
			"level": 1,
		}
		square = '{"type":"Polygon","coordinates":[[[1,1],[2,1],[2,2],[1,2],[1,1]]]}'
		boundary["geometries"] = [{"geometry_role": "Resolution", "geojson": square, "srid": 4326}]
		frappe.get_doc(boundary).insert(ignore_permissions=True)
		second = frappe.get_doc(boundary)
		second.flags.prevalidated_boundary_code = True
		with self.assertRaises(frappe.UniqueValidationError):
			second.insert(ignore_permissions=True)


class TestPostgresIndexes(IntegrationTestCase):
	"""What the app adds on PostgreSQL, and that Frappe leaves it alone."""

	def setUp(self):
		super().setUp()
		if not is_postgres():
			self.skipTest("MariaDB needs none of this.")

	def test_another_spelling_is_found_by_an_index(self):
		"""PostgreSQL only uses an index on an expression for exactly the same expression."""
		frappe.db.sql("set local enable_seqscan = off")
		self.addCleanup(frappe.db.sql, "set local enable_seqscan = on")
		for doctype, fieldname in (
			("Camera", "camera_name"),
			("CAM Vehicle", "vehicle_number"),
			("CAM Street", "name"),
		):
			with self.subTest(doctype=doctype):
				condition = same_text(frappe.qb.DocType(doctype)[fieldname], "Any text")
				query = frappe.qb.from_(doctype).select("name").where(condition).get_sql()
				plan = "\n".join(frappe.db.sql(f"explain {query}", pluck=True))
				self.assertIn(f"tab{doctype}_{fieldname}_name_folded", plan)

	def test_migrating_again_creates_nothing(self):
		with patch.object(frappe.db, "sql_ddl") as ddl, patch.object(frappe.db, "add_index") as add_index:
			ensure_postgres_indexes()
		ddl.assert_not_called()
		add_index.assert_not_called()

	def test_frappe_does_not_drop_indexes_because_of_ours(self):
		"""Frappe drops the index called like a field that it wrongly takes for indexed, on any table."""
		from frappe.database.postgres.schema import PostgresTable

		for doctype in frappe.get_all("DocType", {"module": MODULE, "issingle": 0}, pluck="name"):
			with self.subTest(doctype=doctype):
				table = PostgresTable(doctype)
				table.setup_table_columns()
				for column in table.columns.values():
					column.build_for_alter_table(table.current_columns.get(column.fieldname.lower()))
				dropped = {column.fieldname for column in table.drop_index}
				# These two are part of an index that the app also has on MariaDB.
				expected = {"camera", "vehicle"} if doctype == "Motion Event" else set()
				self.assertEqual(dropped, expected)
				self.assertEqual([column.fieldname for column in table.add_index + table.add_unique], [])


class TestReferenceData(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("reference_data")
		self.addCleanup(frappe.db.rollback, save_point="reference_data")

	def test_a_changed_country_dataset_does_not_stop_a_migration(self):
		seed_core_reference_data()
		dataset = frappe.get_doc("Geo Dataset", {"dataset_id": COUNTRIES})
		dataset.update({"source": "https://example.com/our-own-copy", "license_id": "Internal"})
		dataset.save(ignore_permissions=True)
		outlines = frappe.db.count("Geo Boundary", {"dataset": dataset.name})
		frappe.db.delete("Vehicle Type", {"name": "Bicycle"})

		with patch("builtins.print") as printed:
			created = seed_core_reference_data()

		self.assertIn(COUNTRIES, printed.call_args.args[0], "The person who migrates has to know")
		self.assertTrue(
			frappe.db.exists("Vehicle Type", "Bicycle"), "The other reference data is still restored"
		)
		self.assertEqual((created["datasets"], created["country_boundaries"]), (0, 0))
		dataset.reload()
		self.assertEqual(
			(dataset.source, dataset.license_id), ("https://example.com/our-own-copy", "Internal")
		)
		self.assertEqual(frappe.db.count("Geo Boundary", {"dataset": dataset.name}), outlines)

	def test_only_missing_records_are_created(self):
		seed_core_reference_data()
		created = seed_core_reference_data()
		created.pop("expected_country_boundaries")
		self.assertEqual(set(created.values()), {0})
		outline = frappe.db.get_value("Geo Boundary", {"boundary_code": ["is", "set"], "level": 0})
		frappe.delete_doc("Geo Boundary", outline, ignore_permissions=True, force=True)
		self.assertEqual(seed_core_reference_data()["country_boundaries"], 1)
