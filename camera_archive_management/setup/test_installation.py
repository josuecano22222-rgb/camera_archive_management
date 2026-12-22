"""New and upgraded sites get the same tables and reference data."""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.setup.seed import seed_core_reference_data
from camera_archive_management.tests.factory import unique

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
}


def indexes(doctype: str, unique: bool) -> list[list[str]]:
	rows = frappe.db.sql(f"show index from `tab{doctype}` where Non_unique = {int(not unique)}", as_dict=True)
	columns: dict[str, dict[int, str]] = {}
	for row in rows:
		columns.setdefault(row.Key_name, {})[row.Seq_in_index] = row.Column_name
	return [[names[position] for position in sorted(names)] for names in columns.values()]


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
