from __future__ import annotations

import csv
import importlib.util
import json
import re
import unittest
from pathlib import Path

from camera_archive_management.geo.geometry import point_in_geometry

DOCTYPE_DIR = Path(__file__).parent / "doctype"


class TestDocTypeInterfaceMetadata(unittest.TestCase):
	def load_doctype(self, folder: str) -> dict:
		path = DOCTYPE_DIR / folder / f"{folder}.json"
		return json.loads(path.read_text(encoding="utf-8"))

	def test_camera_form_fields_are_grouped_by_workflow(self):
		camera = self.load_doctype("camera")
		fields = {field["fieldname"]: field for field in camera["fields"]}
		order = camera["field_order"]
		labels = {field.get("label") for field in camera["fields"]}
		self.assertTrue(
			{
				"Identity & Ownership",
				"Classification & Deployment",
				"Identifiers & Contact",
				"Network Connection",
				"Access Credentials",
				"Locality & Coordinates",
				"Geographic References & Verification",
				"Siraj Geographic Reference",
				"Lookup Provenance",
				"Operational Notes",
				"Images & Gallery",
				"Related Cameras",
			}
			<= labels
		)
		self.assertLess(order.index("layout_tab_1"), order.index("layout_tab_2"))
		self.assertLess(order.index("layout_tab_2"), order.index("layout_tab_3"))
		self.assertLess(order.index("layout_tab_3"), order.index("layout_tab_4"))
		self.assertLess(order.index("layout_tab_4"), order.index("layout_tab_5"))
		self.assertLess(order.index("country"), order.index("province"))
		self.assertLess(order.index("province"), order.index("city"))
		self.assertLess(order.index("city"), order.index("street"))
		for section in (
			"layout_section_1_3",
			"layout_section_3_3",
			"layout_section_3_4",
			"layout_section_6_2",
			"layout_section_6_3",
		):
			self.assertEqual(fields[section]["fieldtype"], "Section Break")

	def test_all_doctype_field_orders_match_definitions(self):
		definitions = sorted(DOCTYPE_DIR.glob("*/*.json"))
		self.assertEqual(len(definitions), 25)

		for path in definitions:
			with self.subTest(doctype=path.parent.name):
				definition = json.loads(path.read_text(encoding="utf-8"))
				field_names = [field["fieldname"] for field in definition["fields"]]
				self.assertEqual(len(field_names), len(set(field_names)))
				self.assertEqual(len(definition["field_order"]), len(set(definition["field_order"])))
				self.assertEqual(set(definition["field_order"]), set(field_names))

	def test_only_motion_event_is_submittable(self):
		"""Frappe reads a missing flag as 0, so losing it would silently end submit, cancel and amend."""
		definitions = [json.loads(path.read_text(encoding="utf-8")) for path in DOCTYPE_DIR.glob("*/*.json")]
		submittable = {row["name"]: row["is_submittable"] for row in definitions if row.get("is_submittable")}
		self.assertEqual(submittable, {"Motion Event": 1})

	def test_account_linked_cameras_are_independent_camera_records(self):
		camera = self.load_doctype("camera")
		camera_fields = {field["fieldname"]: field for field in camera["fields"]}
		self.assertEqual(camera_fields["account"]["options"], "Camera Account")
		self.assertFalse(
			camera_fields["account"].get("reqd"), "Existing unassigned Cameras remain migratable"
		)
		self.assertTrue(camera_fields["camera_name"].get("unique"), "Each camera display name remains unique")
		self.assertEqual(camera_fields["camera_category"]["options"], "Camera Category")
		self.assertEqual(camera_fields["camera_type"]["label"], "Type")
		self.assertEqual(camera_fields["importance"]["label"], "Priority")
		self.assertEqual(camera_fields["address"]["label"], "Street Address")
		self.assertEqual(camera_fields["country"]["options"], "Country")
		self.assertEqual(camera_fields["province"]["options"], "CAM Governorate")
		self.assertEqual(camera_fields["city"]["options"], "CAM City")
		self.assertEqual(camera_fields["street"]["options"], "CAM Street")
		self.assertEqual(camera_fields["port"]["label"], "Port Number")
		self.assertEqual(camera_fields["location_map_picker"]["fieldtype"], "HTML")
		self.assertEqual(camera_fields["camera_photos_json"]["fieldtype"], "Long Text")
		self.assertFalse(any(field["fieldname"] == "linked_devices" for field in camera["fields"]))
		configuration_fields = {
			"registration_code",
			"email",
			"ip_address",
			"username",
			"password",
			"serial_number",
			"port",
			"note",
		}
		self.assertTrue(configuration_fields <= camera_fields.keys())
		self.assertTrue(
			all(
				camera_fields[field].get("depends_on")
				for field in configuration_fields - {"password", "note"}
			)
		)
		for field in ("note", "camera_number", "installation_notes", "field_of_view", "siraj_place", "area"):
			self.assertTrue(camera_fields[field].get("hidden"))
			self.assertTrue(camera_fields[field].get("read_only"))
		self.assertFalse(camera_fields["layout_section_3_3"].get("hidden"))
		self.assertTrue(camera_fields["siraj_boundary"].get("read_only"))
		self.assertFalse(camera_fields["siraj_boundary"].get("hidden"))
		self.assertEqual(camera_fields["siraj_boundary"]["options"], "Admin Boundary")

		account = self.load_doctype("camera_account")
		account_fields = {field["fieldname"]: field for field in account["fields"]}
		self.assertEqual(account["autoname"], "field:account_name")
		self.assertEqual(account_fields["camera_overview"]["fieldtype"], "HTML")
		self.assertIn("Linked Devices / Cameras", [field.get("label") for field in account["fields"]])
		self.assertEqual(self.load_doctype("camera_category")["autoname"], "field:category_name")
		account_api = (Path(__file__).parents[1] / "api" / "accounts.py").read_text(encoding="utf-8")
		self.assertIn('"primary_image"', account_api)
		self.assertIn("limit=0", account_api, "Account overview must not impose a camera-count cap")
		for secret_field in ("password", "username", "secondary_secret", "ip_address"):
			self.assertNotIn(f'"{secret_field}"', account_api)

	def test_camera_locality_catalog_is_parented_and_country_consistent(self):
		governorate = self.load_doctype("cam_governorate")
		city = self.load_doctype("cam_city")
		street = self.load_doctype("cam_street")

		def fields(definition):
			return {field["fieldname"]: field for field in definition["fields"]}

		gov_fields = fields(governorate)
		city_fields = fields(city)
		street_fields = fields(street)
		self.assertEqual(governorate["name"], "CAM Governorate")
		self.assertEqual(gov_fields["country"]["options"], "Country")
		self.assertEqual(city_fields["governorate"]["options"], "CAM Governorate")
		self.assertEqual(city_fields["country"]["options"], "Country")
		self.assertTrue(city_fields["country"].get("read_only"))
		self.assertEqual(street_fields["city"]["options"], "CAM City")
		self.assertEqual(street_fields["governorate"]["options"], "CAM Governorate")
		self.assertEqual(street_fields["country"]["options"], "Country")
		self.assertTrue(street_fields["governorate"].get("read_only"))
		self.assertTrue(street_fields["country"].get("read_only"))
		for doctype, controller, title_field in (
			(governorate, "cam_governorate.py", "governorate_name"),
			(city, "cam_city.py", "city_name"),
			(street, "cam_street.py", "street_name"),
		):
			self.assertEqual(
				doctype["autoname"],
				"",
				"Controller naming uses the place label with collision-safe parent context",
			)
			self.assertEqual(doctype["title_field"], title_field)
			controller_source = (
				DOCTYPE_DIR / doctype["name"].lower().replace(" ", "_") / controller
			).read_text(encoding="utf-8")
			self.assertIn("def autoname(self)", controller_source)
			self.assertIn("set_human_location_name", controller_source)
			self.assertIn("CAM Geo Administrator", {perm["role"] for perm in doctype["permissions"]})
		category = self.load_doctype("camera_category")
		account = self.load_doctype("camera_account")
		self.assertEqual(category["autoname"], "field:category_name")
		self.assertEqual(account["autoname"], "field:account_name")
		patches = (Path(__file__).parents[1] / "patches.txt").read_text(encoding="utf-8")
		self.assertLess(
			patches.index("camera_archive_management.patches.v1_0.migrate_camera_location_catalogs"),
			patches.index("camera_archive_management.patches.v1_0.rename_camera_location_ids"),
		)
		camera_script = (DOCTYPE_DIR / "camera" / "camera.js").read_text(encoding="utf-8")
		self.assertIn('frm.set_query("province"', camera_script)
		self.assertIn('frm.set_query("city"', camera_script)
		self.assertIn('frm.set_query("street"', camera_script)
		self.assertIn("set_camera_location_chain", camera_script)

	def test_core_reference_catalog_is_separate_from_opt_in_demo_scenario(self):
		catalog_path = Path(__file__).parents[1] / "data" / "core_reference_data.json"
		catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
		self.assertGreaterEqual(len(catalog["camera_types"]), 5)
		self.assertGreaterEqual(len(catalog["vehicle_types"]), 6)
		for rows in catalog.values():
			self.assertEqual(len({row["type_name"] for row in rows}), len(rows))
		demo_source = (Path(__file__).parents[1] / "setup" / "demo_data.py").read_text(encoding="utf-8")
		self.assertIn("SYNTHETIC DEMO DATA", demo_source)
		self.assertIn('frappe.conf.get("camera_archive_allow_demo_data") is not True', demo_source)
		self.assertIn("save_file(", demo_source)
		assets = Path(__file__).parents[1] / "data" / "demo_camera_images"
		images = sorted(assets.glob("camera_*.png"))
		self.assertEqual(len(images), 12)
		for image in images:
			with self.subTest(image=image.name):
				self.assertTrue(image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
				self.assertLess(image.stat().st_size, 100_000)
		vehicle_assets = Path(__file__).parents[1] / "data" / "demo_vehicle_images"
		vehicle_images = sorted(vehicle_assets.glob("*.png"))
		self.assertEqual(len(vehicle_images), 4)
		for image in vehicle_images:
			self.assertTrue(image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
		self.assertNotIn("demo_data", (Path(__file__).parents[1] / "hooks.py").read_text(encoding="utf-8"))

	def test_global_country_core_dataset_is_pinned_and_contains_jordan(self):
		data_dir = Path(__file__).parents[1] / "data"
		world = json.loads((data_dir / "natural_earth_admin0_countries.geojson").read_text(encoding="utf-8"))
		self.assertEqual(world["type"], "FeatureCollection")
		self.assertGreater(len(world["features"]), 150)
		jordan = [feature for feature in world["features"] if feature["properties"]["boundary_code"] == "JOR"]
		self.assertEqual(len(jordan), 1)
		self.assertEqual(jordan[0]["properties"]["label"], "Jordan")
		self.assertTrue(point_in_geometry(35.93, 31.95, jordan[0]["geometry"]))  # Amman, Jordan
		self.assertFalse(point_in_geometry(32.0, 32.0, jordan[0]["geometry"]))
		geography = (
			(Path(__file__).parents[1] / "geo" / "natural_earth.py").read_text(encoding="utf-8").lower()
		)
		self.assertIn("public domain", geography)
		self.assertIn("not legal, cadastral, or authoritative sovereignty boundaries", geography)
		self.assertIn("countries_110m", geography)
		seed = (Path(__file__).parents[1] / "setup" / "seed.py").read_text(encoding="utf-8").lower()
		self.assertIn("siraj owns all new geographic data", seed)

	def test_workspace_dashboard_has_charts_and_shortcuts_for_all_standalone_doctypes(self):
		workspace_path = (
			Path(__file__).parent
			/ "workspace"
			/ "camera_archive_management"
			/ "camera_archive_management.json"
		)
		workspace = json.loads(workspace_path.read_text(encoding="utf-8"))
		links = json.loads(workspace["content"])
		shortcut_names = {shortcut.get("label") for shortcut in workspace["shortcuts"]}
		self.assertIn("Camera Account", shortcut_names)
		self.assertIn("Camera Category", shortcut_names)
		self.assertIn("CAM Governorate", shortcut_names)
		self.assertIn("CAM City", shortcut_names)
		self.assertIn("CAM Street", shortcut_names)
		content_shortcuts = {
			row.get("data", {}).get("shortcut_name") for row in links if row.get("type") == "shortcut"
		}
		self.assertIn("Camera Account", content_shortcuts)
		self.assertIn("Camera Category", content_shortcuts)
		self.assertIn("CAM Governorate", content_shortcuts)
		self.assertIn("CAM City", content_shortcuts)
		self.assertIn("CAM Street", content_shortcuts)
		workspace_link_names = set()
		for ws_path in sorted((Path(__file__).parent / "workspace").glob("*/*.json")):
			ws = json.loads(ws_path.read_text(encoding="utf-8"))
			workspace_link_names |= {
				row.get("link_to") for row in ws.get("links", []) if row.get("link_type") == "DocType"
			}
		standalone_doctypes = {
			definition["name"]
			for path in DOCTYPE_DIR.glob("*/*.json")
			for definition in [json.loads(path.read_text(encoding="utf-8"))]
			if not definition.get("istable")
		}
		self.assertTrue(standalone_doctypes <= workspace_link_names)
		self.assertNotIn("camera-archive-overview", {row.get("link_to") for row in workspace["shortcuts"]})
		self.assertFalse(
			any(row.get("data", {}).get("shortcut_name") == "Camera Archive Overview" for row in links)
		)
		self.assertFalse(any(row.get("link_to") == "camera-archive-overview" for row in workspace["links"]))
		self.assertFalse((Path(__file__).parent / "page" / "camera_archive_overview").exists())
		self.assertIn(
			"camera_archive_management.patches.v1_0.remove_camera_archive_overview_page",
			(Path(__file__).parents[1] / "patches.txt").read_text(encoding="utf-8"),
		)
		chart_names = {row["chart_name"] for row in workspace["charts"]}
		chart_fixtures = json.loads(
			(Path(__file__).parents[1] / "fixtures" / "dashboard_chart.json").read_text(encoding="utf-8")
		)
		self.assertEqual(chart_names, {chart["chart_name"] for chart in chart_fixtures})
		self.assertEqual(len(chart_names), 5)
		for chart in chart_fixtures:
			self.assertEqual(chart["name"], chart["chart_name"])
			self.assertTrue(chart["roles"])
			self.assertIn(chart["document_type"], standalone_doctypes)

	def test_import_permissions_match_doctype_importability(self):
		definitions = sorted(DOCTYPE_DIR.glob("*/*.json"))
		for path in definitions:
			with self.subTest(doctype=path.parent.name):
				definition = json.loads(path.read_text(encoding="utf-8"))
				import_permissions = [
					perm for perm in definition.get("permissions", []) if perm.get("import")
				]
				if import_permissions:
					self.assertTrue(definition.get("allow_import"), "Import permission requires allow_import")
					self.assertFalse(definition.get("issingle"), "Single DocTypes cannot be imported")
					self.assertFalse(
						definition.get("istable"), "Child DocTypes are not independently imported"
					)
		self.assertTrue(self.load_doctype("camera").get("allow_import"))

	def test_retired_archive_and_credential_doctypes_leave_no_trace(self):
		for folder in ("archive_asset", "archive_ingest_batch", "archive_settings", "camera_credential"):
			self.assertFalse((DOCTYPE_DIR / folder).exists(), f"{folder} must stay removed")
		self.assertFalse((Path(__file__).parent / "report" / "archive_integrity").exists())
		for folder in ("archive_assets", "pending_archive_index", "failed_ingest_batches"):
			self.assertFalse((Path(__file__).parent / "number_card" / folder).exists())
		hooks = (Path(__file__).parents[1] / "hooks.py").read_text(encoding="utf-8")
		for retired in ("Archive Asset", "Archive Ingest Batch", "Archive Settings", "Camera Credential"):
			self.assertNotIn(retired, hooks)
		patches = (Path(__file__).parents[1] / "patches.txt").read_text(encoding="utf-8")
		self.assertIn("camera_archive_management.patches.v1_0.merge_camera_credentials", patches)
		self.assertIn("camera_archive_management.patches.v1_0.remove_archive_doctypes", patches)

	def test_camera_credentials_are_plain_text_and_system_manager_only(self):
		camera = self.load_doctype("camera")
		fields = {field["fieldname"]: field for field in camera["fields"]}
		value_fields = ("username", "password", "secondary_secret")
		profile_fields = ("credential_label", "credentials_active", "last_rotated_at", "credential_notes")
		for fieldname in value_fields:
			self.assertEqual(fields[fieldname].get("permlevel"), 1)
			self.assertFalse(
				fields[fieldname].get("in_list_view"), "Do not expose credentials in default list rows"
			)
		self.assertEqual(fields["password"]["fieldtype"], "Data")
		self.assertEqual(fields["secondary_secret"]["fieldtype"], "Data")
		self.assertEqual(fields["password"].get("permlevel"), 1)
		self.assertEqual(fields["secondary_secret"].get("permlevel"), 1)
		self.assertIn("Plain-text", fields["password"]["description"])
		self.assertIn("Plain-text", fields["secondary_secret"]["description"])
		camera_permissions = {
			perm["role"]: perm for perm in camera["permissions"] if not perm.get("permlevel")
		}
		self.assertTrue(camera_permissions["CAM Viewer"].get("read"))
		self.assertTrue(camera_permissions["CAM Viewer"].get("export"))
		self.assertTrue(camera_permissions["CAM Analyst"].get("read"))
		self.assertTrue(camera_permissions["CAM Analyst"].get("export"))
		self.assertTrue(camera_permissions["CAM Operator"].get("read"))
		self.assertFalse(camera_permissions["CAM Operator"].get("export"))
		for fieldname in profile_fields:
			self.assertEqual(fields[fieldname].get("permlevel"), 1)
		high_perm = [perm for perm in camera["permissions"] if perm.get("permlevel")]
		self.assertEqual(len(high_perm), 1)
		self.assertEqual(high_perm[0]["role"], "System Manager")
		self.assertTrue(high_perm[0].get("read"))
		self.assertTrue(high_perm[0].get("write"))
		self.assertNotIn("username", camera["search_fields"])
		self.assertNotIn("password", camera["search_fields"])
		patches = (Path(__file__).parents[1] / "patches.txt").read_text(encoding="utf-8")
		self.assertLess(
			patches.index("camera_archive_management.patches.v1_0.plaintext_camera_credentials"),
			patches.index("camera_archive_management.patches.v1_0.merge_camera_credentials"),
			"Preserve pre-existing Camera secrets before the legacy credential merge can overwrite them.",
		)
		self.assertIn(
			"camera_archive_management.patches.v1_0.migrate_camera_credentials_to_plaintext", patches
		)
		self.assertGreater(
			patches.index("camera_archive_management.patches.v1_0.migrate_camera_credentials_to_plaintext"),
			patches.index("camera_archive_management.patches.v1_0.merge_camera_credentials"),
		)
		camera_script = (DOCTYPE_DIR / "camera" / "camera.js").read_text(encoding="utf-8")
		self.assertIn("plain text in the database and restricted to System Managers", camera_script)
		self.assertIn('__("Record rotation")', camera_script)
		self.assertIn("frappe.datetime.now_datetime()", camera_script)

	def test_nested_table_targets_exist(self):
		for path in sorted(DOCTYPE_DIR.glob("*/*.json")):
			definition = json.loads(path.read_text(encoding="utf-8"))
			for field in definition["fields"]:
				if field["fieldtype"] == "Table":
					child_folder = field["options"].lower().replace(" ", "_")
					self.assertTrue((DOCTYPE_DIR / child_folder / f"{child_folder}.json").is_file())

	def test_views_are_enabled_only_where_schema_supports_them(self):
		camera = self.load_doctype("camera")
		location_field = next(f for f in camera["fields"] if f["fieldname"] == "location")
		self.assertEqual(location_field["fieldtype"], "Long Text")
		self.assertEqual(
			location_field["hidden"],
			1,
			"Keep the historical geolocation data while avoiding a duplicate native map in the form",
		)
		self.assertEqual(camera["image_field"], "primary_image")
		map_script = Path(__file__).parent / "page" / "camera_archive_map" / "camera_archive_map.js"
		self.assertIn("iconAnchor: [24, 62]", map_script.read_text(encoding="utf-8"))
		camera_fields = {field["fieldname"]: field for field in camera["fields"]}
		self.assertEqual(camera_fields["importance"]["options"].splitlines()[0], "")
		event_fields = {field["fieldname"]: field for field in self.load_doctype("motion_event")["fields"]}
		self.assertEqual(event_fields["importance"]["options"].splitlines()[0], "")
		self.assertEqual(camera_fields["camera_photos_json"]["fieldtype"], "Long Text")
		self.assertEqual(camera_fields["camera_photo_gallery"]["fieldtype"], "HTML")
		self.assertFalse((DOCTYPE_DIR / "camera_photo" / "camera_photo.json").exists())
		for folder in ("camera", "cam_vehicle", "motion_event", "vehicle_type"):
			fields = {field["fieldname"]: field for field in self.load_doctype(folder)["fields"]}
			self.assertEqual(fields["is_demo_record"]["fieldtype"], "Check")
			self.assertEqual(fields["demo_scenario"]["fieldtype"], "Data")
		map_script_text = map_script.read_text(encoding="utf-8")
		self.assertIn('split("T", 1)', map_script_text)
		self.assertIn("daySpan", map_script_text)
		self.assertIn("Math.max(1, Math.min(12, slot - 4))", map_script_text)
		picker_script = (DOCTYPE_DIR / "camera" / "camera.js").read_text(encoding="utf-8")
		self.assertIn("render_camera_location_picker(frm)", picker_script)
		self.assertIn("new geo.ViewEditor", picker_script)
		self.assertIn("reposition: true", picker_script)
		hooks_path = Path(__file__).parents[1] / "hooks.py"
		hooks_spec = importlib.util.spec_from_file_location("cam_hooks_under_test", hooks_path)
		hooks_module = importlib.util.module_from_spec(hooks_spec)
		hooks_spec.loader.exec_module(hooks_module)
		assets = [*hooks_module.app_include_js, *hooks_module.app_include_css]
		self.assertEqual(
			[url.partition("?v=")[0] for url in assets],
			[
				"/assets/camera_archive_management/js/camera_i18n.js",
				"/assets/camera_archive_management/js/camera_natural_earth.js",
				"/assets/camera_archive_management/js/camera_fov.js",
				"/assets/camera_archive_management/js/camera_geo_tools.js",
				"/assets/camera_archive_management/js/camera_offline_maps.js",
				"/assets/camera_archive_management/js/camera_map_tools.js",
				"/assets/camera_archive_management/js/camera_workflows.js",
				"/assets/camera_archive_management/js/camera_onboarding_panel.js",
				"/assets/camera_archive_management/css/camera_archive.css",
				"/assets/camera_archive_management/css/camera_natural_earth.css",
				"/assets/camera_archive_management/css/camera_geo_tools.css",
				"/assets/camera_archive_management/css/camera_onboarding_panel.css",
			],
		)
		# Production serves assets with a cache time of a year, so a changed file needs a new URL.
		for url in assets:
			self.assertRegex(url, r"\?v=[0-9a-f]{12}$")
		camera_list_script = (DOCTYPE_DIR / "camera" / "camera_list.js").read_text(encoding="utf-8")
		self.assertIn("get_custom_map_coords", camera_list_script)
		self.assertIn("render_map_data", camera_list_script)
		self.assertIn("camera_map_detail_card", camera_list_script)
		self.assertIn("mouseover", camera_list_script)
		self.assertIn("marker.openPopup()", camera_list_script)
		self.assertIn("originalEvent?.stopPropagation()", camera_list_script)
		self.assertIn("disableClickPropagation", camera_list_script)
		self.assertIn("autoPanPaddingTopLeft", camera_list_script)
		self.assertIn("CAM City", camera_list_script)
		self.assertIn("Type & Status", camera_list_script)
		self.assertIn("Gallery & Actions", camera_list_script)
		self.assertIn("Camera identity", camera_list_script)
		self.assertIn("Geographic context", camera_list_script)
		self.assertIn("Coordinate quality", camera_list_script)
		self.assertIn("Photo gallery", camera_list_script)
		self.assertIn('__("Events")', camera_list_script)
		self.assertIn("cam_native_safe_text(camera.latitude)", camera_list_script)
		self.assertIn("safe_camera_image_url(photo?.url)", camera_list_script)
		self.assertIn("View camera photo gallery", camera_list_script)
		self.assertIn("ip_address", camera_list_script)
		self.assertNotIn('"username"', camera_list_script)
		self.assertNotIn('"password"', camera_list_script)
		self.assertIn("camera_pin_initials", map_script_text)
		self.assertIn("camera.latest_activity", map_script_text)
		self.assertIn('sirajIcons.pin("Camera"', map_script_text)
		self.assertIn('sirajIcons.pin("Camera"', camera_list_script)
		self.assertIn("sx-pin-wrapper", map_script_text)
		self.assertIn("is-selected", map_script_text)
		self.assertIn("autoPanPaddingTopLeft", map_script_text)
		self.assertIn("CAM City", map_script_text)
		self.assertIn("Type & Status", map_script_text)
		self.assertIn("Gallery & Actions", map_script_text)
		self.assertIn("Camera identity", map_script_text)
		self.assertIn("Geographic context", map_script_text)
		self.assertIn("Coordinate quality", map_script_text)
		self.assertIn("Photo gallery", map_script_text)
		self.assertIn("append_archive_camera_info_group", map_script_text)
		self.assertIn(
			"cam-camera-gallery",
			(Path(__file__).parents[1] / "public" / "css" / "camera_archive.css").read_text(encoding="utf-8"),
		)
		camera_css = (Path(__file__).parents[1] / "public" / "css" / "camera_archive.css").read_text(
			encoding="utf-8"
		)
		self.assertIn("cam-camera-detail-card", camera_css)
		self.assertIn(".form-section.siraj-location-section .siraj-coord-group", camera_css)
		self.assertIn("flex: 0 0 100%", camera_css)
		map_css_text = (Path(__file__).parents[1] / "public" / "css" / "camera_archive.css").read_text(
			encoding="utf-8"
		)
		self.assertIn(".cam-camera-card-section", map_css_text)
		self.assertIn(".cam-camera-card-coordinate", map_css_text)
		self.assertIn("height: 128px", map_css_text)
		for feature in (
			"Measure distance",
			"Measure area",
			"Locate me",
			"Country borders",
			"cam-map-time",
			"include_demo",
			"cam-map-activity-chart",
			"render_map_insights",
			"data-kpi-vehicles",
			"cam-map-status",
			'data-cam-link="area"',
			"camera_status",
			"has_page_route_options",
			"CAM_MAP_OFFLINE_DB",
			"cache_map_snapshot",
			"cache_viewed_detail",
			"show_cached_popup_details",
			"cam-map-save-offline",
			"cam-map-show-saved",
			"Not saved for offline use",
			"maxNativeZoom",
			"update_tile_telemetry",
			"cam-map-tile-telemetry",
			"cam-camera-status-${status}",
			"cam-pin-selected",
			"sync_page_route_to_controls",
			"Cameras in view",
			"Recent motion events",
			"Coordinate latitude snapshot",
			"cam-map-fit",
			"Fit results",
			"fit_map_to_results(page)",
			"cam_map_auto_fitted",
			"cam_map_user_navigated",
			"errorTileUrl",
			"missing_tile_fallback",
			'cam-map-include-demo").addEventListener',
			"cam-camera-card-avatar",
			"cam-camera-card-meta",
			"cam-camera-card-coordinate",
			"Gallery & Actions",
			"Type & Status",
			"cam-camera-gallery",
			"show_image_unavailable",
		):
			self.assertIn(feature, map_script_text)

		arabic_translations = (Path(__file__).parents[1] / "translations" / "ar.csv").read_text(
			encoding="utf-8"
		)
		self.assertIn("Fit results,احتواء النتائج", arabic_translations)
		self.assertIn("Tile unavailable,المربع غير متاح", arabic_translations)
		self.assertIn("Type & Status,النوع والحالة", arabic_translations)
		self.assertIn("Gallery & Actions,المعرض والإجراءات", arabic_translations)

		self.assertFalse((DOCTYPE_DIR / "camera_area").exists())
		self.assertEqual(self.load_doctype("geo_admin_area")["is_tree"], 1)

		vehicle = self.load_doctype("cam_vehicle")
		self.assertEqual(vehicle["image_field"], "vehicle_list_image")
		vehicle_type = self.load_doctype("vehicle_type")
		self.assertEqual(vehicle_type["image_field"], "vehicle_type_image")

		for folder in ("geo_admin_area", "geo_gazetteer_place"):
			fields = {field["fieldname"] for field in self.load_doctype(folder)["fields"]}
			self.assertTrue({"latitude", "longitude"} <= fields)

		boundary = self.load_doctype("geo_boundary")
		boundary_fields = {field["fieldname"] for field in boundary["fields"]}
		self.assertNotIn("latitude", boundary_fields)
		self.assertNotIn("longitude", boundary_fields)
		for folder in ("geo_boundary", "motion_event"):
			list_script = (DOCTYPE_DIR / folder / f"{folder}_list.js").read_text(encoding="utf-8")
			self.assertIn("get_custom_map_coords", list_script)

	def test_natural_earth_ui_strings_have_arabic_translations(self):
		app_root = Path(__file__).parents[1]
		with open(app_root / "translations" / "ar.csv", encoding="utf-8") as handle:
			arabic = {row[0]: row[1] for row in csv.reader(handle) if len(row) > 1}
		script = (app_root / "public" / "js" / "camera_natural_earth.js").read_text(encoding="utf-8")
		literals = set(re.findall(r'__\(\s*"((?:[^"\\]|\\.)*)"\s*[,)]', script))
		literals |= set(re.findall(r"__\(\s*'((?:[^'\\]|\\.)*)'\s*[,)]", script))
		label_block = re.search(r"PROFILE_LABELS = \{(.*?)\};", script, re.S).group(1)
		literals |= set(re.findall(r':\s*"([^"]+)"', label_block))
		from camera_archive_management.geo import natural_earth

		for spec in natural_earth._PRESENTATION.values():
			literals.add(spec[1])
		literals.add("Public Domain")
		literals.add(
			"Siraj Research supplies this data. Higher-detail layers are available when provisioned in Siraj; population and GDP are estimates, not live statistics."
		)
		missing = sorted(text for text in literals if not arabic.get(text, "").strip())
		self.assertEqual(missing, [], f"Untranslated Natural Earth strings: {missing}")


if __name__ == "__main__":
	unittest.main()
