"""Framework-independent regression tests for Frappe v16 (v16.62.2) compatibility."""

from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
import tomllib
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "camera_archive_management"
MODULE_ROOT = APP_ROOT / "camera_archive_management"
THIS_FILE = Path(__file__).resolve()


def _load_module_with_fake_frappe(
	module_path: Path,
	module_name: str,
	fake_frappe: types.ModuleType,
	extra_modules: dict[str, types.ModuleType] | None = None,
):
	saved = {}
	keys = [k for k in sys.modules if k == "frappe" or k.startswith("frappe.")]
	keys.extend(key for key in extra_modules or {} if key in sys.modules and key not in keys)
	for key in keys:
		saved[key] = sys.modules.pop(key)
	app_modules = {k for k in sys.modules if k.startswith("camera_archive_management.")}
	fake_frappe.__path__ = []
	if not hasattr(fake_frappe, "_"):
		# identity translator, mirrors frappe._ when no translation is loaded
		fake_frappe._ = lambda msg, lang=None, context=None: msg
	fake_utils = types.ModuleType("frappe.utils")
	fake_utils.__path__ = []
	fake_utils.getdate = lambda v: v
	fake_utils.get_datetime = lambda v: v
	fake_utils.now_datetime = lambda: None
	fake_utils.cint = lambda v: int(v or 0)
	fake_utils.flt = lambda v: float(v or 0)
	fake_utils.today = lambda: None
	fake_utils.add_days = lambda value, days: value
	fake_utils.time_diff_in_hours = lambda end, start: 0
	fake_utils.get_system_timezone = getattr(
		getattr(fake_frappe, "utils", None), "get_system_timezone", lambda: "UTC"
	)
	fake_frappe.utils = fake_utils
	fake_model = types.ModuleType("frappe.model")
	fake_model.__path__ = []
	fake_model.numeric_fieldtypes = ()
	fake_naming = types.ModuleType("frappe.model.naming")
	fake_naming.NamingSeries = type("NamingSeries", (), {})
	fake_document = types.ModuleType("frappe.model.document")
	fake_document.Document = object
	fake_query = types.ModuleType("frappe.query_builder")
	fake_query.__path__ = []
	fake_query.Case = type("Case", (), {})
	fake_functions = types.ModuleType("frappe.query_builder.functions")
	for name in ("Cast", "Coalesce", "Count", "Max", "Sum"):
		setattr(fake_functions, name, type(name, (), {}))
	injected = {
		"frappe": fake_frappe,
		"frappe.utils": fake_utils,
		"frappe.model": fake_model,
		"frappe.model.naming": fake_naming,
		"frappe.model.document": fake_document,
		"frappe.query_builder": fake_query,
		"frappe.query_builder.functions": fake_functions,
	}
	if importlib.util.find_spec("pypika") is None:

		class _StubTerm:
			def __init__(self, *args, **kwargs):
				pass

			def __getattr__(self, name):
				return self

			def __call__(self, *args, **kwargs):
				return self

			def __eq__(self, other):
				return self

			def __and__(self, other):
				return self

			def __or__(self, other):
				return self

			def __ge__(self, other):
				return self

			def __le__(self, other):
				return self

		fake_pypika = types.ModuleType("pypika")
		fake_pypika.__path__ = []
		fake_terms = types.ModuleType("pypika.terms")
		for name in ("Criterion", "Function", "LiteralValue", "Term"):
			setattr(fake_terms, name, _StubTerm)
		fake_pypika_functions = types.ModuleType("pypika.functions")
		fake_pypika_functions.NullIf = _StubTerm
		injected.update(
			{"pypika": fake_pypika, "pypika.terms": fake_terms, "pypika.functions": fake_pypika_functions}
		)
	injected.update(extra_modules or {})
	sys.modules.update(injected)
	try:
		spec = importlib.util.spec_from_file_location(module_name, module_path)
		assert spec and spec.loader
		mod = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(mod)
		return mod
	finally:
		for key in injected:
			sys.modules.pop(key, None)
		for key in set(sys.modules) - app_modules:
			if key.startswith("camera_archive_management."):
				sys.modules.pop(key, None)
		sys.modules.update(saved)


class TestNumberedRequestRouting(unittest.TestCase):
	def test_root_routes_and_first_series_are_safe(self):
		path = APP_ROOT / "utils/database.py"
		wanted = {
			"_SERIES",
			"_NUMBERED_METHODS",
			"_document_doctypes",
			"_numbered_doctypes",
			"_prepare_number_series",
		}
		parsed = ast.parse(path.read_text(encoding="utf-8"))
		selected = []
		for node in parsed.body:
			if isinstance(node, ast.FunctionDef) and node.name in wanted:
				selected.append(node)
			elif isinstance(node, ast.Assign) and any(
				isinstance(target, ast.Name) and target.id in wanted for target in node.targets
			):
				selected.append(node)
		db = Mock()
		naming = Mock()
		naming.return_value.get_prefix.return_value = "CASE-2026-"
		namespace = {
			"json": json,
			"unquote": unquote,
			"NamingSeries": naming,
			"frappe": SimpleNamespace(db=db),
		}
		exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), namespace)
		route = namespace["_numbered_doctypes"]

		def request(method, path):
			return SimpleNamespace(method=method, path=path)

		for short in ("/", "/api", "/api/v2", "/api/method"):
			self.assertEqual(route(request("POST", short), {}), set())
		self.assertEqual(
			route(request("POST", "/"), {"cmd": "frappe.client.insert", "doctype": "Camera Incident Case"}),
			{"Camera Incident Case"},
		)
		self.assertEqual(
			route(
				request("POST", "/api/method/frappe.client.insert_many"),
				{"docs": json.dumps([{"doctype": "Motion Event"}, {"doctype": "Camera Incident Case"}])},
			),
			{"Motion Event", "Camera Incident Case"},
		)
		self.assertEqual(
			route(request("POST", "/api/resource/Camera%20Incident%20Case"), {}), {"Camera Incident Case"}
		)
		self.assertEqual(
			route(request("POST", "/api/v2/method/camera_archive_management.api.events.create_sequence"), {}),
			{"Motion Event"},
		)
		self.assertEqual(route(request("POST", "/api/resource/Camera Account"), {}), set())
		self.assertEqual(route(request("GET", "/api/resource/Camera Incident Case"), {}), set())
		for doctype, series in namespace["_SERIES"].items():
			folder = doctype.lower().replace(" ", "_")
			meta = json.loads(
				(MODULE_ROOT / "doctype" / folder / f"{folder}.json").read_text(encoding="utf-8")
			)
			field = next(field for field in meta["fields"] if field["fieldname"] == "naming_series")
			self.assertEqual(field["default"], series)
		db.sql.return_value = ()
		self.assertTrue(namespace["_prepare_number_series"]({"Camera Incident Case"}))
		self.assertIn("insert ignore", db.multisql.call_args.args[0]["mariadb"])
		self.assertIn("on conflict", db.multisql.call_args.args[0]["postgres"])
		db.multisql.reset_mock()
		db.sql.return_value = (("CASE-2026-",),)
		self.assertFalse(namespace["_prepare_number_series"]({"Camera Incident Case"}))
		db.multisql.assert_not_called()


