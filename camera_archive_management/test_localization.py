"""Standalone regressions for fixed-value, reference and catalog localization."""

from __future__ import annotations

import ast
import csv
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from camera_archive_management.geo import natural_earth
from camera_archive_management.utils import localization

APP = Path(__file__).parent
CATALOGS = APP / "translations"
DESK = APP / "camera_archive_management"
PUBLIC = APP / "public" / "js"


def catalog(language):
	with (CATALOGS / f"{language}.csv").open(encoding="utf-8", newline="") as file:
		return list(csv.reader(file, strict=True))


def placeholders(value):
	return sorted(re.findall(r"\{[^{}]+\}", value))


def load_module(path, name):
	spec = importlib.util.spec_from_file_location(name, path)
	assert spec and spec.loader
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class Row(dict):
	def __getattr__(self, key):
		return self.get(key)


class TestLocalizationCatalog(unittest.TestCase):
	def test_catalogs_have_matching_unique_two_column_rows_and_placeholders(self):
		catalogs = {}
		for language in ("en", "ar"):
			with self.subTest(language=language):
				rows = catalog(language)
				self.assertTrue(rows)
				self.assertTrue(all(len(row) == 2 and row[0] for row in rows))
				catalogs[language] = dict(rows)
				self.assertEqual(len(catalogs[language]), len(rows))
				for key, value in rows:
					self.assertEqual(placeholders(key), placeholders(value), key)
		self.assertEqual(set(catalogs["en"]), set(catalogs["ar"]))
		for key, value in catalogs["en"].items():
			self.assertEqual(value, key)
		self.assertEqual(catalogs["ar"]["Active"], "نشطة")
		self.assertEqual(catalogs["ar"]["Inactive"], "غير نشطة")
		self.assertEqual(catalogs["ar"]["Maintenance"], "صيانة")

	def test_static_interface_strings_and_metadata_have_bilingual_catalog_entries(self):
		catalogs = {language: dict(catalog(language)) for language in ("en", "ar")}
		js_call = re.compile(
			r"\b(?:__|cam_(?:(?:archive|timeline)_translate|translate))\(\s*(?P<q>[\"'])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)",
			re.S,
		)
		strings = {}

		def add(value, path):
			if value and value.strip():
				strings.setdefault(value, set()).add(str(path.relative_to(APP)))

		for path in APP.rglob("*.js"):
			if {"vendor", "dist"}.intersection(path.parts):
				continue
			for match in js_call.finditer(path.read_text(encoding="utf-8")):
				value = re.sub(r"\\([\"'\\])", r"\1", match["text"])
				add(value.replace(r"\n", "\n").replace(r"\t", "\t"), path)
		for path in APP.rglob("*.py"):
			if path.name == "__init__.py" or "test" in path.name:
				continue
			tree = ast.parse(path.read_text(encoding="utf-8"))
			for node in ast.walk(tree):
				if not isinstance(node, ast.Call) or not node.args:
					continue
				if not (
					(isinstance(node.func, ast.Name) and node.func.id == "_")
					or (isinstance(node.func, ast.Attribute) and node.func.attr == "_")
				):
					continue
				if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
					add(node.args[0].value, path)

		def metadata(value, path):
			if isinstance(value, list):
				for item in value:
					metadata(item, path)
			elif isinstance(value, dict):
				for key, item in value.items():
					if key in {
						"label",
						"description",
						"title",
						"action_label",
						"subtitle",
						"success_message",
						"text",
						"tooltip",
					} and isinstance(item, str):
						if not item.startswith(("eval:", "http")):
							if item.startswith("<"):
								add(re.sub(r"<[^>]+>", "", item), path)
							else:
								add(item, path)
					if (
						key == "name"
						and value.get("doctype")
						in {
							"DocType",
							"Report",
							"Workspace",
							"Dashboard Chart",
							"Number Card",
							"Module Onboarding",
							"Onboarding Step",
							"Form Tour",
						}
						and isinstance(item, str)
					):
						add(item, path)
					if (
						key == "chart_name"
						and value.get("doctype") == "Dashboard Chart"
						and isinstance(item, str)
					):
						add(item, path)
					if key == "options" and value.get("fieldtype") == "Select" and isinstance(item, str):
						for option in item.split("\n"):
							add(option, path)
					if key == "content" and isinstance(item, str):
						try:
							item = json.loads(item)
						except (TypeError, ValueError):
							pass
					if isinstance(item, (dict, list)):
						metadata(item, path)

		for path in APP.rglob("*.json"):
			if {"vendor", "dist"}.intersection(path.parts):
				continue
			metadata(json.loads(path.read_text(encoding="utf-8")), path)
		for value, paths in strings.items():
			for language, entries in catalogs.items():
				with self.subTest(value=value, language=language, paths=sorted(paths)):
					self.assertIn(value, entries)

	def test_rtl_layout_uses_logical_alignment_and_keeps_arabic_text_connected(self):
		archive = (APP / "public" / "css" / "camera_archive.css").read_text(encoding="utf-8")
		natural = (APP / "public" / "css" / "camera_natural_earth.css").read_text(encoding="utf-8")
		for css, selector, alignment in (
			(archive, ".cam-movement-card", "start"),
			(archive, ".cam-map-time-label", "end"),
			(archive, ".cam-overview-link", "start"),
			(archive, ".cam-location-search-results .btn", "start"),
			(natural, ".cam-ne-count", "end"),
			(natural, ".cam-ne-props th", "start"),
		):
			with self.subTest(selector=selector):
				self.assertRegex(css, re.escape(selector) + r" \{[^}]*text-align: " + alignment + r";")
		self.assertIn('html[lang^="ar"] .cam-overview-link::after { content: "\u2039"; }', archive)
		self.assertIn('html[lang^="ar"] .cam-camera-card-label', archive)
		self.assertIn('html[lang^="ar"] .cam-ne-section h4', natural)
		self.assertIn("padding-inline: 0 6px;", natural)
		shared = (PUBLIC / "camera_geo_tools.js").read_text(encoding="utf-8")
		self.assertIn('display_value("compass", fov().compass(bearing))', shared)

	def test_all_seeded_references_and_current_onboarding_are_translated(self):
		ar = dict(catalog("ar"))
		core = json.loads((APP / "data" / "core_reference_data.json").read_text(encoding="utf-8"))
		for group, known in (
			("camera_types", localization.CAMERA_TYPES),
			("vehicle_types", localization.VEHICLE_TYPES),
		):
			self.assertEqual({row["type_name"] for row in core[group]}, known)
			for row in core[group]:
				for value in (row["type_name"], row["description"]):
					with self.subTest(value=value):
						self.assertIn(value, ar)
						self.assertNotEqual(ar[value], value)
		for step in (DESK / "onboarding_step").glob("*/*.json"):
			data = json.loads(step.read_text(encoding="utf-8"))
			for field in ("title", "action_label", "description"):
				if value := data.get(field):
					with self.subTest(step=step, field=field):
						self.assertIn(value, ar)
						self.assertNotEqual(ar[value], value)

	def test_fixed_python_values_only_translate_known_display_data(self):
		ar = dict(catalog("ar"))
		calls = []

		def translate(value):
			calls.append(value)
			return {"Active": "نشط", "Inactive": "غير نشط"}.get(value, ar[value])

		with patch.dict(
			sys.modules, {"frappe": SimpleNamespace(_=translate, local=SimpleNamespace(lang="ar"))}
		):
			for field, value in (
				("status", "Active"),
				("camera_type", "PTZ"),
				("vehicle_type", "Passenger car"),
				("importance", "High"),
				("priority", "Critical"),
				("severity", "Medium"),
				("case_status", "In Review"),
				("vehicle_status", "Inactive"),
				("account_status", "Active"),
				("fov_confidence", "High"),
				("target_type", "Gate"),
				("event_source", "Manual log"),
				("configuration_type", "Registration-based"),
				("motion_type", "Entry"),
				("fov_shape", "Wedge"),
				("mount_type", "Wall"),
				("location_source", "Manual map"),
				("lookup_source", "local_boundary"),
				("chart_name", "Camera Archive - Daily Movements"),
			):
				with self.subTest(field=field):
					self.assertEqual(localization.display_value(field, value), ar[value])
			for value in ("Camera", "Custom camera type", "<script>unsafe</script>"):
				self.assertEqual(localization.reference_type("Camera Type", value), value)
			self.assertEqual(localization.reference_type("Vehicle Type", "Custom vehicle"), "Custom vehicle")
			self.assertEqual(localization.reference_type("Unknown", "Fixed"), "Fixed")
			self.assertEqual(localization.reference_name("Camera Type", ar["Fixed"]), "Fixed")
			self.assertEqual(localization.reference_name("Vehicle Type", ar["Van"]), "Van")
			self.assertEqual(localization.reference_name("Camera Type", "Camera"), "Camera")
			self.assertEqual(localization.reference_name("Unknown", ar["Fixed"]), ar["Fixed"])
			for field in ("camera_name", "city", "camera_category", "description", "chart_name"):
				self.assertEqual(localization.display_value(field, "Camera"), "Camera")
			for field, value in (
				("vehicle_status", "Maintenance"),
				("account_status", "Maintenance"),
				("fov_confidence", "Certain"),
			):
				self.assertEqual(localization.display_value(field, value), value)
			for value in (None, 0, 0.75, {}, "Custom provenance"):
				self.assertIs(localization.provenance(value), value)
			self.assertEqual(localization.group_value("camera_type", "Fixed"), ar["Fixed"])
			self.assertEqual(localization.group_value("status", "Inactive"), ar["Inactive"])
			self.assertEqual(
				localization.group_value("lookup_source", "external_provider"), ar["external_provider"]
			)
			self.assertEqual(localization.group_value("city", "Camera"), "Camera")
		self.assertNotIn("Camera", calls)
		self.assertNotIn("Custom provenance", calls)

	def test_camera_boot_translations_override_app_order_but_honor_site_overrides(self):
		ar = dict(catalog("ar"))
		fake = types.ModuleType("frappe")
		fake.__path__ = []
		fake.local = SimpleNamespace(lang="ar")
		fake._ = lambda value, **kwargs: {"Active": "نشط", "Inactive": "غير نشط"}.get(value, value)
		translations = types.ModuleType("frappe.translate")
		apps = {
			"Active": "نشط",
			"Inactive": "غير نشط",
			"High": "مرتفع",
			"Verified By": "تم التحقق بواسطة",
			"Provenance": "المصدر / المنشأ",
			"Status": ar["Status"],
			"Camera": ar["Camera"],
		}
		user = {"Inactive": "site wording", "High:Camera": "site high"}
		translations.get_translations_from_apps = lambda lang: apps
		translations.get_user_translations = lambda lang: user
		with patch.dict(sys.modules, {"frappe": fake, "frappe.translate": translations}):
			boot = {"lang": "ar", "__messages": {**apps, **user}}
			localization.boot_translations(boot)
			self.assertEqual(boot["camera_archive_translations"]["Active"], ar["Active"])
			self.assertNotIn("Inactive", boot["camera_archive_translations"])
			self.assertEqual(boot["__messages"]["Active"], apps["Active"])
			self.assertEqual(boot["__messages"]["Active:Camera"], ar["Active"])
			self.assertEqual(boot["__messages"]["Active:CAM Vehicle"], ar["Active"])
			self.assertNotIn("Inactive:Camera", boot["__messages"])
			self.assertEqual(boot["__messages"]["High:Camera"], "site high")
			self.assertEqual(boot["__messages"]["High:Motion Event"], ar["High"])
			self.assertEqual(boot["__messages"]["Verified By:Camera"], ar["Verified By"])
			self.assertEqual(boot["__messages"]["Provenance:Geo Boundary"], ar["Provenance"])
			self.assertNotIn("Status:Camera", boot["__messages"])
			self.assertNotIn("Camera:Camera", boot["__messages"])
			self.assertNotIn("Active:Other", boot["__messages"])
			self.assertEqual(localization.camera_translation("Active"), ar["Active"])
			self.assertEqual(localization.camera_translation("Inactive"), "site wording")
			self.assertEqual(localization.camera_translation("Active", context="Camera"), ar["Active"])
			self.assertEqual(localization.camera_translation("High", context="Camera"), "site high")
			self.assertEqual(localization.camera_translation("High", context="Motion Event"), ar["High"])
			self.assertEqual(localization.camera_translation("High", context="Other"), "High")
			translations.get_translations_from_apps = Mock(side_effect=AssertionError("English is identity"))
			translations.get_user_translations = Mock(side_effect=AssertionError("English is identity"))
			english = {"lang": "en", "__messages": {"Active": "site English"}}
			localization.boot_translations(english)
			self.assertEqual(english["camera_archive_translations"], {})
			self.assertEqual(english["__messages"], {"Active": "site English"})
			translations.get_translations_from_apps.assert_not_called()
			translations.get_user_translations.assert_not_called()

	def test_stored_reference_name_prefers_an_arbitrary_exact_record(self):
		ar = dict(catalog("ar"))
		path = APP / "utils" / "database.py"
		tree = ast.parse(path.read_text(encoding="utf-8"))
		function = next(
			node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "stored_name"
		)
		fake = types.ModuleType("frappe")
		fake._ = lambda value: ar.get(value, value)
		fake.db = SimpleNamespace(exists=Mock(return_value=False))
		namespace = {"frappe": fake, "is_postgres": lambda: False, "find_same": Mock()}
		with patch.dict(sys.modules, {"frappe": fake}):
			exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
			stored = namespace["stored_name"]
			self.assertEqual(stored("Camera Type", ar["Fixed"]), "Fixed")
			fake.db.exists.return_value = True
			self.assertEqual(stored("Camera Type", ar["Fixed"]), ar["Fixed"])
			self.assertEqual(stored("Camera Type", "Camera"), "Camera")

	def test_csv_choices_preserve_arbitrary_raw_options(self):
		ar = dict(catalog("ar"))
		path = APP / "api" / "events.py"
		tree = ast.parse(path.read_text(encoding="utf-8"))
		function = next(
			node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "choice"
		)
		fake = types.ModuleType("frappe")
		fake._ = lambda value: ar.get(value, value)
		with patch.dict(sys.modules, {"frappe": fake}):
			namespace = {"display_value": localization.display_value}
			exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
			choice = namespace["choice"]
			self.assertEqual(choice(ar["Entry"], ("Entry", "Exit"), "motion_type"), "Entry")
			self.assertEqual(choice("Camera", ("Camera", "Exit"), "motion_type"), "Camera")
			self.assertIsNone(choice(ar["Camera"], ("Camera", "Exit"), "motion_type"))
			self.assertEqual(choice("Camera", ("Camera",), "status"), "Camera")
			self.assertEqual(choice(ar["Active"], ("Active", "Inactive"), "status"), "Active")
			self.assertEqual(choice(ar["Entry"], ("Entry", ar["Entry"]), "motion_type"), ar["Entry"])

	def test_reference_search_matches_translations_and_keeps_canonical_filters(self):
		ar = dict(catalog("ar"))
		fake = types.ModuleType("frappe")
		fake.__path__ = []
		fake._ = lambda value: ar.get(value, value)
		fake.whitelist = lambda **kwargs: (lambda function: function)
		fake.parse_json = json.loads
		query = Mock()
		query.orderby.return_value = query
		query.run.return_value = [("Fixed", "Fixed")]
		fake.get_list = Mock(
			side_effect=lambda *args, **kwargs: [("Fixed", "Fixed")] if kwargs["run"] else query
		)
		field = Mock()
		fake.qb = SimpleNamespace(DocType=Mock(return_value=SimpleNamespace(name=field)))
		utils = types.ModuleType("frappe.utils")
		utils.cint = lambda value: int(value or 0)
		fake.utils = utils
		builder = types.ModuleType("frappe.query_builder")
		builder.Case = Mock()
		builder.Case.return_value.when.return_value = builder.Case.return_value
		builder.Case.return_value.else_.return_value = "rank"
		fake.query_builder = builder
		database = types.ModuleType("camera_archive_management.utils.database")
		database.is_postgres = lambda: False
		database.same_text = Mock(return_value="exact")
		with patch.dict(
			sys.modules,
			{
				"frappe": fake,
				"frappe.utils": utils,
				"frappe.query_builder": builder,
				"camera_archive_management.utils.database": database,
			},
		):
			module = load_module(APP / "api" / "reference.py", "cam_reference_search_test")
			filters = {"is_active": 1}
			result = module.search_reference(
				"Camera Type", ar["Fixed"], filters=filters, start=2, page_length=5
			)
			self.assertEqual(result, [("Fixed", "Fixed")])
			kwargs = fake.get_list.call_args.kwargs
			self.assertEqual(kwargs["filters"], filters)
			self.assertIn(["Camera Type", "name", "in", ["Fixed"]], kwargs["or_filters"])
			self.assertIn(["Camera Type", "name", "like", f"%{ar['Fixed']}%"], kwargs["or_filters"])
			self.assertEqual(kwargs["offset"], 2)
			self.assertEqual(kwargs["limit"], 5)
			self.assertTrue(kwargs["as_list"])
			self.assertFalse(kwargs["run"])
			self.assertEqual(query.orderby.call_args_list[0].args, ("rank",))
			query.run.assert_called_with(as_dict=False)
			fake.get_list.reset_mock()
			module.search_reference("Vehicle Type", "Custom", as_dict=True)
			kwargs = fake.get_list.call_args.kwargs
			self.assertEqual(
				kwargs["or_filters"],
				[
					["Vehicle Type", "name", "like", "%Custom%"],
					["Vehicle Type", "type_name", "like", "%Custom%"],
				],
			)
			self.assertFalse(kwargs["as_list"])
			self.assertFalse(kwargs["ignore_user_permissions"])
			query.run.assert_called_with(as_dict=True)
			module.search_reference("Camera Type", "Fixed", ignore_user_permissions=True)
			self.assertFalse(fake.get_list.call_args.kwargs["ignore_user_permissions"])
			module.search_reference("Camera Type", "")
			self.assertTrue(fake.get_list.call_args.kwargs["run"])
			self.assertEqual(fake.get_list.call_args.kwargs["order_by"], "idx desc, creation desc, name asc")
			self.assertEqual(module.search_reference("Camera", ar["Fixed"]), [])

	def test_dashboard_fixed_groups_translate_but_arbitrary_labels_do_not(self):
		ar = dict(catalog("ar"))
		fake = types.ModuleType("frappe")
		fake.__path__ = []
		fake._ = lambda value: ar.get(value, value)
		fake._dict = Row
		fake.whitelist = lambda **kwargs: (lambda function: function)
		fake.parse_json = lambda value: value
		fake.get_meta = lambda doctype: SimpleNamespace(
			module="Camera Archive Management",
			get_field=lambda field: SimpleNamespace(
				fieldtype="Select" if field in ("motion_type", "status") else "Link"
			),
		)
		utils = types.ModuleType("frappe.utils")
		utils.__path__ = []
		utils.get_datetime = lambda value: value
		utils.now_datetime = lambda: None
		fake.utils = utils
		data = types.ModuleType("frappe.utils.data")
		data.format_date = lambda value, **kwargs: value
		dates = types.ModuleType("frappe.utils.dateutils")
		for name in ("get_from_date_from_timespan", "get_period", "get_period_beginning"):
			setattr(dates, name, lambda value, *args: value)
		dashboard_utils = types.ModuleType("frappe.utils.dashboard")
		dashboard_utils.cache_source = lambda function: function
		query = types.ModuleType("frappe.query_builder")
		query.__path__ = []
		functions = types.ModuleType("frappe.query_builder.functions")
		functions.Date = lambda value: value
		desk = types.ModuleType("frappe.desk")
		desk.__path__ = []
		doctype = types.ModuleType("frappe.desk.doctype")
		doctype.__path__ = []
		chart_package = types.ModuleType("frappe.desk.doctype.dashboard_chart")
		chart_package.__path__ = []
		dashboard = types.ModuleType("frappe.desk.doctype.dashboard_chart.dashboard_chart")
		dashboard.get_chart_config = Mock(return_value="native")
		raw = {"labels": ["Entry", "Exit", "Camera"], "datasets": [{"values": [2, 1, 1]}]}
		dashboard.get_group_by_chart_config = Mock(return_value=raw)
		dashboard.get = Mock(return_value=raw)
		chart_package.dashboard_chart = dashboard
		database = types.ModuleType("camera_archive_management.utils.database")
		database.is_postgres = lambda: False
		modules = {
			"frappe": fake,
			"frappe.utils": utils,
			"frappe.utils.data": data,
			"frappe.utils.dateutils": dates,
			"frappe.utils.dashboard": dashboard_utils,
			"frappe.query_builder": query,
			"frappe.query_builder.functions": functions,
			"frappe.desk": desk,
			"frappe.desk.doctype": doctype,
			"frappe.desk.doctype.dashboard_chart": chart_package,
			"frappe.desk.doctype.dashboard_chart.dashboard_chart": dashboard,
			"camera_archive_management.utils.database": database,
		}
		with patch.dict(sys.modules, modules):
			module = load_module(APP / "api" / "charts.py", "cam_localized_charts")
			module.install()
			wrapped = dashboard.get
			module.install()
			self.assertIs(dashboard.get, wrapped)
			chart = Row(
				document_type="Motion Event",
				chart_type="Group By",
				type="Donut",
				group_by_based_on="motion_type",
			)
			result = wrapped(chart=chart)
			self.assertEqual(result["labels"], [ar["Entry"], ar["Exit"], "Camera"])
			self.assertEqual(result["datasets"][0]["values"], [2, 1, 1])
			self.assertEqual(raw["labels"], ["Entry", "Exit", "Camera"])
			self.assertIs(dashboard.get_group_by_chart_config.__wrapped__.return_value, raw)
			self.assertTrue(module._camera_select_group(chart))
			fake.get_list = Mock(return_value=[Row(name="Entry", count=2), Row(name="Exit", count=1)])
			dashboard.get_aggregate_function = Mock(return_value="COUNT")
			chart.name = "Motion chart"
			chart.group_by_type = "Count"
			chart.aggregate_function_based_on = None
			chart.parent_document_type = None
			group_data = dashboard.get_group_by_chart_config(chart, [])
			self.assertEqual(group_data["labels"], ["Entry", "Exit"])
			self.assertEqual(group_data["datasets"], [{"name": "Motion chart", "values": [2, 1]}])
			self.assertEqual(module._localized_groups(chart, group_data)["labels"], [ar["Entry"], ar["Exit"]])
			self.assertEqual(group_data["labels"], ["Entry", "Exit"])
			status = Row(
				document_type="Camera",
				chart_type="Group By",
				type="Donut",
				group_by_based_on="status",
				group_by_type="Count",
				name="Status chart",
			)
			fake.get_list.return_value = [
				Row(name="Active", count=3),
				Row(name="Inactive", count=2),
				Row(name="Maintenance", count=1),
			]
			status_data = dashboard.get_group_by_chart_config(status, [])
			self.assertEqual(status_data["labels"], ["Active", "Inactive", "Maintenance"])
			self.assertEqual(
				module._localized_groups(status, status_data)["labels"],
				[ar["Active"], ar["Inactive"], ar["Maintenance"]],
			)
			self.assertEqual(status_data["labels"], ["Active", "Inactive", "Maintenance"])
			vehicle = Row(
				document_type="CAM Vehicle",
				chart_type="Group By",
				type="Bar",
				group_by_based_on="vehicle_type",
			)
			self.assertEqual(
				module._localized_groups(vehicle, {"labels": ["Van", "Camera"]})["labels"],
				[ar["Van"], "Camera"],
			)
			city = Row(document_type="Camera", chart_type="Group By", type="Bar", group_by_based_on="city")
			self.assertEqual(module._localized_groups(city, {"labels": ["Camera"]})["labels"], ["Camera"])
			self.assertFalse(module._camera_select_group(city))
			for name, expected in (
				("Camera", "Camera"),
				("Camera Archive - Daily Movements", ar["Camera Archive - Daily Movements"]),
			):
				with self.subTest(chart=name):
					series = Row(name=name, document_type="Motion Event", chart_type="Count", type="Bar")
					data = {"labels": ["today"], "datasets": [{"name": ar["Camera"], "values": [3]}]}
					localized = module._localized_groups(series, data)
					self.assertEqual(localized["datasets"][0]["name"], expected)
					self.assertEqual(data["datasets"][0]["name"], ar["Camera"])

	def test_script_report_values_translate_without_changing_counts_or_user_data(self):
		ar = dict(catalog("ar"))
		fake = types.ModuleType("frappe")
		fake.__path__ = []
		fake._ = lambda value: ar.get(value, value)
		fake._dict = Row
		fake.ValidationError = ValueError
		fake.throw = lambda message, *args: (_ for _ in ()).throw(ValueError(message))
		fake.has_permission = lambda *args, **kwargs: True
		utils = types.ModuleType("frappe.utils")
		utils.getdate = lambda value: value
		utils.cint = lambda value: int(value or 0)
		fake.utils = utils
		events = [
			Row(
				name="M1",
				detected_at="2026-01-02 10:00:00",
				motion_type="Entry",
				importance="High",
				camera="C1",
				camera_name_snapshot="Camera",
				vehicle="",
				address_snapshot="Camera",
				administrative_area_snapshot="Camera",
				latitude_snapshot="0",
				longitude_snapshot="0",
				location_ambiguous_snapshot=0,
			),
			Row(
				name="M2",
				detected_at="2026-01-02 11:00:00",
				motion_type="Exit",
				importance="Critical",
				camera="C2",
				camera_name_snapshot="Camera",
				vehicle="",
				address_snapshot="Camera",
				administrative_area_snapshot="Camera",
				latitude_snapshot="0",
				longitude_snapshot="0",
				location_ambiguous_snapshot=0,
			),
		]
		cameras = [
			Row(
				name="C1",
				camera_name="Camera",
				status="Active",
				city="Camera",
				camera_type="Fixed",
				latitude="0",
				longitude="0",
				is_demo_record=0,
				data_completeness_pct=100,
			),
			Row(
				name="C2",
				camera_name="Camera",
				status="Inactive",
				city="Camera",
				camera_type="PTZ",
				latitude="0",
				longitude="0",
				is_demo_record=0,
				data_completeness_pct=50,
			),
		]
		vehicles = [
			Row(
				name="V1",
				vehicle_name="Camera",
				vehicle_number="Camera",
				vehicle_type="Van",
				status="Active",
				is_demo_record=0,
			)
		]
		fake.get_list = lambda doctype, **kwargs: {
			"Motion Event": events,
			"Camera": cameras,
			"CAM Vehicle": vehicles,
			"Vehicle Type": [],
		}.get(doctype, [])
		reporting = types.ModuleType("camera_archive_management.utils.reporting")
		reporting.report_filters = lambda filters: Row(filters or {})
		reporting.movement_filters = lambda *args: {}
		reporting.take_limited_rows = lambda rows, limit: (rows[:limit], len(rows) > limit)
		reporting.add_limit_warning = lambda *args: None
		database = types.ModuleType("camera_archive_management.utils.database")
		database.same_text = lambda *args: {}
		files = types.ModuleType("camera_archive_management.utils.files")
		files.is_safe_frappe_file_url = lambda value: False
		files.known_readable = lambda *args: False
		movement = types.ModuleType("camera_archive_management.utils.movement_statistics")
		movement.movement_statistics = lambda *args: {}
		fov = types.ModuleType("camera_archive_management.utils.camera_fov")
		fov.camera_point = lambda camera: bool(camera.get("latitude") and camera.get("longitude"))
		fov.is_verified = lambda *args: True
		fov.verification_cutoff = lambda: None
		modules = {
			"frappe": fake,
			"frappe.utils": utils,
			"camera_archive_management.utils.reporting": reporting,
			"camera_archive_management.utils.database": database,
			"camera_archive_management.utils.files": files,
			"camera_archive_management.utils.movement_statistics": movement,
			"camera_archive_management.utils.camera_fov": fov,
		}
		with patch.dict(sys.modules, modules):

			def report(name):
				return load_module(DESK / "report" / name / f"{name}.py", f"cam_localized_{name}")

			_, rows, _, chart, summary = report("vehicle_movement_timeline").execute()
			self.assertEqual([row["motion_type"] for row in rows], [ar["Entry"], ar["Exit"]])
			self.assertEqual([row["importance"] for row in rows], [ar["High"], ar["Critical"]])
			self.assertEqual([row["camera_name_snapshot"] for row in rows], ["Camera", "Camera"])
			self.assertEqual([item["value"] for item in summary[1:3]], [1, 1])
			self.assertEqual([dataset["values"] for dataset in chart["data"]["datasets"]], [[1], [1]])
			_, rows, _, _, summary = report("unidentified_movement_report").execute()
			self.assertEqual([row["motion_type"] for row in rows], [ar["Entry"], ar["Exit"]])
			self.assertEqual([item["value"] for item in summary[1:3]], [1, 1])
			_, rows, _, _, _ = report("motion_event_log").execute()
			self.assertEqual([row["importance"] for row in rows], [ar["High"], ar["Critical"]])
			self.assertEqual(rows[0]["address_snapshot"], "Camera")
			_, rows, _, _, summary = report("camera_activity_report").execute()
			self.assertEqual([row["status"] for row in rows], [ar["Active"], ar["Inactive"]])
			self.assertEqual(rows[0]["camera_name"], "Camera")
			self.assertEqual(summary[1]["value"], 1)
			_, rows, _, _, _ = report("camera_data_quality").execute()
			self.assertEqual([row["status"] for row in rows], [ar["Active"], ar["Inactive"]])
			_, rows, _, _, _ = report("vehicle_activity_report").execute()
			self.assertEqual(rows[0]["status"], ar["Active"])
			self.assertEqual(rows[0]["vehicle_type"], "Van")
			self.assertEqual(rows[0]["vehicle_name"], "Camera")
			vehicles[0]["status"] = "Maintenance"
			_, rows, _, _, _ = report("vehicle_activity_report").execute()
			self.assertEqual(rows[0]["status"], "Maintenance")
			cameras.extend(
				Row(
					name=name,
					camera_name=name,
					camera_type=value,
					status="Active",
					latitude="0",
					longitude="0",
				)
				for name, value in (("C3", None), ("C4", ""), ("C5", "Camera"))
			)
			for name, key in (("camera_coverage", "group_value"), ("camera_fleet_summary", "group")):
				_, rows, _, chart, _ = report(name).execute({"group_by": "Camera Type"})
				groups = {row[key]: row["total_cameras"] for row in rows}
				self.assertEqual(groups, {ar["Fixed"]: 1, ar["PTZ"]: 1, ar["Unspecified"]: 2, "Camera": 1})
				self.assertEqual(chart["data"]["labels"], [row[key] for row in rows])
			for camera, source in zip(cameras, ("Manual", "manual", "", None, "Camera"), strict=True):
				camera["lookup_source"] = source
			query = Mock()
			query.orderby.return_value = query
			query.run.return_value = cameras
			fake.qb = SimpleNamespace(get_query=Mock(return_value=query), DocType=Mock(), desc="desc")
			_, rows, _, chart, _ = report("geo_location_quality").execute()
			self.assertEqual(
				[row["lookup_source"] for row in rows], [ar["Manual"], ar["manual"], "", None, "Camera"]
			)
			self.assertEqual(
				chart["data"]["labels"], [ar["Unspecified"], "Camera", ar["Manual"], ar["manual"]]
			)
			self.assertEqual(chart["data"]["datasets"][0]["values"], [2, 1, 1, 1])
		self.assertEqual(events[0]["motion_type"], "Entry")
		self.assertEqual(cameras[0]["status"], "Active")

	def test_natural_earth_presentation_and_metric_values_are_translated(self):
		ar = dict(catalog("ar"))
		values = [row[1] for row in natural_earth._PRESENTATION.values()]
		values.extend(
			(
				natural_earth.ATTRIBUTION,
				"point",
				"line",
				"polygon",
				"Public Domain",
				"Cultural",
				"Physical",
				"Cameras per country",
				"Movements per country",
				"Population (NE estimate)",
				"GDP (NE estimate)",
				"Custom data (ISO → number)",
				"Quantile",
				"Equal interval",
				"Administrative {0} boundaries ({1} features)",
				"Graticule (reference grid) lines at {0}° intervals",
				"bathymetry {0} {1}",
				"countries",
				"states_provinces",
				"boundary_lines_land",
				"boundary_lines_disputed_areas",
				"breakaway_disputed_areas",
			)
		)
		for value in values:
			with self.subTest(value=value):
				self.assertIn(value, ar)
				self.assertNotEqual(ar[value], value)

	@unittest.skipUnless(shutil.which("node"), "Node.js is needed to run report filter localization checks")
	def test_native_report_filters_and_onboarding_keep_camera_wording(self):
		ar = dict(catalog("ar"))
		keys = (
			"Active",
			"Inactive",
			"Maintenance",
			"Entry",
			"Exit",
			"Start Date",
			"End Date",
			"Open Geo Settings",
			"Camera Archive Management Setup",
			"From reference data and camera registration to verified movements and coverage review",
			"Your Camera Archive workspace is ready. Keep the location, movement, and coverage checks in your operating routine.",
		)
		values = {key: ar[key] for key in keys}
		script = r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const [i18n, reports, onboarding, translations] = process.argv.slice(1);
