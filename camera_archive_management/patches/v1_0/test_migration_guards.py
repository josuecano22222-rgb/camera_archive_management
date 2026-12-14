from __future__ import annotations

from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.patches.v1_0 import (
	assert_doctype_namespace,
	ensure_child_table_columns,
	ensure_unique_keys,
	merge_camera_credentials,
	migrate_camera_credentials_to_plaintext,
	migrate_camera_location_catalogs,
	migrate_camera_photo_gallery,
	normalize_camera_geolocation,
	plaintext_camera_credentials,
	remove_archive_doctypes,
	rename_camera_location_ids,
	rename_geo_settings,
	rename_vehicle_camera,
)


class TestMigrationGuards(IntegrationTestCase):
	def test_camera_geolocation_patch_wraps_legacy_point_for_native_map(self):
		row = frappe._dict(
			name="CAM-LEGACY-POINT",
			location='{"type":"Point","coordinates":[4.90000000000000000001,52.30000000000000000002]}',
			latitude="52.30000000000000000002",
			longitude="4.90000000000000000001",
		)
		with (
			patch.object(frappe, "get_all", return_value=[row]),
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(frappe, "logger"),
		):
			normalize_camera_geolocation.execute()
		updates = set_value.call_args.args[2]
		self.assertIn('"type":"FeatureCollection"', updates["location"])
		self.assertIn('"point_type":"marker"', updates["location"])
		self.assertIn("[4.90000000000000000001,52.30000000000000000002]", updates["location"])

	def test_namespace_check_is_repeatable_when_no_app_tables_exist_yet(self):
		with patch.object(frappe.db, "exists", return_value=False):
			assert_doctype_namespace.execute()
			assert_doctype_namespace.execute()

	def test_camera_photo_gallery_patch_is_noop_when_legacy_doctype_is_absent(self):
		with (
			patch.object(frappe.db, "exists", return_value=False),
			patch.object(frappe.db, "table_exists", return_value=False),
		):
			migrate_camera_photo_gallery.execute()
			migrate_camera_photo_gallery.execute()

	def _run_gallery_migration_with_file(self, file_doc):
		legacy_row = frappe._dict(
			name="CAM-PHOTO-1",
			parent="CAM-1",
			parenttype="Camera",
			parentfield="camera_photos",
			idx=1,
			image="/private/files/legacy-camera.jpg",
			caption="Legacy caption",
			description="Legacy description",
			is_primary=1,
			sort_order=0,
		)

		def get_all(doctype, filters=None, pluck=None, **kwargs):
			if doctype in ("DocField", "Custom Field"):
				return []
			if doctype == "Camera":
				return ["CAM-1"]
			if doctype == "Camera Photo":
				return [legacy_row]
			if doctype == "File":
				if filters and "file_url" in filters:
					return [file_doc] if file_doc else []
				return []
			return []

		with (
			patch.object(
				frappe.db, "exists", side_effect=lambda dt, name: dt == "DocType" and name == "Camera Photo"
			),
			patch.object(frappe.db, "table_exists", side_effect=lambda dt: dt == "Camera Photo"),
			patch.object(
				frappe.db,
				"get_value",
				side_effect=lambda dt, name, field: "Camera Archive Management"
				if dt == "DocType"
				else "camera_archive_management",
			),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "count", return_value=1),
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(frappe, "get_all", side_effect=get_all),
			patch.object(frappe, "delete_doc") as delete_doc,
			patch.object(frappe, "clear_cache"),
		):
			migrate_camera_photo_gallery.execute()
		return set_value.call_args_list, delete_doc

	def test_gallery_reference_scan_uses_the_correct_owner_column_per_doctype(self):
		with patch.object(frappe, "get_all", return_value=[]) as get_all:
			migrate_camera_photo_gallery._assert_no_references()
		self.assertEqual(get_all.call_args_list[0].args[0], "DocField")
		self.assertEqual(get_all.call_args_list[0].kwargs["fields"], ["parent", "fieldname"])
		self.assertEqual(get_all.call_args_list[1].args[0], "Custom Field")
		self.assertEqual(get_all.call_args_list[1].kwargs["fields"], ["dt", "fieldname"])

	def test_gallery_reference_scan_blocks_external_custom_field(self):
		def get_all(doctype, **kwargs):
			if doctype == "Custom Field":
				return [frappe._dict(dt="Camera", fieldname="legacy_photo_link")]
			return []

		with patch.object(frappe, "get_all", side_effect=get_all):
			with self.assertRaises(frappe.ValidationError):
				migrate_camera_photo_gallery._assert_no_references()

	def test_gallery_migration_preserves_metadata_and_reassigns_legacy_file(self):
		file_doc = frappe._dict(
			name="FILE-1",
			file_url="/private/files/legacy-camera.jpg",
			file_name="legacy-camera.jpg",
			attached_to_doctype="Camera Photo",
			attached_to_name="CAM-PHOTO-1",
			attached_to_field=None,
		)
		updates, delete_doc = self._run_gallery_migration_with_file(file_doc)
		file_update = next(args for args, _kwargs in updates if args[0] == "File")
		self.assertEqual(file_update[2]["attached_to_doctype"], "Camera")
		self.assertEqual(file_update[2]["attached_to_name"], "CAM-1")
		camera_update = next(args for args, _kwargs in updates if args[0] == "Camera")
		photos = frappe.parse_json(camera_update[2]["camera_photos_json"])
		self.assertEqual(photos[0]["caption"], "Legacy caption")
		self.assertEqual(photos[0]["description"], "Legacy description")
		self.assertTrue(photos[0]["is_primary"])
		self.assertEqual(camera_update[2]["primary_image"], file_doc.file_url)
		delete_doc.assert_called_once_with("DocType", "Camera Photo", force=True, ignore_permissions=True)

	def test_gallery_migration_keeps_already_camera_attached_file_and_is_repeatable(self):
		file_doc = frappe._dict(
			name="FILE-1",
			file_url="/private/files/legacy-camera.jpg",
			file_name="legacy-camera.jpg",
			attached_to_doctype="Camera",
			attached_to_name="CAM-1",
			attached_to_field=None,
		)
		first_updates, _delete_doc = self._run_gallery_migration_with_file(file_doc)
		second_updates, _delete_doc = self._run_gallery_migration_with_file(file_doc)
		self.assertEqual([args[0] for args, _kwargs in first_updates], ["Camera"])
		self.assertEqual([args[0] for args, _kwargs in second_updates], ["Camera"])
		self.assertEqual(first_updates[0][0][2], second_updates[0][0][2])

	def test_siraj_owned_geo_settings_is_never_renamed(self):
		def exists(doctype, name):
			return doctype == "DocType" and name == "Geo Settings"

		def get_value(doctype, name, fieldname):
			if doctype == "DocType" and name == "Geo Settings":
				return "Siraj Geo Settings"
			if doctype == "Module Def" and name == "Siraj Geo Settings":
				return "siraj_research"
			return None

		with (
			patch.object(frappe.db, "exists", side_effect=exists),
			patch.object(frappe.db, "get_value", side_effect=get_value),
			patch.object(frappe, "rename_doc") as rename_doc,
		):
			rename_geo_settings.execute()
			rename_geo_settings.execute()
		rename_doc.assert_not_called()

	def test_vehicle_rename_fails_closed_on_foreign_target(self):
		def exists(doctype, name):
			return doctype == "DocType" and name == "CAM Vehicle"

		def get_value(doctype, name, fieldname):
			if doctype == "DocType" and name == "CAM Vehicle":
				return "Foreign Module"
			if doctype == "Module Def" and name == "Foreign Module":
				return "another_app"
			return None

		with (
			patch.object(frappe.db, "exists", side_effect=exists),
			patch.object(frappe.db, "table_exists", return_value=False),
			patch.object(frappe.db, "get_value", side_effect=get_value),
			patch.object(frappe, "rename_doc") as rename_doc,
		):
			with self.assertRaises(frappe.ValidationError):
				rename_vehicle_camera.execute()
		rename_doc.assert_not_called()

	def test_absent_credential_sources_are_repeatable(self):
		with (
			patch.object(frappe.db, "exists", return_value=False),
			patch.object(frappe.db, "table_exists", return_value=False),
			patch.object(frappe.db, "has_column", return_value=False),
			patch.object(frappe, "delete_doc") as delete_doc,
		):
			merge_camera_credentials.execute()
			merge_camera_credentials.execute()
		delete_doc.assert_not_called()

	def test_camera_location_migration_builds_parented_catalog_and_rewrites_camera_refs(self):
		camera = frappe._dict(
			name="CAM-LOCATION-1", country=" netherlands ", province="Flevoland", city="Dronten"
		)
		created = []

		def get_all(doctype, **kwargs):
			if doctype == "Country":
				return [frappe._dict(name="Netherlands")]
			if doctype == "Camera":
				return [camera]
			if doctype in ("CAM Governorate", "CAM City"):
				return []
			return []

		def get_doc(data):
			doc = frappe._dict(data)
			doc.name = "CAM-GOV-1" if data["doctype"] == "CAM Governorate" else "CAM-CITY-1"
			doc.insert = Mock(return_value=doc)
			created.append(doc)
			return doc

		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe, "get_all", side_effect=get_all),
			patch.object(frappe, "get_doc", side_effect=get_doc),
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(frappe, "clear_cache"),
			patch.object(frappe, "logger"),
		):
			migrate_camera_location_catalogs.execute()

		self.assertEqual([doc.doctype for doc in created], ["CAM Governorate", "CAM City"])
		self.assertEqual(created[0].country, "Netherlands")
		self.assertEqual(created[1].governorate, "CAM-GOV-1")
		set_value.assert_called_once_with(
			"Camera",
			"CAM-LOCATION-1",
			{"country": "Netherlands", "province": "CAM-GOV-1", "city": "CAM-CITY-1"},
			update_modified=False,
		)

	def test_camera_location_migration_fails_closed_on_unknown_country(self):
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(
				frappe,
				"get_all",
				side_effect=[[], [frappe._dict(name="CAM-1", country="Atlantis", province="North", city="")]],
			),
			patch.object(frappe, "get_doc") as get_doc,
			patch.object(frappe.db, "set_value") as set_value,
		):
			with self.assertRaises(frappe.ValidationError):
				migrate_camera_location_catalogs.execute()
		get_doc.assert_not_called()
		set_value.assert_not_called()

	def test_location_id_migration_is_repeatable_when_catalogs_are_empty(self):
		with (
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe, "rename_doc") as rename_doc,
			patch.object(frappe, "logger"),
		):
			rename_camera_location_ids.execute()
			rename_camera_location_ids.execute()
		rename_doc.assert_not_called()

	def test_locality_ids_are_place_names_with_parent_context_on_collision(self):
		countries = frappe.get_all("Country", fields=["name"], order_by="name asc", limit=2)
		if len(countries) < 2:
			self.skipTest("Two standard Country records are required to test collision-safe locality names")
		created = []

		def add(doctype, **fields):
			doc = frappe.get_doc({"doctype": doctype, **fields}).insert(ignore_permissions=True)
			created.append((doctype, doc.name))
			return doc

		def cleanup():
			for doctype, name in reversed(created):
				if frappe.db.exists(doctype, name):
					frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)

		self.addCleanup(cleanup)
		tag = frappe.generate_hash(length=8)
		governorate_name = f"CAM Test Governorate {tag}"
		gov_1 = add("CAM Governorate", governorate_name=governorate_name, country=countries[0].name)
		gov_2 = add("CAM Governorate", governorate_name=governorate_name, country=countries[1].name)
		self.assertEqual(gov_1.name, governorate_name)
		self.assertEqual(gov_2.name, f"{governorate_name} - {countries[1].name}")

		city_name = f"CAM Test City {tag}"
		city_1 = add("CAM City", city_name=city_name, governorate=gov_1.name)
		city_2 = add("CAM City", city_name=city_name, governorate=gov_2.name)
		self.assertEqual(city_1.name, city_name)
		self.assertEqual(city_2.name, f"{city_name} - {governorate_name} - {countries[1].name}")

		street_name = f"CAM Test Street {tag}"
		street_1 = add("CAM Street", street_name=street_name, city=city_1.name)
		street_2 = add("CAM Street", street_name=street_name, city=city_2.name)
		self.assertEqual(street_1.name, street_name)
		self.assertEqual(
			street_2.name,
			f"{street_name} - {city_name} - {governorate_name} - {countries[1].name}",
		)

	def test_plaintext_credential_patch_migrates_secrets_and_deletes_auth_rows(self):
		auth_rows = [
			frappe._dict(name="CAM-1", fieldname="password"),
			frappe._dict(name="CAM-1", fieldname="secondary_secret"),
		]
		deleted = set()

		def sql(query, *args, **kwargs):
			if "FROM `__Auth`" not in query:
				return []
			return [row for row in auth_rows if (row.name, row.fieldname) not in deleted]

		stored = {}

		def set_value(doctype, name, fieldname, value, **kwargs):
			stored[(doctype, name, fieldname)] = value

		def delete_auth(doctype, filters):
			deleted.add((filters["name"], filters["fieldname"]))

		with (
			patch.object(frappe.db, "table_exists", side_effect=lambda doctype: doctype != "__Auth"),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe.db, "sql", side_effect=sql),
			patch.object(
				plaintext_camera_credentials,
				"get_decrypted_password",
				side_effect=["PLAINTEXT_PASSWORD", "PLAINTEXT_SECONDARY"] * 2,
			),
			patch.object(
				frappe.db, "get_value", side_effect=lambda dt, name, field: stored.get((dt, name, field))
			),
			patch.object(frappe.db, "set_value", side_effect=set_value) as set_value,
			patch.object(frappe.db, "delete", side_effect=delete_auth) as delete,
			patch.object(frappe, "clear_cache"),
			patch.object(frappe, "logger"),
		):
			plaintext_camera_credentials.execute()

		self.assertEqual(
			set_value.call_args_list[0].args[:4], ("Camera", "CAM-1", "password", "PLAINTEXT_PASSWORD")
		)
		self.assertEqual(
			set_value.call_args_list[1].args[:4],
			("Camera", "CAM-1", "secondary_secret", "PLAINTEXT_SECONDARY"),
		)
		self.assertEqual(
			[c.args for c in delete.call_args_list],
			[
				("__Auth", {"doctype": "Camera", "name": "CAM-1", "fieldname": "password"}),
				("__Auth", {"doctype": "Camera", "name": "CAM-1", "fieldname": "secondary_secret"}),
			],
		)

	def test_post_merge_plaintext_patch_verifies_each_secret_before_deleting_auth(self):
		auth_rows = [frappe._dict(name="CAM-1", fieldname="password")]
		stored = {}

		def set_value(doctype, name, fieldname, value, **kwargs):
			stored[(doctype, name, fieldname)] = value

		def sql(query, *args, **kwargs):
			return auth_rows if "FROM `__Auth`" in query else []

		def delete_auth(doctype, filters):
			auth_rows[:] = [
				row
				for row in auth_rows
				if not (row.name == filters["name"] and row.fieldname == filters["fieldname"])
			]

		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe.db, "sql", side_effect=sql),
			patch.object(
				migrate_camera_credentials_to_plaintext, "get_decrypted_password", return_value="secret"
			),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(
				frappe.db, "get_value", side_effect=lambda dt, name, field: stored.get((dt, name, field))
			),
			patch.object(frappe.db, "set_value", side_effect=set_value) as set_value,
			patch.object(frappe.db, "delete", side_effect=delete_auth) as delete,
			patch.object(frappe, "clear_cache"),
			patch.object(frappe, "logger"),
		):
			migrate_camera_credentials_to_plaintext.execute()
		self.assertEqual(set_value.call_args.args[:4], ("Camera", "CAM-1", "password", "secret"))
		delete.assert_called_once_with(
			"__Auth", {"doctype": "Camera", "name": "CAM-1", "fieldname": "password"}
		)

	def test_credential_version_redaction_removes_secret_changes_but_keeps_other_audit_data(self):
		version = frappe._dict(
			name="VERSION-CAM-1",
			data=frappe.as_json(
				{
					"changed": [
						["password", "old-secret", "new-secret"],
						["camera_name", "Old camera", "New camera"],
						["credential_notes", "old note", "new note"],
					],
					"data_import": False,
				}
			),
		)
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(
				frappe.db,
				"sql",
				side_effect=lambda query, params=None, **kwargs: [version]
				if "FROM `tabVersion`" in query and params[-1] == 0
				else [],
			),
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(frappe, "logger"),
		):
			migrate_camera_credentials_to_plaintext._redact_credential_versions()
		self.assertEqual(set_value.call_args.args[:3], ("Version", "VERSION-CAM-1", "data"))
		redacted = frappe.parse_json(set_value.call_args.args[3])
		self.assertEqual(redacted["changed"], [["camera_name", "Old camera", "New camera"]])
		self.assertFalse(any("secret" in str(item).lower() for item in redacted["changed"]))
		self.assertFalse(any("credential_notes" in str(item) for item in redacted["changed"]))

	def test_post_merge_plaintext_patch_keeps_auth_when_camera_value_conflicts(self):
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(
				frappe.db,
				"sql",
				side_effect=lambda query, *args, **kwargs: [frappe._dict(name="CAM-1", fieldname="password")]
				if "FROM `__Auth`" in query
				else [],
			),
			patch.object(
				migrate_camera_credentials_to_plaintext,
				"get_decrypted_password",
				return_value="encrypted-secret",
			),
			patch.object(frappe.db, "get_value", return_value="different-plain-text"),
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(frappe.db, "delete") as delete,
		):
			with self.assertRaises(frappe.ValidationError):
				migrate_camera_credentials_to_plaintext.execute()
		set_value.assert_not_called()
		delete.assert_not_called()

	def test_post_merge_plaintext_patch_fails_closed_for_orphaned_password_placeholder(self):
		def sql(query, *args, **kwargs):
			if "FROM `__Auth`" in query:
				return []
			if "FROM `tabCamera`" in query:
				return [frappe._dict(name="CAM-1", value="*****")]
			return []

		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "sql", side_effect=sql),
			patch.object(frappe.db, "delete") as delete,
		):
			with self.assertRaises(frappe.ValidationError):
				migrate_camera_credentials_to_plaintext.execute()
		delete.assert_not_called()

	def test_plaintext_credential_patch_fails_closed_if_a_secret_cannot_be_decrypted(self):
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(
				frappe.db,
				"sql",
				side_effect=lambda query, *args, **kwargs: [frappe._dict(name="CAM-1", fieldname="password")]
				if "FROM `__Auth`" in query
				else [],
			),
			patch.object(plaintext_camera_credentials, "get_decrypted_password", return_value=None),
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(frappe.db, "delete") as delete,
		):
			with self.assertRaises(frappe.ValidationError):
				plaintext_camera_credentials.execute()
		set_value.assert_not_called()
		delete.assert_not_called()

	def test_plaintext_credential_patch_fails_closed_on_orphaned_password_placeholder(self):
		def sql(query, *args, **kwargs):
			if "FROM `__Auth`" in query:
				return []
			if "FROM `tabCamera`" in query:
				return [frappe._dict(name="CAM-1", value="*****")]
			return []

		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "sql", side_effect=sql),
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(frappe.db, "delete") as delete,
		):
			with self.assertRaises(frappe.ValidationError):
				plaintext_camera_credentials.execute()
		set_value.assert_not_called()
		delete.assert_not_called()

	def test_credential_merge_moves_secrets_and_retires_the_doctype(self):
		credential_row = frappe._dict(
			name="CRED-1",
			camera="CAM-1",
			credential_label="Main account",
			active=1,
			username="operator",
			last_rotated_at=None,
			notes="",
		)
		camera_doc = frappe._dict(name="CAM-1")
		camera_doc.set = Mock(side_effect=lambda fieldname, value: camera_doc.update({fieldname: value}))
		camera_doc.save = Mock()
		credential_doc = frappe._dict(name="CRED-1", password="*****", secondary_secret=None)
		credential_doc.get_password = Mock(
			side_effect=lambda fieldname, raise_exception=True: "s3cret" if fieldname == "password" else None
		)

		def exists(doctype, name=None):
			if doctype == "DocType":
				return name == "Camera Credential"
			return doctype == "Camera"

		def get_value(doctype, name, fieldname):
			if doctype == "DocType":
				return "Camera Archive Management"
			if doctype == "Module Def":
				return "camera_archive_management"
			return None

		def get_doc(doctype, name=None):
			if doctype == "Camera":
				return camera_doc
			if doctype == "Camera Credential":
				return credential_doc
			raise AssertionError(doctype)

		with (
			patch.object(frappe.db, "exists", side_effect=exists),
			patch.object(
				frappe.db,
				"table_exists",
				side_effect=lambda dt, cached=True: dt in ("Camera", "Camera Credential"),
			),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "sql", return_value=[]),
			patch.object(frappe.db, "get_value", side_effect=get_value),
			patch.object(frappe, "get_all", return_value=[credential_row]),
			patch.object(frappe, "get_doc", side_effect=get_doc),
			patch.object(frappe.db, "delete") as delete,
			patch.object(frappe.db, "sql_ddl") as sql_ddl,
			patch.object(frappe, "delete_doc") as delete_doc,
			patch.object(frappe, "clear_cache"),
			patch.object(frappe, "logger"),
		):
			merge_camera_credentials.execute()

		self.assertEqual(camera_doc.username, "operator")
		self.assertEqual(camera_doc.password, "s3cret")
		self.assertEqual(camera_doc.credential_label, "Main account")
		self.assertEqual(camera_doc.credentials_active, 1)
		camera_doc.save.assert_called_once_with(ignore_permissions=True)
		delete.assert_called_once_with("__Auth", {"doctype": "Camera Credential"})
		sql_ddl.assert_called_once_with("DROP TABLE IF EXISTS `tabCamera Credential`")
		delete_doc.assert_called_once_with(
			"DocType", "Camera Credential", force=True, ignore_permissions=True
		)

	def test_credential_merge_fails_closed_on_duplicate_camera_credentials(self):
		rows = [
			frappe._dict(name="CRED-1", camera="CAM-1"),
			frappe._dict(name="CRED-2", camera="CAM-1"),
		]
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "sql", return_value=[]),
			patch.object(
				frappe.db,
				"get_value",
				side_effect=lambda dt, name, field: "Camera Archive Management"
				if dt == "DocType"
				else "camera_archive_management",
			),
			patch.object(frappe, "get_all", return_value=rows),
			patch.object(frappe, "delete_doc") as delete_doc,
		):
			with self.assertRaises(frappe.ValidationError):
				merge_camera_credentials.execute()
		delete_doc.assert_not_called()

	def test_credential_merge_fails_closed_on_foreign_ownership(self):
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "has_column", return_value=True),
			patch.object(frappe.db, "sql", return_value=[]),
			patch.object(
				frappe.db,
				"get_value",
				side_effect=lambda dt, name, field: "Foreign Module" if dt == "DocType" else "another_app",
			),
			patch.object(frappe, "delete_doc") as delete_doc,
		):
			with self.assertRaises(frappe.PermissionError):
				merge_camera_credentials.execute()
		delete_doc.assert_not_called()

	def test_absent_archive_doctypes_are_repeatable(self):
		with (
			patch.object(frappe.db, "exists", return_value=False),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe.db, "table_exists", return_value=False),
			patch.object(frappe.db, "delete"),
			patch.object(frappe.db, "sql_ddl") as sql_ddl,
			patch.object(frappe, "delete_doc") as delete_doc,
		):
			remove_archive_doctypes.execute()
			remove_archive_doctypes.execute()
		delete_doc.assert_not_called()
		sql_ddl.assert_not_called()

	def test_archive_removal_drops_retired_tables_and_single_values(self):
		with (
			patch.object(frappe.db, "exists", return_value=False),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(
				frappe.db,
				"table_exists",
				side_effect=lambda dt, cached=True: dt in ("Archive Asset", "Archive Ingest Batch"),
			),
			patch.object(frappe.db, "delete") as delete,
			patch.object(frappe.db, "sql_ddl") as sql_ddl,
			patch.object(frappe, "delete_doc") as delete_doc,
		):
			remove_archive_doctypes.execute()
		delete.assert_any_call("Singles", {"doctype": "Archive Settings"})
		self.assertEqual(sql_ddl.call_count, 2)
		sql_ddl.assert_any_call("DROP TABLE IF EXISTS `tabArchive Asset`")
		sql_ddl.assert_any_call("DROP TABLE IF EXISTS `tabArchive Ingest Batch`")
		delete_doc.assert_not_called()

	def test_archive_removal_fails_closed_on_external_link(self):
		external_field = frappe._dict(parent="Motion Event", fieldname="asset", options="Archive Asset")
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(
				frappe.db,
				"get_value",
				side_effect=lambda dt, name, field: "Camera Archive Management"
				if dt == "DocType"
				else "camera_archive_management",
			),
			patch.object(frappe, "get_all", return_value=[external_field]),
			patch.object(frappe, "delete_doc") as delete_doc,
		):
			with self.assertRaises(frappe.ValidationError):
				remove_archive_doctypes.execute()
		delete_doc.assert_not_called()

	def test_archive_removal_preserves_motion_settings_before_deleting(self):
		singles_rows = [
			frappe._dict(field="default_motion_importance", value="High"),
			frappe._dict(field="nearby_camera_radius", value="250"),
		]
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(
				frappe.db,
				"get_value",
				side_effect=lambda dt, name, field: "Camera Archive Management"
				if dt == "DocType"
				else "camera_archive_management",
			),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe.db, "table_exists", return_value=False),
			patch.object(frappe.db, "sql", return_value=singles_rows),
			patch.object(frappe.db, "set_single_value") as set_single_value,
			patch.object(frappe.db, "delete"),
			patch.object(frappe, "delete_doc") as delete_doc,
			patch.object(frappe, "clear_cache"),
		):
			remove_archive_doctypes.execute()
		set_single_value.assert_any_call(
			"CAM Geo Settings", "default_motion_importance", "High", update_modified=False
		)
		set_single_value.assert_any_call(
			"CAM Geo Settings", "nearby_camera_radius", "250", update_modified=False
		)
		self.assertEqual(delete_doc.call_count, 3)
		for call in delete_doc.call_args_list:
			self.assertEqual(call.args[0], "DocType")
			self.assertIn(call.args[1], ("Archive Asset", "Archive Ingest Batch", "Archive Settings"))

	def test_archive_removal_fails_closed_on_conflicting_legacy_settings(self):
		legacy_rows = [
			frappe._dict(
				default_motion_importance="High", enable_nearby_camera_alerts=1, nearby_camera_radius=250
			),
			frappe._dict(
				default_motion_importance="Low", enable_nearby_camera_alerts=1, nearby_camera_radius=250
			),
		]
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(
				frappe.db,
				"get_value",
				side_effect=lambda dt, name, field: "Camera Archive Management"
				if dt == "DocType"
				else "camera_archive_management",
			),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "get_table_columns", return_value=list(legacy_rows[0].keys())),
			patch.object(frappe.db, "sql", side_effect=[[], legacy_rows]),
			patch.object(frappe, "delete_doc") as delete_doc,
		):
			with self.assertRaises(frappe.ValidationError):
				remove_archive_doctypes.execute()
		delete_doc.assert_not_called()

	def test_remove_archive_doctypes_reads_values_not_keys_from_legacy_row(self):
		legacy_rows = [
			{
				"default_motion_importance": "High",
				"enable_nearby_camera_alerts": 1,
				"nearby_camera_radius": 250,
			}
		]
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "get_table_columns", return_value=list(legacy_rows[0].keys())),
			patch.object(frappe.db, "sql", side_effect=[[], legacy_rows]),
		):
			self.assertEqual(remove_archive_doctypes._motion_settings_values(), legacy_rows[0])

	def test_absent_child_and_unique_tables_are_repeatable(self):
		with (
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe.db, "table_exists", return_value=False),
		):
			ensure_child_table_columns.execute()
			ensure_child_table_columns.execute()
			ensure_unique_keys.execute()
			ensure_unique_keys.execute()