class TestChartOverrideCooperation(unittest.TestCase):
	def test_camera_time_series_and_siraj_group_sorting_coexist(self):
		class Chart(dict):
			def __getattr__(self, key):
				return self.get(key)

		fake = types.ModuleType("frappe")
		fake.whitelist = lambda **kwargs: (lambda function: function)
		fake._dict = Chart
		fake.parse_json = lambda value: json.loads(value) if isinstance(value, str) else value
		fake.get_meta = lambda doctype: SimpleNamespace(
			module="Camera Archive Management" if doctype == "Motion Event" else "Core"
		)
		charts = {
			"camera": Chart(document_type="Motion Event", chart_type="Count", type="Bar"),
			"heatmap": Chart(document_type="Motion Event", chart_type="Count", type="Heatmap"),
			"user": Chart(document_type="User", chart_type="Count", type="Bar"),
			"camera-group": Chart(document_type="Motion Event", chart_type="Group By", type="Bar"),
			"user-group": Chart(document_type="User", chart_type="Group By", type="Bar"),
		}
		fake.get_doc = lambda doctype, name: charts[name]

		def groups():
			return {"labels": ["B", "A", "C"], "datasets": [{"values": [2, 2, 3]}]}

		dashboard = types.ModuleType("frappe.desk.doctype.dashboard_chart.dashboard_chart")
		dashboard.get_chart_config = Mock(return_value="frappe")
		dashboard.get_group_by_chart_config = Mock(side_effect=lambda *args: groups())
		dashboard.get = Mock(side_effect=lambda **kwargs: groups())
		data = types.ModuleType("frappe.utils.data")
		data.format_date = lambda value, **kwargs: value
		dates = types.ModuleType("frappe.utils.dateutils")
		for name in ("get_from_date_from_timespan", "get_period", "get_period_beginning"):
			setattr(dates, name, lambda *args: args[0])
		utils_dashboard = types.ModuleType("frappe.utils.dashboard")
		utils_dashboard.cache_source = lambda function: function
		query = types.ModuleType("frappe.query_builder.functions")
		query.Date = lambda value: value
		database = types.ModuleType("camera_archive_management.utils.database")
		database.is_postgres = Mock(return_value=True)
		modules = {
			"frappe.desk": types.ModuleType("frappe.desk"),
			"frappe.desk.doctype": types.ModuleType("frappe.desk.doctype"),
			"frappe.desk.doctype.dashboard_chart": types.ModuleType("frappe.desk.doctype.dashboard_chart"),
			"frappe.desk.doctype.dashboard_chart.dashboard_chart": dashboard,
			"frappe.query_builder.functions": query,
			"frappe.utils.dashboard": utils_dashboard,
			"frappe.utils.data": data,
			"frappe.utils.dateutils": dates,
			"camera_archive_management.utils.database": database,
		}
		for name, module in modules.items():
			if name.count(".") < 4 and name.startswith("frappe.desk"):
				module.__path__ = []
		modules["frappe.desk.doctype.dashboard_chart"].dashboard_chart = dashboard
		module = _load_module_with_fake_frappe(APP_ROOT / "api/charts.py", "cam_chart_compat", fake, modules)
		document = SimpleNamespace(document_type="Motion Event", chart_type="Count", type="Bar")
		self.assertIs(module._load(None, document), document)
		module._time_series = Mock(return_value="camera")
		original = dashboard.get_chart_config
		module.install()
		wrapped = dashboard.get_chart_config
		module.install()
		self.assertIs(dashboard.get_chart_config, wrapped)
		self.assertEqual(wrapped(charts["camera"], [], None, None, None, None), "camera")
		for name in ("user", "heatmap", "camera-group"):
			self.assertEqual(wrapped(charts[name], [], None, None, None, None), "frappe")
		self.assertEqual(original.call_count, 3)
		for name in ("camera-group", "user-group"):
			with self.subTest(name=name):
				result = module.get(chart_name=name)
				self.assertEqual(result["labels"], ["C", "A", "B"])
				self.assertEqual(result["datasets"][0]["values"], [3, 2, 2])
		database.is_postgres.return_value = False
		self.assertEqual(wrapped(charts["camera"], [], None, None, None, None), "frappe")
		self.assertEqual(module._time_series.call_count, 1)