const dictionary = JSON.parse(translations);
const conflicts = {Active: 'نشط', Inactive: 'غير نشط', 'Open Geo Settings': 'افتح إعدادات الجغرافيا'};
const translate = value => conflicts[value] || dictionary[value] || value;
const frappe = {boot: {camera_archive_translations: dictionary}, datetime: {get_today: () => '2026-01-01', add_days: () => '2026-01-01'}, query_reports: {}, session: {user: 'test'}, utils: {icon: () => ''}};
const window = {};
const context = vm.createContext({window, frappe, __: translate, $: () => ({on() {}}), document: {}});
vm.runInContext(fs.readFileSync(i18n, 'utf8'), context);
const camera = ['camera_activity_report', 'camera_coverage', 'camera_data_quality', 'camera_fleet_summary', 'geo_location_quality'];
const motion = ['motion_event_log', 'unidentified_movement_report', 'vehicle_movement_timeline'];
for (const name of [...camera, 'vehicle_activity_report', ...motion]) {
  vm.runInContext(fs.readFileSync(`${reports}/${name}/${name}.js`, 'utf8'), context);
  const report = Object.values(frappe.query_reports).at(-1);
  const field = report.filters.find(f => f.fieldname === (motion.includes(name) ? 'motion_type' : 'status'));
  const expected = motion.includes(name) ? ['Entry', 'Exit'] : name === 'vehicle_activity_report' ? ['Active', 'Inactive'] : ['Active', 'Inactive', 'Maintenance'];
  assert.deepEqual(Array.from(field.options, item => item.value), ['', ...expected]);
  assert.deepEqual(Array.from(field.options.slice(1), item => item.label), expected.map(value => dictionary[value]));
  assert.equal(field.context, motion.includes(name) ? 'Motion Event' : name === 'vehicle_activity_report' ? 'CAM Vehicle' : 'Camera');
}
const timeline = frappe.query_reports['Vehicle Movement Timeline'];
assert.equal(timeline.filters.find(f => f.fieldname === 'start_date').label, dictionary['Start Date']);
assert.equal(timeline.filters.find(f => f.fieldname === 'end_date').label, dictionary['End Date']);
const source = fs.readFileSync(onboarding, 'utf8');
vm.runInContext(source.replace('window.cam_onboarding = {', 'window.cam_onboarding = { onboarding_text,'), context);
const panel = new window.cam_onboarding.OnboardingPanel({onboarding: 'Camera Archive Management Setup'});
const step = {name: 'Review geographic settings', title: 'Review geographic settings', action_label: conflicts['Open Geo Settings']};
assert.ok(panel.step_html(step, false, true).includes(dictionary['Open Geo Settings']));
assert.ok(panel.step_html({...step, action_label: 'Custom action'}, false, true).includes('Custom action'));
assert.ok(panel.step_html({...step, name: 'Custom step'}, false, true).includes(conflicts['Open Geo Settings']));
const other = new window.cam_onboarding.OnboardingPanel({onboarding: 'Another app'});
assert.ok(other.step_html(step, false, true).includes(conflicts['Open Geo Settings']));
const fixedText = window.cam_onboarding.onboarding_text;
assert.equal(fixedText(panel.settings, 'title', 'Camera Archive Management Setup'), dictionary['Camera Archive Management Setup']);
for (const [field, key] of [['subtitle', 'From reference data and camera registration to verified movements and coverage review'], ['success_message', 'Your Camera Archive workspace is ready. Keep the location, movement, and coverage checks in your operating routine.']]) {
  assert.equal(fixedText(panel.settings, field, key), dictionary[key]);
}
assert.equal(fixedText(panel.settings, 'subtitle', 'Custom subtitle'), 'Custom subtitle');
assert.equal(fixedText(other.settings, 'title', 'Camera Archive Management Setup'), 'Camera Archive Management Setup');
"""
		result = subprocess.run(
			[
				"node",
				"-e",
				script,
				str(PUBLIC / "camera_i18n.js"),
				str(DESK / "report"),
				str(PUBLIC / "camera_onboarding_panel.js"),
				json.dumps(values, ensure_ascii=False),
			],
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

	@unittest.skipUnless(shutil.which("node"), "Node.js is needed to run the localization DOM checks")
	def test_browser_reference_forms_lists_and_natural_earth_values(self):
		ar = dict(catalog("ar"))
		keys = [
			"Active",
			"Inactive",
			"Maintenance",
			"High",
			"Entry",
			"Registration-based",
			"N",
			"bearing {0}",
			"Standard (OpenStreetMap)",
			"With field of view",
			"Without field of view",
			"Not verified",
			"Certain",
			"Manual map",
			"GPS entry",
			"Address lookup",
			"local_boundary",
			"external_provider",
			"Camera",
			"Event",
			"Type",
			"Vehicle Type",
			"Cameras per country",
			"Movements per country",
			"Population (NE estimate)",
			"GDP (NE estimate)",
			"Custom data (ISO → number)",
			"Quantile",
			"Equal interval",
			"Metric: {0}",
			"method: {0}",
			"No values are available for this metric.",
			"Computing thematic classes…",
			"Administrative {0} boundaries ({1} features)",
			"Graticule (reference grid) lines at {0}° intervals",
			"bathymetry {0} {1}",
			"states_provinces",
			"Countries (1:110m)",
		]
		core = json.loads((APP / "data" / "core_reference_data.json").read_text(encoding="utf-8"))
		for group in core.values():
			for row in group:
				keys.extend((row["type_name"], row["description"]))
		values = {key: ar[key] for key in keys}
		script = r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const [i18n, shared, natural, cameraList, vehicleList, cameraForm, vehicleForm, cameraRecords, vehicleRecords, referenceFile, archiveMap, translations] = process.argv.slice(1);
const dictionary = JSON.parse(translations), core = JSON.parse(fs.readFileSync(referenceFile, 'utf8'));
const globalConflicts = {Active: 'نشط', Inactive: 'غير نشط', High: 'مرتفع', Event: 'حدث تقويمي'};
const translate = (value, args = []) => args.reduce((text, arg, index) => text.replace(`{${index}}`, arg), globalConflicts[value] || dictionary[value] || value);
const escape = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
const calls = [], handlers = {};
class ControlLink { get_options() { return this.df.options; } get_translated(value) { return `native:${value}`; } }
class ControlSelect { set_options() { if (Array.isArray(this.df?.options)) this.$input?.find?.('option')?.each?.((_index, option) => { const explicit = this.df.options.find(item => item?.value === option.value); if (explicit?.label && explicit.label !== option.value) option.textContent = explicit.label; }); return 'native'; } }
const frappe = { boot: {camera_archive_translations: {Active: dictionary.Active, Inactive: dictionary.Inactive, High: dictionary.High, Event: dictionary.Event}}, utils: { escape_html: escape, get_link_title: (_doctype, value) => value }, model: { can_read: () => true }, router: { slug: value => value.toLowerCase().replaceAll(' ', '-') }, form: { formatters: { Data: value => value, Select: value => translate(value), Link: value => `native:${value}` }, link_formatters: {} }, listview_settings: {}, ui: { form: { ControlLink, ControlSelect, on(name, value) { handlers[name] = value; } } }, call({args}) { calls.push(args); return Promise.resolve({message: {classification: {breaks: []}, meta: {}, values: {}}}); } };
const window = {};
const context = vm.createContext({window, frappe, __: translate});
vm.runInContext(fs.readFileSync(i18n, 'utf8'), context);
vm.runInContext(fs.readFileSync(shared, 'utf8'), context);
const geo = window.cam_geo;
for (const [field, value] of [['status', 'Active'], ['importance', 'High'], ['motion_type', 'Entry'], ['location_source', 'Manual map'], ['location_source', 'GPS entry'], ['location_source', 'Address lookup'], ['lookup_source', 'local_boundary'], ['lookup_source', 'external_provider']]) {
  assert.equal(geo.display_value(field, value), dictionary[value]);
}
for (const value of [null, undefined, 0, 0.75, {}, 'Camera', 'Custom <private>']) assert.equal(geo.display_value('camera_type', value), value);
for (const value of [null, 0, 0.75, {}, 'Custom provenance']) assert.equal(geo.display_value('lookup_source', value), value);
for (const [field, value] of [['compass', 'N'], ['tile_label', 'Standard (OpenStreetMap)'], ['configuration_type', 'Registration-based']]) assert.equal(geo.display_value(field, value), dictionary[value]);
for (const [field, value] of [['compass', 'Camera'], ['tile_label', 'Camera'], ['account', 'Camera'], ['configuration_type', 'Camera']]) assert.equal(geo.display_value(field, value), value);
assert.equal(geo.display_value('camera_type', 'Camera'), 'Camera');
assert.equal(window.cam_translate('Event'), dictionary.Event);
assert.equal(window.cam_translate('Camera'), dictionary.Camera);
const select = new ControlSelect();
select.df = {parent: 'Camera', fieldname: 'status', options: 'Active\nInactive\nCamera'};
const options = ['Active', 'Inactive', 'Camera'].map(value => ({value, textContent: translate(value)}));
select.$input = {find: () => ({each(callback) { options.forEach((option, index) => callback(index, option)); }})};
assert.equal(select.set_options(), 'native');
assert.deepEqual(options.map(option => option.textContent), [dictionary.Active, dictionary.Inactive, 'Camera']);
select.df = {context: 'CAM Vehicle', fieldname: 'status', options: [{value: 'Active', label: dictionary.Active}, {value: 'Inactive', label: dictionary.Inactive}, {value: 'Maintenance', label: 'Maintenance'}]};
const contextual = ['Active', 'Inactive', 'Maintenance'].map(value => ({value, textContent: translate(value)}));
select.$input = {find: () => ({each(callback) { contextual.forEach((option, index) => callback(index, option)); }})};
select.set_options();
assert.deepEqual(contextual.map(option => option.textContent), [dictionary.Active, dictionary.Inactive, 'Maintenance']);
select.df = {context: 'CAM Vehicle', fieldname: 'status', options: 'Active\nInactive\nMaintenance'};
const rawContextual = ['Active', 'Inactive', 'Maintenance'].map(value => ({value, textContent: translate(value)}));
select.$input = {find: () => ({each(callback) { rawContextual.forEach((option, index) => callback(index, option)); }})};
select.set_options();
assert.deepEqual(rawContextual.map(option => option.textContent), [dictionary.Active, dictionary.Inactive, 'Maintenance']);
assert.equal(frappe.form.formatters.Select('Maintenance', {fieldtype: 'Select', context: 'CAM Vehicle', fieldname: 'status'}), 'Maintenance');
const archiveSource = fs.readFileSync(archiveMap, 'utf8');
window.SirajMapKit = {Geodesic: {bearing: () => 0, compass: () => 'N'}};
for (const name of ['siraj_geodesic', 'last_leg_bearing']) {
  vm.runInContext(archiveSource.match(new RegExp('function ' + name + '\\([^)]*\\) \\{[\\s\\S]*?\\n\\}'))[0], context);
}
assert.ok(vm.runInContext('last_leg_bearing([[0, 0], [1, 1]])', context).includes(dictionary.N));
const mapSource = fs.readFileSync(shared.replace('camera_geo_tools.js', 'camera_map_tools.js'), 'utf8');
const picture = mapSource.match(/\tfunction picture_lines\(page\) \{[\s\S]*?\n\t\}/)[0];
const legend = vm.runInContext(`(() => { const geo = () => window.cam_geo; const filters = () => ({camera_type: 'Camera', account: 'Camera', importance: 'High', fov_state: 'missing'}); const OVERLAP_COLORS = []; ${picture}; return picture_lines; })()`, context);
const legendPage = {cam_tools: {settings: {}, views: []}, main: {get() { return {querySelector() { return {textContent: 'Active filters'}; }}; }}, cam_map: {}};
frappe.datetime = {now_datetime: () => '2026-01-01'}; frappe.session = {user_fullname: ''};
const legendLines = legend(legendPage);
assert.ok(legendLines[1][0][1].includes(dictionary.High));
assert.ok(legendLines[1][0][1].includes(dictionary['Without field of view']));
assert.ok(!legendLines[1][0][1].includes(dictionary.Camera));
assert.equal(legendLines[1][0][1].split('Camera').length - 1, 2);
const cameraLink = {fieldtype: 'Link', options: 'Camera Type', parent: 'Camera', fieldname: 'camera_type'};
const vehicleLink = {fieldtype: 'Link', options: 'Vehicle Type', parent: 'CAM Vehicle', fieldname: 'vehicle_type'};
assert.ok(frappe.form.formatters.Link('Fixed', cameraLink).includes(`>${dictionary.Fixed}</a>`));
assert.ok(frappe.form.formatters.Link('Fixed', cameraLink).includes('data-name="Fixed"'));
assert.ok(frappe.form.formatters.Link('Van', vehicleLink).includes(`>${dictionary.Van}</a>`));
assert.ok(frappe.form.formatters.Link('Camera', cameraLink).includes('>Camera</a>'));
assert.ok(frappe.form.formatters.Link('<private>', cameraLink).includes('&lt;private&gt;'));
for (const doctype of ['CAM City', 'Camera Account', 'Camera Category', 'CAM Governorate', 'CAM Street', 'Geo Admin Area']) {
  const html = frappe.form.formatters.Link('Camera', {fieldtype: 'Link', options: doctype});
  assert.ok(html.includes('>Camera</a>'));
  assert.ok(html.includes('data-name="Camera"'));
}
assert.equal(frappe.form.formatters.Link('Camera', {fieldtype: 'Link', options: 'Country'}), 'native:Camera');
assert.equal(frappe.form.formatters.Data('local_boundary', {fieldtype: 'Data', parent: 'Camera', fieldname: 'lookup_source'}), dictionary.local_boundary);
assert.equal(frappe.form.formatters.Data('Camera', {fieldtype: 'Data', parent: 'Camera', fieldname: 'lookup_source'}), 'Camera');
assert.equal(frappe.form.formatters.Data('Fixed', {fieldtype: 'Data', parent: 'Motion Event', fieldname: 'camera_type_snapshot'}), dictionary.Fixed);
assert.equal(frappe.form.formatters.Select('Entry', {fieldtype: 'Select', parent: 'Motion Event', fieldname: 'motion_type'}), dictionary.Entry);
assert.equal(frappe.form.formatters.Select('Camera', {fieldtype: 'Select', parent: 'Motion Event', fieldname: 'motion_type'}), 'Camera');
assert.equal(frappe.form.formatters.Select('Maintenance', {fieldtype: 'Select', parent: 'CAM Vehicle', fieldname: 'status'}), 'Maintenance');
assert.equal(frappe.form.formatters.Select('Maintenance', {fieldtype: 'Select', parent: 'Camera Account', fieldname: 'status'}), 'Maintenance');
assert.equal(frappe.form.formatters.Select('Maintenance', {fieldtype: 'Select', parent: 'Camera', fieldname: 'status'}), dictionary.Maintenance);
assert.equal(frappe.form.formatters.Select('Certain', {fieldtype: 'Select', parent: 'Camera', fieldname: 'fov_confidence'}), 'Certain');
assert.equal(frappe.form.formatters.Select('Camera', {fieldtype: 'Select', parent: 'Camera', fieldname: 'naming_series'}), 'Camera');
assert.equal(frappe.form.formatters.Select('Camera', {fieldtype: 'Select', parent: 'Camera', fieldname: 'custom_status'}), 'Camera');
const control = new ControlLink(); control.df = {options: 'Camera Type'};
assert.equal(control.get_translated('Fixed'), dictionary.Fixed);
assert.equal(control.get_translated('Camera'), 'Camera');
control.df.options = 'CAM City'; assert.equal(control.get_translated('Camera'), 'Camera');
control.df.options = 'Country'; assert.equal(control.get_translated('Camera'), 'native:Camera');
assert.equal(geo.reference_link('camera_type', null, {}), '');
for (const [doctype, group, list, form] of [['Camera Type', 'camera_types', cameraList, cameraForm], ['Vehicle Type', 'vehicle_types', vehicleList, vehicleForm]]) {
  vm.runInContext(fs.readFileSync(list, 'utf8'), context);
  vm.runInContext(fs.readFileSync(form, 'utf8'), context);
  const field = doctype === 'Camera Type' ? 'camera_type' : 'vehicle_type';
  for (const row of core[group]) {
    assert.equal(geo.display_value(field, row.type_name), dictionary[row.type_name]);
    assert.equal(geo.reference_description(doctype, row.type_name, row.description), dictionary[row.description]);
    assert.equal(geo.reference_description(doctype, row.type_name, 'Camera'), 'Camera');
    assert.equal(geo.reference_description(doctype, 'Custom name', row.description), row.description);
    assert.equal(frappe.listview_settings[doctype].formatters.type_name(row.type_name), dictionary[row.type_name]);
    assert.equal(frappe.listview_settings[doctype].formatters.description(row.description, {}, {name: row.type_name}), escape(dictionary[row.description]));
    const name = {set_description(value) { this.value = value; }}, description = {set_description(value) { this.value = value; }};
    const frm = {doctype, doc: {name: 'new-placeholder', type_name: row.type_name, description: row.description}, fields_dict: {type_name: name, description}};
    handlers[doctype].refresh(frm);
    assert.equal(name.value, escape(dictionary[row.type_name]));
    assert.equal(description.value, escape(dictionary[row.description]));
    assert.equal(frm.doc.type_name, row.type_name);
    assert.equal(frm.doc.description, row.description);
    frm.doc.type_name = 'Custom name'; frm.doc.description = '<private>';
    handlers[doctype].type_name(frm); handlers[doctype].description(frm);
    assert.equal(name.value, ''); assert.equal(description.value, '');
  }
  assert.equal(frappe.listview_settings[doctype].formatters.type_name('Camera'), 'Camera');
  assert.equal(frappe.listview_settings[doctype].formatters.type_name('<private>'), '&lt;private&gt;');
  assert.equal(frappe.listview_settings[doctype].formatters.description('<private>', {}, {name: 'Custom'}), '&lt;private&gt;');
}
vm.runInContext(fs.readFileSync(cameraRecords, 'utf8'), context);
vm.runInContext(fs.readFileSync(vehicleRecords, 'utf8'), context);
for (const [doctype, field, known] of [['Camera', 'camera_type', 'Fixed'], ['CAM Vehicle', 'vehicle_type', 'Van']]) {
  const formatter = frappe.listview_settings[doctype].formatters[field];
  const html = formatter(known, {label: field === 'camera_type' ? 'Type' : 'Vehicle Type'});
  assert.ok(html.includes(`data-filter="${field},=,${known}"`));
  assert.ok(html.includes(`>${dictionary[known]}</a>`));
  assert.ok(formatter('<custom>', {}).includes('&lt;custom&gt;'));
  assert.ok(formatter('Camera', {}).includes('>Camera</a>'));
}
const naturalSource = fs.readFileSync(natural, 'utf8');
assert.ok(naturalSource.includes('window.cam_natural_earth = { initialize, on_zoom, inspect_point, toggle_panel };'));
vm.runInContext(naturalSource.replace('window.cam_natural_earth = { initialize, on_zoom, inspect_point, toggle_panel };', 'window.cam_natural_earth = { initialize, on_zoom, inspect_point, toggle_panel, layer_text, apply_choropleth };'), context);
const ne = window.cam_natural_earth;
assert.equal(ne.layer_text('Countries (1:110m)'), dictionary['Countries (1:110m)']);
assert.equal(ne.layer_text('Administrative 2 boundaries (states_provinces features)'), 'حدود إدارية من المستوى 2 (معالم الولايات والمحافظات)');
assert.equal(ne.layer_text('Graticule (reference grid) lines at 15° intervals'), 'خطوط شبكة الإحداثيات المرجعية بفواصل 15°');
assert.equal(ne.layer_text('bathymetry A 200'), 'قياس الأعماق A 200');
assert.equal(ne.layer_text('Custom <private>'), 'Custom <private>');
const elements = {
  '.cam-ne-metric': {value: 'cameras', selectedOptions: [{textContent: translate('Cameras per country')}]},
  '.cam-ne-method': {value: 'quantile', selectedOptions: [{textContent: translate('Quantile')}]},
  '.cam-ne-classes': {value: '5'}, '.cam-ne-custom-values': {value: '{}'}, '.cam-ne-choropleth-note': {}, '.cam-ne-legend': {replaceChildren() {}},
};
const page = {cam_map: {getZoom: () => 4}, cam_ne: {panel: {querySelector(selector) { return elements[selector] || null; }}, country_enabled: true, country_scale: '110m', enabled: new Set(['countries_110m']), geojson: {}}};
(async () => {
  await ne.apply_choropleth(page);
  assert.equal(calls[0].metric, 'cameras'); assert.equal(calls[0].method, 'quantile');
  assert.ok(elements['.cam-ne-choropleth-note'].textContent.includes(dictionary['Cameras per country']));
  assert.ok(elements['.cam-ne-choropleth-note'].textContent.includes(dictionary['Quantile']));
  assert.ok(!elements['.cam-ne-choropleth-note'].textContent.includes('quantile'));
  delete elements['.cam-ne-metric'].selectedOptions; delete elements['.cam-ne-method'].selectedOptions;
  for (const [metric, label] of [['movements', 'Movements per country'], ['population', 'Population (NE estimate)'], ['gdp', 'GDP (NE estimate)'], ['custom', 'Custom data (ISO → number)']]) {
    elements['.cam-ne-metric'].value = metric; elements['.cam-ne-method'].value = 'equal_interval';
    await ne.apply_choropleth(page);
    assert.equal(calls.at(-1).metric, metric); assert.equal(calls.at(-1).method, 'equal_interval');
    assert.ok(elements['.cam-ne-choropleth-note'].textContent.includes(dictionary[label]));
    assert.ok(elements['.cam-ne-choropleth-note'].textContent.includes(dictionary['Equal interval']));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
		result = subprocess.run(
			[
				"node",
				"-e",
				script,
				str(PUBLIC / "camera_i18n.js"),
				str(PUBLIC / "camera_geo_tools.js"),
				str(PUBLIC / "camera_natural_earth.js"),
				str(DESK / "doctype" / "camera_type" / "camera_type_list.js"),
				str(DESK / "doctype" / "vehicle_type" / "vehicle_type_list.js"),
				str(DESK / "doctype" / "camera_type" / "camera_type.js"),
				str(DESK / "doctype" / "vehicle_type" / "vehicle_type.js"),
				str(DESK / "doctype" / "camera" / "camera_list.js"),
				str(DESK / "doctype" / "cam_vehicle" / "cam_vehicle_list.js"),
				str(APP / "data" / "core_reference_data.json"),
				str(DESK / "page" / "camera_archive_map" / "camera_archive_map.js"),
				json.dumps(values, ensure_ascii=False),
			],
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
	unittest.main()
