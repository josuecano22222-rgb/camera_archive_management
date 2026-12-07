from __future__ import annotations

import json

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.geo.files import resolve_private_source_file
from camera_archive_management.jobs.geo import _private_file_content


class TestPrivateSourceFileResolution(IntegrationTestCase):
	"""Several File rows can share one file_url; the source lookup must not depend on DB order."""

	def setUp(self):
		super().setUp()
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, self.original_user)
		# Unique content per test so Frappe's content-hash de-duplication only joins our own rows.
		self.content = json.dumps(
			{"type": "FeatureCollection", "features": [], "nonce": frappe.generate_hash()}
		).encode()

	def _file(self, is_private=1, **extra):
		return frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "cam-source-resolution.geojson",
				"content": self.content,
				"is_private": is_private,
				**extra,
			}
		).insert(ignore_permissions=True)

	def _dataset(self, file_url):
		return frappe.get_doc(
			{
				"doctype": "Geo Dataset",
				"dataset_id": f"cam-test-{frappe.generate_hash(length=8)}",
				"label": "Source resolution test",
				"source": "unit test",
				"license_id": "CC0-1.0",
				"attribution": "test",
				"source_file": file_url,
			}
		).insert(ignore_permissions=True)

	def test_duplicate_file_url_resolves_to_the_original_upload(self):
		first = self._file()
		second = self._file()
		self.assertEqual(first.file_url, second.file_url, "Frappe should reuse the URL for identical content")
		self.assertTrue(first.file_url.startswith("/private/files/"))
		for _attempt in range(3):
			self.assertEqual(resolve_private_source_file(first.file_url), first.name)

	def test_row_attached_to_the_dataset_wins(self):
		# An older row with the same URL that belongs to another document. Saving the dataset makes
		# Frappe create a new File attached to it (core attach_files_to_document on_update hook).
		older = self._file(attached_to_doctype="User", attached_to_name="Administrator")
		dataset = self._dataset(older.file_url)
		attached = frappe.db.get_value(
			"File",
			{
				"file_url": older.file_url,
				"is_private": 1,
				"attached_to_doctype": "Geo Dataset",
				"attached_to_name": dataset.name,
			},
			"name",
		)
		self.assertTrue(attached, "Frappe should attach a File row to the dataset on save")
		self.assertNotEqual(attached, older.name)
		self.assertEqual(resolve_private_source_file(older.file_url, dataset.name), attached)
		self.assertEqual(resolve_private_source_file(older.file_url), older.name)

	def test_saving_a_dataset_attaches_the_original_upload(self):
		upload = self._file()
		dataset = self._dataset(upload.file_url)
		self.assertEqual(
			frappe.db.get_value("File", upload.name, ["attached_to_doctype", "attached_to_name"]),
			("Geo Dataset", dataset.name),
		)
		self.assertEqual(resolve_private_source_file(upload.file_url, dataset.name), upload.name)

	def test_public_rows_are_never_used_as_a_source(self):
		public = self._file(is_private=0)
		self.assertIsNone(resolve_private_source_file(public.file_url))
		with self.assertRaises(frappe.ValidationError):
			self._dataset(public.file_url)
		with self.assertRaises(frappe.ValidationError):
			_private_file_content(public.file_url)

	def test_import_reader_returns_the_resolved_file_content(self):
		first = self._file()
		self._file()
		self.assertEqual(_private_file_content(first.file_url), self.content)

	def test_unknown_url_is_rejected(self):
		self.assertIsNone(resolve_private_source_file("/private/files/does-not-exist.geojson"))
		self.assertIsNone(resolve_private_source_file(""))
		with self.assertRaises(frappe.ValidationError):
			_private_file_content("/private/files/does-not-exist.geojson")