class TestFrappeV16StaticContracts(unittest.TestCase):
	def test_pyproject_targets_frappe_v16_and_python_314(self):
		data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
		self.assertEqual(data["project"]["requires-python"], ">=3.14")
		meta = data["tool"]["camera_archive_management"]
		self.assertEqual(meta["frappe-version"], ">=16,<17")
		self.assertEqual(meta["frappe-branch"], "version-16")
		self.assertEqual(meta["frappe-tested-version"], "16.62.2")
		self.assertEqual(meta["siraj-version"], "2.14.0")
		self.assertEqual(data["tool"]["ruff"]["target-version"], "py314")

	def test_hooks_declares_v16_desk_navigation_and_existing_logo(self):
		spec = importlib.util.spec_from_file_location("cam_hooks_v16_test", APP_ROOT / "hooks.py")
		assert spec and spec.loader
		hooks = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(hooks)

		self.assertEqual(hooks.app_home, "/desk/camera-archive-management")
		self.assertTrue(isinstance(hooks.add_to_apps_screen, list) and len(hooks.add_to_apps_screen) == 1)
		entry = hooks.add_to_apps_screen[0]
		self.assertEqual(entry["name"], "camera_archive_management")
		self.assertEqual(entry["route"], "/desk/camera-archive-management")
		self.assertEqual(entry["has_permission"], "camera_archive_management.api.map.has_app_permission")
		logo_rel = entry["logo"].removeprefix("/assets/camera_archive_management/")
		self.assertTrue((APP_ROOT / "public" / logo_rel).is_file(), f"Missing logo asset: {logo_rel}")
		# v16.62.2 navbar_settings.get_app_logo() picks logos[1] when exactly two apps declare
		# app_logo_url, so declaring it here would rebrand the entire site on a single-app bench.
		self.assertFalse(
			hasattr(hooks, "app_logo_url"), "app_logo_url would override the site-wide desk logo"
		)

	def test_app_ships_a_v16_dock_for_its_module_sidebar(self):
		# Frappe v16 imports `<app>/dock/<app>/<app>.json` (model/sync.py APP_ROOTED_DOCTYPES); without
		# it the app has no rail entry. Same shape as the ERPNext/HRMS version-16 docks.
		dock = json.loads(
			(APP_ROOT / "dock" / "camera_archive_management" / "camera_archive_management.json").read_text(
				encoding="utf-8"
			)
		)
		self.assertEqual(
			(dock["doctype"], dock["name"], dock["app"], dock["standard"], dock["user"]),
			("Dock", "camera_archive_management", "camera_archive_management", 1, ""),
		)
		modules = [
			line.strip() for line in (APP_ROOT / "modules.txt").read_text(encoding="utf-8").splitlines()
		]
		self.assertTrue(dock["items"])
		for item in dock["items"]:
			self.assertIn(item["link_type"], {"Sidebar", "Workspace", "URL"})
			# Frappe v16 dock icons conventionally use the "-soft" suffix, but some
			# shipped/core icons (map page, settings gear) have no soft variant in the
			# module-icons set and are valid Frappe icons.
			allowed_non_soft = {"map", "settings", "chart", "database"}
			self.assertTrue(
				(item["icon"].endswith("-soft") or item["icon"] in allowed_non_soft) and item["title"],
				item,
			)
			if item["link_type"] == "Sidebar":
				shipped_sidebars = {
					json.loads(p.read_text(encoding="utf-8"))["name"]
					for p in (APP_ROOT / "camera_archive_management" / "sidebar").rglob("*.json")
				}
				self.assertTrue(
					item["link_to"] in modules or item["link_to"] in shipped_sidebars,
					f"Sidebar dock entry must name a Module Def or shipped Sidebar: {item['link_to']}",
				)

	def test_no_deprecated_frappe_test_case_or_cache_call_or_limit_page_length(self):
		for path in sorted(APP_ROOT.rglob("*.py")):
			if path.resolve() == THIS_FILE:
				continue
			text = path.read_text(encoding="utf-8")
			self.assertNotIn("frappe.cache(", text, f"Deprecated frappe.cache() call in {path}")
			self.assertNotIn("limit_page_length", text, f"Deprecated limit_page_length in {path}")
			if path.name.startswith("test_"):
				self.assertNotIn("FrappeTestCase", text, f"Deprecated FrappeTestCase in {path}")

	def test_all_api_whitelists_specify_explicit_http_methods(self):
		for path in sorted((APP_ROOT / "api").glob("*.py")):
			if path.name.startswith("test_") or path.name == "__init__.py":
				continue
			tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
			for node in ast.walk(tree):
				if not isinstance(node, ast.FunctionDef):
					continue
				for dec in node.decorator_list:
					if (
						isinstance(dec, ast.Call)
						and isinstance(dec.func, ast.Attribute)
						and dec.func.attr == "whitelist"
					):
						kw_names = {kw.arg for kw in dec.keywords}
						self.assertIn(
							"methods",
							kw_names,
							f"{path.name}:{node.name} must specify methods= on @frappe.whitelist",
						)

	def test_no_raw_sql_count_strings_in_orm_queries(self):
		for rel in ("api/map.py", "api/natural_earth.py"):
			text = (APP_ROOT / rel).read_text(encoding="utf-8")
			self.assertNotIn("count(name)", text.lower(), f"Raw SQL count string in {rel}")
			self.assertIn(
				'{"COUNT": "name", "as": "total"}', text, f"Expected v16 dict COUNT syntax in {rel}"
			)

	def test_all_doctypes_use_creation_sort_and_unique_permissions(self):
		doctype_jsons = sorted((MODULE_ROOT / "doctype").glob("*/*.json"))
		self.assertEqual(len(doctype_jsons), 25)
		for path in doctype_jsons:
			data = json.loads(path.read_text(encoding="utf-8"))
			self.assertEqual(data.get("sort_field"), "creation", f"{path.name} sort_field must be creation")
			seen = set()
			for perm in data.get("permissions", []):
				key = (perm.get("role"), perm.get("permlevel", 0))
				self.assertNotIn(key, seen, f"Duplicate permission row {key} in {path.name}")
				seen.add(key)

	def test_all_python_files_compile_cleanly(self):
		for path in sorted(APP_ROOT.rglob("*.py")):
			ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

	def test_user_facing_python_messages_are_translated(self):
		"""Mirror frappe/semgrep-rules translate checks (ux.yml, report.yml) and verify ar.csv coverage."""
		import csv

		with open(APP_ROOT / "translations" / "ar.csv", encoding="utf-8") as handle:
			arabic = {row[0]: row[1] for row in csv.reader(handle) if len(row) > 1}
		untranslated, missing_arabic = [], set()
		for path in sorted(APP_ROOT.rglob("*.py")):
			if path.name.startswith("test_"):
				continue
			rel = path.relative_to(REPO_ROOT)
			in_report = "report" in path.parts
			for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
				if isinstance(node, ast.Call) and ast.unparse(node.func) in (
					"frappe.throw",
					"frappe.msgprint",
				):
					candidates = node.args[:1] + [kw.value for kw in node.keywords if kw.arg == "title"]
					for arg in candidates:
						if isinstance(arg, ast.JoinedStr) or (
							isinstance(arg, ast.Constant) and isinstance(arg.value, str)
						):
							untranslated.append(f"{rel}:{node.lineno}")
				if in_report and isinstance(node, ast.Dict):
					for key, value in zip(node.keys, node.values, strict=True):
						if (
							isinstance(key, ast.Constant)
							and key.value == "label"
							and isinstance(value, ast.Constant)
						):
							untranslated.append(f"{rel}:{value.lineno}")
				if (
					isinstance(node, ast.Call)
					and isinstance(node.func, ast.Name)
					and node.func.id == "_"
					and node.args
					and isinstance(node.args[0], ast.Constant)
					and not arabic.get(node.args[0].value, "").strip()
				):
					missing_arabic.add(node.args[0].value)
		self.assertEqual(untranslated, [], "User-facing literals must be wrapped in _()")
		self.assertEqual(sorted(missing_arabic), [], "Translatable Python strings missing from ar.csv")

	def test_whitelisted_arguments_are_annotated_but_not_runtime_enforced(self):
		"""Mirror Semgrep `missing-argument-type-hint` without changing v16 request coercion.

		Frappe v16 `validate_argument_types` skips string annotations, so every module that
		exposes whitelisted endpoints keeps `from __future__ import annotations`; the hints
		document accepted payloads while the endpoint bodies keep doing explicit validation.
		"""
		missing, unguarded = [], []
		for path in sorted(APP_ROOT.rglob("*.py")):
			if path.name.startswith("test_"):
				continue
			tree = ast.parse(path.read_text(encoding="utf-8"))
			rel = path.relative_to(REPO_ROOT)
			whitelisted = [
				node
				for node in ast.walk(tree)
				if isinstance(node, ast.FunctionDef)
				and any("frappe.whitelist" in ast.unparse(dec) for dec in node.decorator_list)
			]
			if not whitelisted:
				continue
			has_future = any(
				isinstance(n, ast.ImportFrom)
				and n.module == "__future__"
				and any(a.name == "annotations" for a in n.names)
				for n in tree.body
			)
			if not has_future:
				unguarded.append(str(rel))
			for fn in whitelisted:
				params = fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs
				missing += [
					f"{rel}:{fn.name}({p.arg})"
					for p in params
					if p.annotation is None and p.arg not in ("self", "cls")
				]
		self.assertEqual(missing, [], "Whitelisted arguments without type hints")
		self.assertEqual(unguarded, [], "Whitelisted modules must keep `from __future__ import annotations`")

	def test_script_report_column_labels_are_unique(self):
		"""Duplicate labels are indistinguishable in the grid, exports and translations."""
		reports = sorted((MODULE_ROOT / "report").glob("*/*.py"))
		self.assertTrue(reports)
		checked = 0
		for path in reports:
			tree = ast.parse(path.read_text(encoding="utf-8"))
			for assign in ast.walk(tree):
				if not (
					isinstance(assign, ast.Assign)
					and any(
						isinstance(target, ast.Name) and target.id == "columns" for target in assign.targets
					)
					and isinstance(assign.value, ast.List)
				):
					continue
				labels = []
				for node in ast.walk(assign.value):
					if not isinstance(node, ast.Dict):
						continue
					for key, value in zip(node.keys, node.values, strict=True):
						if not (isinstance(key, ast.Constant) and key.value == "label"):
							continue
						if (
							isinstance(value, ast.Call)
							and value.args
							and isinstance(value.args[0], ast.Constant)
						):
							value = value.args[0]
						if isinstance(value, ast.Constant) and isinstance(value.value, str):
							labels.append(value.value)
				if labels:
					checked += 1
					duplicates = sorted({label for label in labels if labels.count(label) > 1})
					self.assertEqual(duplicates, [], f"{path.relative_to(REPO_ROOT)}:{assign.lineno}")
		# Only Script/Query reports with a Python implementation define columns in code;
		# Report Builder / JSON-only reports have no Python column definitions.
		script_dirs = {p.parent for p in reports if p.name != "__init__.py"}
		self.assertGreaterEqual(checked, len(script_dirs))

	def test_arabic_translations_preserve_placeholders_and_are_unique(self):
		import csv
		import re

		placeholder = re.compile(r"\{[^{}]*\}")
		with open(APP_ROOT / "translations" / "ar.csv", encoding="utf-8") as handle:
			rows = [row for row in csv.reader(handle) if row]
		sources = [row[0] for row in rows]
		self.assertEqual(len(sources), len(set(sources)), "Duplicate source strings in ar.csv")
		broken = [
			row[0]
			for row in rows
			if len(row) > 1 and sorted(placeholder.findall(row[0])) != sorted(placeholder.findall(row[1]))
		]
		self.assertEqual(broken, [], "ar.csv translations must keep every {n} placeholder")


class TestFrappeV16PythonBugFixes(unittest.TestCase):
	def test_remove_archive_doctypes_reads_values_not_keys_from_legacy_dict_row(self):
		fake_frappe = types.ModuleType("frappe")
		fake_frappe.ValidationError = type("ValidationError", (Exception,), {})
		fake_frappe.throw = lambda msg, exc=Exception: (_ for _ in ()).throw(exc(msg))
		legacy_row = {
			"default_motion_importance": "High",
			"enable_nearby_camera_alerts": 1,
			"nearby_camera_radius": 250,
		}
		fake_frappe.db = SimpleNamespace(
			table_exists=lambda dt: dt == "Archive Settings",
			get_table_columns=lambda dt: list(legacy_row.keys()),
			sql=lambda query, *a, **kw: [] if "tabSingles" in query else [legacy_row],
		)
		mod = _load_module_with_fake_frappe(
			APP_ROOT / "patches/v1_0/remove_archive_doctypes.py",
			"cam_remove_archive_test",
			fake_frappe,
		)
		values = mod._motion_settings_values()
		self.assertEqual(values, legacy_row)

	def test_retired_area_columns_are_read_from_the_restored_physical_table(self):
		fake_frappe = types.ModuleType("frappe")
		fake_frappe.db = SimpleNamespace(
			table_exists=Mock(return_value=True),
			describe=Mock(return_value=[("name", "varchar"), ("area_name", "varchar")]),
		)
		mod = _load_module_with_fake_frappe(
			APP_ROOT / "patches/v1_0/remove_camera_area.py", "cam_area_columns_test", fake_frappe
		)
		self.assertEqual(mod._columns("Camera Area"), {"name", "area_name"})
		fake_frappe.db.table_exists.assert_called_once_with("Camera Area", cached=False)
		fake_frappe.db.describe.assert_called_once_with("Camera Area")

	def test_retired_area_archive_finds_suffixed_files_and_keeps_the_logical_name(self):
		fake_frappe = types.ModuleType("frappe")
		fake_frappe.db = SimpleNamespace(get_value=Mock(side_effect=[None, "FILE-1"]), set_value=Mock())
		file = Mock()
		file.name = "FILE-1"
		file.get.return_value = "camera-area-historyabcdef.json"
		file.get_content.return_value = json.dumps(
			{"format": "camera-area-history", "areas": [{"name": "AREA-1"}]}
		).encode()
		fake_frappe.get_doc = Mock(return_value=file)
		mod = _load_module_with_fake_frappe(
			APP_ROOT / "patches/v1_0/remove_camera_area.py", "cam_area_archive_test", fake_frappe
		)
		mod._archive([SimpleNamespace(name="AREA-1")], [], [], {})
		self.assertEqual(
			fake_frappe.db.get_value.call_args_list[1].args[1]["file_name"],
			["like", "camera-area-history%.json"],
		)
		fake_frappe.db.set_value.assert_called_once_with(
			"File", "FILE-1", "file_name", "camera-area-history.json", update_modified=False
		)

	def test_has_app_permission_returns_explicit_bool(self):
		fake_frappe = types.ModuleType("frappe")
		fake_frappe.whitelist = lambda *a, **kw: (lambda fn: fn)
		fake_frappe.session = SimpleNamespace(user="Guest")
		fake_frappe.has_permission = lambda dt, ptype="read", throw=False: 1 if dt == "Camera" else 0
		mod = _load_module_with_fake_frappe(APP_ROOT / "api/map.py", "cam_api_map_perm_test", fake_frappe)

		self.assertIs(mod.has_app_permission(), False)
		fake_frappe.session.user = "viewer@example.com"
		self.assertIs(mod.has_app_permission(), True)
		fake_frappe.has_permission = lambda dt, ptype="read", throw=False: 0
		self.assertIs(mod.has_app_permission(), False)

	def test_vehicle_movement_timeline_batches_file_visibility_lookup(self):
		queries = []
		fake_rows = [
			SimpleNamespace(name="F-1", file_url="/files/public.png", is_private=0),
			SimpleNamespace(name="F-2", file_url="/private/files/allowed.png", is_private=1),
			SimpleNamespace(name="F-3", file_url="/private/files/denied.png", is_private=1),
			SimpleNamespace(name="F-4", file_url="/files/dup.png", is_private=0),
			SimpleNamespace(name="F-5", file_url="/files/dup.png", is_private=0),
			SimpleNamespace(name="F-1x", file_url="/private/files/shared.png", is_private=1),
			SimpleNamespace(name="F-2", file_url="/private/files/shared.png", is_private=1),
		]
		fake_frappe = types.ModuleType("frappe")
		fake_frappe.get_all = lambda dt, **kw: (queries.append((dt, kw)), fake_rows)[1]
		fake_frappe.has_permission = lambda dt, ptype, name, throw=False: name == "F-2"
		mod = _load_module_with_fake_frappe(
			MODULE_ROOT / "report/vehicle_movement_timeline/vehicle_movement_timeline.py",
			"cam_timeline_batch_test",
			fake_frappe,
		)
		result = mod._load_visible_image_map(
			{
				"/files/public.png",
				"/private/files/allowed.png",
				"/private/files/denied.png",
				"/files/dup.png",
				"/private/files/shared.png",
				"javascript:alert(1)",
			}
		)
		self.assertEqual(len(queries), 1)
		self.assertEqual(queries[0][1]["limit"], 0)
		self.assertEqual(
			result,
			{
				"/files/public.png": "/files/public.png",
				"/private/files/allowed.png": "/private/files/allowed.png",
				"/files/dup.png": "/files/dup.png",
				"/private/files/shared.png": "/private/files/shared.png",
			},
		)

		# Verify >500 URL chunking and no limit truncation when one URL has many File rows
		chunk_queries = []
		big_urls = {f"/files/img-{i:04d}.png" for i in range(505)}
		big_urls.add("/files/heavily-duplicated.png")

		def fake_get_all(dt, **kw):
			chunk_queries.append(kw)
			self.assertEqual(kw["limit"], 0)
			out = []
			for url in kw["filters"]["file_url"][1]:
				if url == "/files/heavily-duplicated.png":
					for k in range(10):
						out.append(SimpleNamespace(name=f"DUP-{k}", file_url=url, is_private=0))
				else:
					out.append(SimpleNamespace(name=f"F-{url}", file_url=url, is_private=0))
			return out

		fake_frappe.get_all = fake_get_all
		big_result = mod._load_visible_image_map(big_urls)
		self.assertEqual(len(chunk_queries), 2)
		self.assertIn("/files/heavily-duplicated.png", big_result)
		self.assertEqual(len(big_result), 506)

	def test_camera_validate_image_gallery_uses_unlimited_file_lookup(self):
		text = (MODULE_ROOT / "doctype/camera/camera.py").read_text(encoding="utf-8")
		tree = ast.parse(text)
		found = False
		for node in ast.walk(tree):
			if isinstance(node, ast.FunctionDef) and node.name == "_validate_image_gallery":
				for sub in ast.walk(node):
					if (
						isinstance(sub, ast.Call)
						and isinstance(sub.func, ast.Attribute)
						and sub.func.attr == "get_all"
					):
						kws = {kw.arg: ast.unparse(kw.value) for kw in sub.keywords}
						if "['in', urls]" in kws.get("filters", ""):
							self.assertEqual(kws.get("limit"), "0")
							found = True
		self.assertTrue(found, "_validate_image_gallery must keep its complete gallery File lookup unlimited")

	def test_motion_event_populate_nearby_cameras_handles_multiple_and_deleted_links(self):
		fake_frappe = types.ModuleType("frappe")
		fake_model_doc = types.ModuleType("frappe.model.document")
		fake_model_doc.Document = object
		fake_model = types.ModuleType("frappe.model")
		fake_model.__path__ = []
		fake_model.numeric_fieldtypes = ()
		fake_qb_mod = types.ModuleType("frappe.query_builder")
		fake_qb_mod.__path__ = []
		fake_qb_mod.Case = lambda: _Expr()
		fake_qb_fns = types.ModuleType("frappe.query_builder.functions")

		class _Expr:
			def __getattr__(self, _name):
				return self

			def __and__(self, _other):
				return self

			def __eq__(self, _other):
				return self

			def __or__(self, _other):
				return self

			def __ne__(self, _other):
				return self

			def __ge__(self, _other):
				return self

			def __le__(self, _other):
				return self

			def isnotnull(self):
				return self

			def __call__(self, *a, **kw):
				return self

		class _Query(_Expr):
			def run(self, as_dict=False):
				return []

		fake_qb_fns.Cast = lambda *a, **kw: _Expr()
		fake_frappe.qb = SimpleNamespace(DocType=lambda _dt: _Expr(), from_=lambda _t: _Query())
		fake_frappe.ValidationError = type("ValidationError", (Exception,), {})
		fake_frappe.get_single = lambda _dt: SimpleNamespace(
			enable_nearby_camera_alerts=1, nearby_camera_radius=100
		)
		fake_frappe.db = SimpleNamespace(
			db_type="mariadb",
			get_single_value=lambda dt, field: {
				"enable_nearby_camera_alerts": 1,
				"nearby_camera_radius": 100,
			}.get(field, "Medium"),
			get_value=lambda *a, **kw: None,
		)
		mod = _load_module_with_fake_frappe(
			MODULE_ROOT / "doctype/motion_event/motion_event.py",
			"cam_motion_event_nearby_test",
			fake_frappe,
			extra_modules={
				"frappe.model": fake_model,
				"frappe.model.document": fake_model_doc,
				"frappe.query_builder": fake_qb_mod,
				"frappe.query_builder.functions": fake_qb_fns,
			},
		)

		class DummyEvent:
			def __init__(self):
				self.camera = "CAM-SRC"
				self.latitude_snapshot = "52.37"
				self.longitude_snapshot = "4.90"
				self.nearby_cameras = []

			def set(self, field, val):
				setattr(self, field, val)

			def append(self, field, row):
				getattr(self, field).append(row)

		# 1. Stale link pointing to deleted camera (linked_cameras == []) must NOT raise UnboundLocalError
		outgoing = [SimpleNamespace(camera="CAM-DELETED", note="Gone")]
		seen_empty_calls = []

		def fake_get_all_empty(dt, **kw):
			seen_empty_calls.append(dt)
			return outgoing if dt == "Camera Nearby Camera" and "parent" in kw["filters"] else []

		fake_frappe.get_all = fake_get_all_empty
		mod.frappe = fake_frappe
		ev_empty = DummyEvent()
		mod.MotionEvent._populate_nearby_cameras(ev_empty)
		self.assertEqual(ev_empty.nearby_cameras, [])
		self.assertIn("Camera", seen_empty_calls)

		# 2. Two connected cameras outside radius must BOTH be appended with their own notes
		outgoing_two = [
			SimpleNamespace(camera="CAM-A", note="North gate"),
			SimpleNamespace(camera="CAM-B", note="South gate"),
		]
		peers = [
			SimpleNamespace(name="CAM-A", city="A", status="Active", latitude="53.0", longitude="4.90"),
			SimpleNamespace(name="CAM-B", city="B", status="Active", latitude="51.0", longitude="4.90"),
		]

		def fake_get_all_multi(dt, **kw):
			if dt == "Camera Nearby Camera":
				return outgoing_two if "parent" in kw["filters"] else []
			if dt == "Camera" and "name" in kw["filters"]:
				return peers
			return []

		fake_frappe.get_all = fake_get_all_multi
		ev_multi = DummyEvent()
		mod.MotionEvent._populate_nearby_cameras(ev_multi)
		by_cam = {row["camera"]: row for row in ev_multi.nearby_cameras}
		self.assertEqual(set(by_cam), {"CAM-A", "CAM-B"})
		self.assertEqual(by_cam["CAM-A"]["note"], "Configured connection: North gate")
		self.assertEqual(by_cam["CAM-B"]["note"], "Configured connection: South gate")


class TestFrappeV16MapViewAdapter(unittest.TestCase):
	def test_map_view_v16_async_setup_and_render_for_all_three_doctypes(self):
		camera_js = (MODULE_ROOT / "doctype/camera/camera_list.js").as_posix()
		motion_js = (MODULE_ROOT / "doctype/motion_event/motion_event_list.js").as_posix()
		boundary_js = (MODULE_ROOT / "doctype/geo_boundary/geo_boundary_list.js").as_posix()
		script = f"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const calls = [];
const stockRenders = [];
const stockMapData = [];
let resolveCameraFirst = null;

function makeEl(tag = "div") {{
	const el = {{
		tagName: tag.toUpperCase(),
		className: "",
		textContent: "",
		innerHTML: "",
		get outerHTML() {{ return `<${{tag}} class="${{this.className}}">${{this.textContent}}</${{tag}}>`; }},
		style: {{ setProperty() {{}} }},
		dataset: {{}},
		children: [],
		attrs: {{}},
		isConnected: true,
		clientHeight: 600,
		classList: {{ add() {{}}, remove() {{}}, contains() {{ return false; }} }},
		setAttribute(k, v) {{ this.attrs[k] = v; }},
		addEventListener() {{}},
		append(...nodes) {{ this.children.push(...nodes); }},
		replaceChildren(...nodes) {{ this.children = nodes; }},
		querySelector() {{ return null; }},
		cloneNode() {{ return makeEl(tag); }},
		nodeType: 1,
	}};
	if (tag === "template") el.content = makeEl("fragment");
	return el;
}}

function makeMap() {{
	const layers = new Set();
	return {{
		layers,
		fitCalls: 0,
		invalidateCalls: 0,
		invalidateSize() {{ this.invalidateCalls += 1; }},
		getContainer() {{ return makeEl("div"); }},
		addLayer(l) {{ layers.add(l); }},
		removeLayer(l) {{ layers.delete(l); }},
		hasLayer(l) {{ return layers.has(l); }},
		eachLayer(fn) {{ for (const l of layers) fn(l); }},
		fitBounds() {{ this.fitCalls += 1; }},
		on() {{}},
		off() {{}},
		getZoom() {{ return 12; }},
		project(ll) {{
			const lat = Array.isArray(ll) ? ll[0] : ll.lat;
			const lng = Array.isArray(ll) ? ll[1] : ll.lng;
			return {{ x: lng * 100, y: lat * 100 }};
		}},
		unproject(pt) {{ return {{ lat: pt.y / 100, lng: pt.x / 100 }}; }},
		latLngToLayerPoint([lat, lon]) {{ return {{ x: lon * 10, y: lat * 10 }}; }},
		layerPointToLatLng(pt) {{ return {{ lat: pt.y / 10, lng: pt.x / 10 }}; }},
	}};
}}

class FakeTileLayer {{
	addTo(map) {{ map.addLayer(this); return this; }}
	on() {{ return this; }}
}}

const L = {{
	TileLayer: FakeTileLayer,
	tileLayer(url, opts) {{ const t = new FakeTileLayer(); t.url = url; t.opts = opts; return t; }},
	featureGroup() {{
		const items = [];
		return {{
			items,
			addLayer(m) {{ items.push(m); }},
			eachLayer(fn) {{ items.forEach(fn); }},
			addTo(map) {{ map.addLayer(this); return this; }},
			getBounds() {{ return {{ isValid: () => items.length > 0, pad: () => ({{}}) }}; }},
		}};
	}},
	layerGroup() {{
		const items = [];
		return {{
			items,
			clearLayers() {{ items.length = 0; }},
			addLayer(m) {{ items.push(m); }},
			eachLayer(fn) {{ items.forEach(fn); }},
			addTo(map) {{ map.addLayer(this); return this; }},
		}};
	}},
	marker(latlng, opts) {{
		return {{
			latlng, opts, options: opts, icon: opts?.icon,
			bindPopup() {{ return this; }},
			on() {{ return this; }},
			getElement() {{ return null; }},
			openPopup() {{}},
			closePopup() {{}},
			setIcon(icon) {{ this.icon = icon; return this; }},
		}};
	}},
	divIcon(opts) {{ return opts; }},
	polyline(points, opts) {{ return {{ points, opts, addTo() {{ return this; }} }}; }},
	latLng(lat, lng) {{ return {{ lat, lng }}; }},
	point(x, y) {{ return {{ x, y }}; }},
	latLngBounds(pts) {{ return {{ isValid: () => pts.length > 0, pad: () => ({{}}) }}; }},
	DomEvent: {{ disableClickPropagation() {{}}, disableScrollPropagation() {{}} }},
}};

function applySirajPins(layer) {{
	const icon = {{ options: {{ className: "sx-pin-wrapper" }} }};
	layer.eachLayer(record => record.eachLayer(marker => {{ if (marker.setIcon) marker.setIcon(icon); }}));
}}

// Faithful Frappe v16.62.2 MapView baseline (no get_coords_method, async setup_view, render_map_data(features))
class MapView {{
	constructor(doctype, filters = []) {{
		this.doctype = doctype;
		this._filters = filters;
		this.settings = {{}};
		this.map_id = "map-" + doctype;
		this.map = null;
		this.data = [];
		this.$paging_area = {{ find: () => ({{ children: () => [], append() {{}} }}) }};
	}}
	get_filters_for_args() {{ return this._filters; }}
	setup_view() {{
		return new Promise((resolve) => setTimeout(() => {{
			this.map = makeMap();
			resolve();
		}}, 5));
	}}
	render() {{
		stockRenders.push(this.doctype);
		this.render_map_data([]);
	}}
	render_map_data(features) {{
		stockMapData.push({{ doctype: this.doctype, features }});
	}}
}}

const containers = new Map();
const document = {{
	createElement: (tag) => makeEl(tag),
	getElementById: (id) => {{
		if (!containers.has(id)) containers.set(id, makeEl("div"));
		return containers.get(id);
	}},
}};

const frappe = {{
	listview_settings: {{}},
	views: {{ MapView }},
	router: {{ on() {{}} }},
	set_route() {{}},
	call(opts) {{
		calls.push(opts);
		if (opts.method === "camera_archive_management.api.tiles.config") {{
			return Promise.resolve({{ message: {{ layers: [], fetch_enabled: false }} }});
		}}
		if (opts.args.doctype === "Camera" && opts.args.filters.length === 1 && opts.args.filters[0][3] === "STALE") {{
			return new Promise((resolve) => {{
				resolveCameraFirst = () => resolve({{
					message: {{
						type: "FeatureCollection",
						features: [{{ type: "Feature", geometry: {{ type: "Point", coordinates: [1, 1] }}, properties: {{ name: "CAM-STALE", label: "Stale" }} }}],
					}},
				}});
			}});
		}}
		if (opts.args.doctype === "Camera") {{
			return Promise.resolve({{
				message: {{
					type: "FeatureCollection",
					features: [{{ type: "Feature", geometry: {{ type: "Point", coordinates: [4.9, 52.37] }}, properties: {{ name: "CAM-0001", label: "Gate A" }} }}],
				}},
			}});
		}}
		if (opts.args.doctype === "Motion Event") {{
			return Promise.resolve({{
				message: {{
					type: "FeatureCollection",
					features: [{{ type: "Feature", geometry: {{ type: "Point", coordinates: [4.9, 52.37] }}, properties: {{ name: "MOT-00001", camera: "CAM-0001", vehicle: "VEH-0001", vehicle_name: "Van 1", vehicle_total_movements: 3 }} }}],
				}},
			}});
		}}
		if (opts.args.doctype === "Geo Boundary") {{
			return Promise.resolve({{
				message: {{
					type: "FeatureCollection",
					features: [{{ type: "Feature", geometry: {{ type: "Point", coordinates: [4.9, 52.37] }}, properties: {{ name: "BND-0001" }} }}],
				}},
			}});
		}}
		return Promise.resolve({{ message: {{ type: "FeatureCollection", features: [] }} }});
	}},
}};

const window = {{
	location: {{ origin: "https://example.test" }},
	setTimeout,
	requestAnimationFrame: (fn) => fn(),
	cam_geo: {{ display_value(field, value) {{ return value; }} }},
	L,
}};

const ctx = vm.createContext({{
	frappe, L, window, document, setTimeout, clearTimeout,
	__: (s, args) => Array.isArray(args) ? s.replace(/\\{{0\\}}/g, args[0]) : s,
	console, Promise, Set, Map, Number, Array, Math, encodeURIComponent,
}});

for (const file of [{json.dumps(camera_js)}, {json.dumps(motion_js)}, {json.dumps(boundary_js)}]) {{
	vm.runInContext(fs.readFileSync(file, "utf8"), ctx, {{ filename: file }});
}}

(async () => {{
	// 1. Camera: duplicate renders queued BEFORE async setup_view resolves coalesce into 1 HTTP call
	const cam = new MapView("Camera", [["Camera", "status", "=", "QUEUED_OLD"]]);
	cam.settings = frappe.listview_settings["Camera"];
	const camSetup = cam.setup_view();
	assert.strictEqual(cam.map, null, "setup_view should be async like Frappe v16");
	const queuedOld = cam.render();
	cam._filters = [["Camera", "status", "=", "Active"]];
	const queuedFresh = cam.render();
	await Promise.all([camSetup, queuedOld, queuedFresh]);
	assert.ok(cam.map, "map must be initialized after setup_view");
	assert.strictEqual(
		calls.filter((c) => c.args?.doctype === "Camera" && c.args?.filters?.[0]?.[3] === "QUEUED_OLD").length,
		0,
		"superseded render queued before setup_view resolved must not fire frappe.call"
	);
	assert.strictEqual(cam.markerLayer.items.length, 1);
	applySirajPins(cam.markerLayer);
	assert.strictEqual(cam.markerLayer.items[0].items[0].icon.className, "cam-leaflet-icon");
	assert.strictEqual(cam.coords.features[0].properties.name, "CAM-0001");
	assert.strictEqual(cam.map.invalidateCalls, 1);

	// 1b. Out-of-order in-flight frappe.call response must be ignored
	cam._filters = [["Camera", "status", "=", "STALE"]];
	const staleInFlight = cam.render();
	await new Promise((r) => setTimeout(r, 0));
	assert.strictEqual(typeof resolveCameraFirst, "function", "stale request must be in flight");
	cam._filters = [["Camera", "status", "=", "Active"]];
	await cam.render();
	resolveCameraFirst();
	await staleInFlight;
	assert.strictEqual(cam.coords.features[0].properties.name, "CAM-0001", "stale response must not overwrite newer coords");

	// 1c. Map torn down / replaced while frappe.call is in flight must abort rendering
	resolveCameraFirst = null;
	cam._filters = [["Camera", "status", "=", "STALE"]];
	const replacedRender = cam.render();
	await new Promise((r) => setTimeout(r, 0));
	cam.map = makeMap();
	resolveCameraFirst();
	await replacedRender;
	assert.strictEqual(cam.coords.features[0].properties.name, "CAM-0001", "response for replaced map must not mutate state");

	// 2. Motion Event: snapshot features rendered via custom cluster override
	const mot = new MapView("Motion Event", [["Motion Event", "motion_type", "=", "Entry"]]);
	mot.settings = frappe.listview_settings["Motion Event"];
	await mot.setup_view();
	await mot.render();
	assert.strictEqual(mot.coords.features.length, 1);
	assert.strictEqual(mot.markerLayer.items.length, 1);
	applySirajPins(mot.markerLayer);
	assert.strictEqual(mot.markerLayer.items[0].items[0].icon.className, "cam-motion-user-location-leaflet");
	assert.strictEqual(mot.map.invalidateCalls, 1);

	// An expanded cluster adds a spider line alongside vehicle markers. Every entry must still
	// expose Siraj's nested eachLayer contract, and a line has no icon to replace.
	const features = [0, 1, 2].map((index) => ({{
		type: "Feature", geometry: {{ type: "Point", coordinates: [4.9, 52.37] }},
		properties: {{ name: `MOT-${{index}}`, camera: "CAM-1", vehicle: `VEH-${{index}}`, vehicle_name: `Van ${{index}}` }},
	}}));
	mot.render_map_data(features);
	const key = [...mot.__camMotionMapState.expanded];
	assert.strictEqual(key.length, 0);
	const cluster = mot.markerLayer.items[0].items[0];
	applySirajPins(mot.markerLayer);
	assert.strictEqual(cluster.icon.className, "cam-motion-user-location-leaflet");
	mot.__camMotionMapState.expanded.add(cluster.opts.camMotionClusterKey);
	mot.__camMotionMapState.render();
	assert.strictEqual(mot.markerLayer.items.length, 6);
	applySirajPins(mot.markerLayer);
	assert.ok(mot.markerLayer.items.filter(record => record.items[0].points).length === 3);
	assert.ok(mot.markerLayer.items.filter(record => record.items[0].setIcon).every(record => record.items[0].icon.className === "cam-motion-user-location-leaflet"));

	// 3. Geo Boundary: centroid features delegated to stock render_map_data with title populated
	const bnd = new MapView("Geo Boundary", []);
	bnd.settings = frappe.listview_settings["Geo Boundary"];
	await bnd.setup_view();
	await bnd.render();
	const bndCall = stockMapData.find((entry) => entry.doctype === "Geo Boundary");
	assert.ok(bndCall, "Geo Boundary must delegate to stock render_map_data(features)");
	assert.strictEqual(bndCall.features.length, 1);
	assert.strictEqual(bndCall.features[0].properties.title, "BND-0001");
	assert.strictEqual(bnd.map.invalidateCalls, 1);

	// 4. Unrelated DocType passes straight through to stock MapView.render
	const gaz = new MapView("Geo Gazetteer Place", []);
	await gaz.setup_view();
	gaz.render();
	assert.deepStrictEqual(stockRenders, ["Geo Gazetteer Place"]);

	// 5. Lazy list.bundle.js Form -> Map transition: scripts execute BEFORE MapView exists,
	//    unpatched setup_view runs without onload(), then before_render() + render() still works!
	const lazyCalls = [];
	const lazyStockRenders = [];
	const lazyStockMapData = [];
	const lazyFrappe = {{
		listview_settings: {{}},
		views: {{}},
		router: {{ on() {{}} }},
		set_route() {{}},
		call(opts) {{
			lazyCalls.push(opts);
			if (opts.method === "camera_archive_management.api.tiles.config") {{
				return Promise.resolve({{ message: {{ layers: [], fetch_enabled: false }} }});
			}}
			return Promise.resolve({{
				message: {{
					type: "FeatureCollection",
					features: [{{
						type: "Feature",
						geometry: {{ type: "Point", coordinates: [4.9, 52.37] }},
						properties: {{ name: "LAZY-1", label: "Lazy Pin", camera: "CAM-1", vehicle: "VEH-1", vehicle_name: "Car" }},
					}}],
				}},
			}});
		}},
	}};
	const lazyCtx = vm.createContext({{
		frappe: lazyFrappe, L, window: {{ ...window, L }}, document, setTimeout, clearTimeout,
		__: (s, args) => Array.isArray(args) ? s.replace(/\\{{0\\}}/g, args[0]) : s,
		console, Promise, Set, Map, Number, Array, Math, encodeURIComponent,
	}});
	for (const file of [{json.dumps(camera_js)}, {json.dumps(motion_js)}, {json.dumps(boundary_js)}]) {{
		vm.runInContext(fs.readFileSync(file, "utf8"), lazyCtx, {{ filename: file }});
	}}
	// Define MapView AFTER *_list.js already executed (simulates Form -> Map lazy bundle load)
	class LazyMapView {{
		constructor(doctype) {{
			this.doctype = doctype;
			this.settings = lazyFrappe.listview_settings[doctype] || {{}};
			this.map_id = "lazy-map-" + doctype;
			this.map = null;
			this.data = [];
			this.$paging_area = {{ find: () => ({{ children: () => [], append() {{}} }}) }};
		}}
		get_filters_for_args() {{ return []; }}
		setup_view() {{ this.map = makeMap(); return Promise.resolve(); }}
		before_render() {{ this.settings.before_render && this.settings.before_render(); }}
		render() {{ lazyStockRenders.push(this.doctype); this.render_map_data([]); }}
		render_map_data(features) {{ lazyStockMapData.push({{ doctype: this.doctype, features }}); }}
	}}
	lazyFrappe.views.MapView = LazyMapView;
	for (const dt of ["Camera", "Motion Event", "Geo Boundary"]) {{
		const view = new LazyMapView(dt);
		await view.setup_view(); // ran BEFORE override installed and WITHOUT onload()!
		view.before_render();    // BaseList.refresh() line 556
		await view.render();     // BaseList.refresh() line 557
		assert.strictEqual(view.coords.features.length, 1, `lazy MapView failed for ${{dt}}`);
	}}
	assert.deepStrictEqual(lazyStockRenders, [], "none of the 3 DocTypes may fall back to stock render()");
	assert.strictEqual(lazyStockMapData.length, 1);
	assert.strictEqual(lazyStockMapData[0].features[0].properties.title, "LAZY-1");
}})().catch((err) => {{
	console.error(err);
	process.exit(1);
}});
"""
		proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
		self.assertEqual(
			proc.returncode, 0, f"Node v16 MapView harness failed:\n{proc.stderr}\n{proc.stdout}"
		)

	def test_parse_map_datetime_converts_to_site_time(self):
		from datetime import datetime

		fake_frappe = types.ModuleType("frappe")
		fake_frappe.whitelist = lambda *a, **kw: (lambda fn: fn)
		fake_frappe.ValidationError = ValueError
		fake_frappe._ = lambda msg, lang=None, context=None: msg
		fake_frappe.utils = types.SimpleNamespace(get_system_timezone=lambda: "Asia/Riyadh")

		def _throw(msg, exc=None):
			raise (exc or ValueError)(msg)

		fake_frappe.throw = _throw

		mod = _load_module_with_fake_frappe(APP_ROOT / "api/map.py", "cam_api_map_datetime_test", fake_frappe)
		self.assertEqual(
			mod._parse_map_datetime("2026-12-04T12:30:45Z"),
			datetime(2026, 12, 4, 15, 30, 45),
		)
		self.assertEqual(
			mod._parse_map_datetime("2026-12-04T14:30:45.987+02:00"),
			datetime(2026, 12, 4, 15, 30, 45),
		)
		self.assertEqual(
			mod._parse_map_datetime("2026-12-04", end_of_day=True),
			datetime(2026, 12, 4, 23, 59, 59),
		)
		with self.assertRaises(ValueError):
			mod._parse_map_datetime("not-a-date")
