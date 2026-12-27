"""Sidebar contract tests for the module's shipped Frappe v16 `Sidebar`.

Without a shipped sidebar, v16 computes one: the workspace, then the first fifteen
doctypes in creation order with a "N more not shown" row, then reports. That list
mixes daily records with setup and has no groups. The app now ships its own sidebar,
and these stdlib-only checks keep it complete, grouped, and importable on both
16.62.x (legacy `type` / `link_type` columns only) and later 16.x (which converts
those columns to `item_type` on import).
"""

from __future__ import annotations

import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT / "camera_archive_management"
MODULE = (ROOT / "modules.txt").read_text(encoding="utf-8").strip()
SIDEBAR_PATH = MODULE_DIR / "sidebar" / "camera_archive_management" / "camera_archive_management.json"
DOCK_PATH = ROOT / "dock" / "camera_archive_management" / "camera_archive_management.json"

# Every column Sidebar Item has on 16.62.2. A row that also set the newer `item_type` /
# `link_doctype` columns would not import on 16.62.2, so the file keeps to this set.
LEGACY_ITEM_COLUMNS = {
	"type",
	"label",
	"link_type",
	"link_to",
	"route",
	"icon",
	"child",
	"indent",
	"collapsible",
	"keep_closed",
	"url",
	"show_arrow",
	"filters",
	"route_options",
	"navigate_to_tab",
	"open_in_new_tab",
	"is_default_module",
	"hidden",
	"added",
	"key",
}

EXPECTED_LAYOUT = [
	("Link", "Home"),
	("Section Break", "Operations"),
	("Link", "Camera"),
	("Link", "Camera Account"),
	("Link", "Motion Event"),
	("Link", "CAM Vehicle"),
	("Link", "Camera Incident Case"),
]
SIRAJ_DOCTYPES = {"Admin Boundary", "Boundary Dataset", "Gazetteer Place", "Geo Settings", "Place"}


def _json(path: Path) -> dict:
	return json.loads(path.read_text(encoding="utf-8"))


def _named(kind: str, key: str = "name") -> dict[str, dict]:
	records = {}
	for path in (MODULE_DIR / kind).glob("*/*.json"):
		data = _json(path)
		if data.get(key):
			records[data[key]] = data
	return records


def _sidebar() -> dict:
	return _json(SIDEBAR_PATH)


def _links(sidebar: dict) -> list[dict]:
	return [row for row in sidebar["items"] if row["type"] == "Link"]


class SidebarContractTests(unittest.TestCase):
	def test_sidebar_is_the_modules_standard_sidebar(self):
		sidebar = _sidebar()
		self.assertEqual(sidebar["doctype"], "Sidebar")
		# The sidebar named after its module is the one that answers for it (`get_sidebar`).
		self.assertEqual(sidebar["name"], MODULE)
		self.assertEqual(sidebar["module"], MODULE)
		self.assertEqual(sidebar["app"], "camera_archive_management")
		self.assertEqual(sidebar["standard"], 1)
		self.assertTrue(sidebar.get("title"))
		self.assertTrue(sidebar.get("header_icon"))

	def test_layout_is_grouped_in_the_agreed_order(self):
		self.assertEqual([(row["type"], row["label"]) for row in _sidebar()["items"]], EXPECTED_LAYOUT)

	def test_rows_use_only_columns_every_v16_release_imports(self):
		for row in _sidebar()["items"]:
			self.assertLessEqual(set(row) - {"doctype", "name"}, LEGACY_ITEM_COLUMNS, row["label"])
			self.assertIn(row["type"], {"Link", "Section Break"})

	def test_every_link_resolves_to_a_shipped_record(self):
		doctypes = _named("doctype")
		doctypes["Country"] = {"name": "Country"}  # standard Frappe reference DocType
		targets = {
			"DocType": doctypes,
			"Report": _named("report"),
			"Page": _named("page"),
			"Workspace": _named("workspace"),
		}
		for row in _links(_sidebar()):
			self.assertIn(row["link_type"], targets, row["label"])
			self.assertIn(row["link_to"], targets[row["link_type"]], row["label"])

	def test_requested_camera_and_locality_records_are_in_their_domain_sidebars(self):
		main = _sidebar()
		settings = _json(MODULE_DIR / "sidebar" / "camera_archive_settings" / "camera_archive_settings.json")
		geographic = _json(
			MODULE_DIR / "sidebar" / "geographic_camera_management" / "geographic_camera_management.json"
		)
		dock_hub = _json(
			MODULE_DIR / "sidebar" / "camera_reference_catalogs" / "camera_reference_catalogs.json"
		)
		main_targets = {row.get("link_to") for row in _links(main)}
		settings_targets = {row.get("link_to") for row in _links(settings)}
		geographic_targets = {row.get("link_to") for row in _links(geographic)}
		hub_targets = {row.get("link_to") for row in _links(dock_hub)}
		self.assertIn("Camera Account", main_targets)
		self.assertIn("Camera Category", settings_targets)
		self.assertTrue({"Country", "CAM Governorate", "CAM City", "CAM Street"} <= geographic_targets)
		self.assertTrue(
			{"Camera Category", "Camera Account", "Country", "CAM Governorate", "CAM City", "CAM Street"}
			<= hub_targets
		)
		locality = next(row for row in geographic["items"] if row["label"] == "Locality Catalog")
		self.assertEqual(locality["type"], "Section Break")
		self.assertEqual(
			[
				(row["link_type"], row["link_to"])
				for row in _json(DOCK_PATH)["items"]
				if row["link_to"] == "Camera Reference Catalogs"
			],
			[("Sidebar", "Camera Reference Catalogs")],
		)

	def test_home_opens_the_module_workspace(self):
		first = _sidebar()["items"][0]
		self.assertEqual(
			(first["label"], first["link_type"], first["link_to"]), ("Home", "Workspace", MODULE)
		)

	def test_every_navigable_record_appears_exactly_once_and_no_child_tables(self):
		doctypes = _named("doctype")
		# The dedicated dock hub intentionally mirrors six direct links. Domain sidebars
		# remain canonical and unique; excluding the hub preserves one primary owner per target.
		hub_path = MODULE_DIR / "sidebar" / "camera_reference_catalogs" / "camera_reference_catalogs.json"
		all_links = []
		for path in sorted((MODULE_DIR / "sidebar").glob("*/*.json")):
			if path != hub_path:
				all_links.extend(_links(_json(path)))
		keys = [(row["link_type"], row["link_to"]) for row in all_links]
		self.assertEqual(len(keys), len(set(keys)), "duplicate canonical sidebar links")

		linked_doctypes = {to for kind, to in keys if kind == "DocType"}
		tables = {name for name, meta in doctypes.items() if meta.get("istable")}
		self.assertFalse(linked_doctypes & tables, "child tables have no list view of their own")
		self.assertIn("Country", linked_doctypes, "the standard Country catalog should be navigable")
		self.assertEqual(linked_doctypes - {"Country"} - SIRAJ_DOCTYPES, set(doctypes) - tables)
		self.assertTrue(SIRAJ_DOCTYPES <= linked_doctypes)
		self.assertEqual({to for kind, to in keys if kind == "Report"}, set(_named("report")))
		# The reference-catalogs and settings Pages are surfaced by their dedicated dock-linked
		# Sidebar shells rather than duplicated in the canonical module sidebar.
		page_links = {to for kind, to in keys if kind == "Page"}
		self.assertEqual(page_links, set(_named("page")) - {"camera-reference-catalogs", "camera-archive-settings"})

	def test_sections_nest_their_links_one_level_deep(self):
		items = _sidebar()["items"]
		in_section = False
		for index, row in enumerate(items):
			if row["type"] == "Section Break":
				self.assertEqual(row["indent"], 1, row["label"])
				self.assertEqual(row["child"], 0, row["label"])
				self.assertTrue(row.get("icon"), row["label"])
				following = items[index + 1] if index + 1 < len(items) else {}
				self.assertEqual(following.get("child"), 1, f"{row['label']} is empty")
				in_section = True
			elif row["child"]:
				self.assertTrue(in_section, f"{row['label']} is nested outside a section")
			else:
				# A top-level link closes the section before it.
				in_section = False
				self.assertTrue(row.get("icon"), row["label"])

	def test_no_sections_or_links_are_duplicated_across_sidebars(self):
		"""Each dock section owns its own sidebar; no section or link is duplicated across sidebars."""
		seen_sections = {}
		seen_links = {}
		hub_path = MODULE_DIR / "sidebar" / "camera_reference_catalogs" / "camera_reference_catalogs.json"
		for path in sorted((MODULE_DIR / "sidebar").glob("*/*.json")):
			data = _json(path)
			for row in data["items"]:
				if row["type"] == "Section Break":
					label = row["label"]
					self.assertNotIn(label, seen_sections, f"section {label!r} duplicated across sidebars")
					seen_sections[label] = path.name
				elif row["type"] == "Link" and path != hub_path:
					key = (row.get("link_type"), row.get("link_to"))
					self.assertNotIn(key, seen_links, f"canonical link {key!r} duplicated across sidebars")
					seen_links[key] = path.name
		self.assertEqual(
			{row["link_to"] for row in _links(_json(hub_path))},
			{"Camera Category", "Camera Account", "Country", "CAM Governorate", "CAM City", "CAM Street"},
		)

	def test_every_label_has_an_arabic_translation(self):
		with open(ROOT / "translations" / "ar.csv", encoding="utf-8") as handle:
			arabic = {row[0]: row[1] for row in csv.reader(handle) if len(row) > 1}
		missing = []
		for path in sorted((MODULE_DIR / "sidebar").glob("*/*.json")):
			for row in _json(path)["items"]:
				label = row.get("label", "")
				if label and not arabic.get(label, "").strip():
					missing.append(label)
		self.assertEqual(sorted(set(missing)), [])

	def test_dock_entry_opens_this_sidebar(self):
		dock = _json(DOCK_PATH)
		linked_sidebars = [(row["link_type"], row["link_to"]) for row in dock["items"]]
		# The primary sidebar is always docked; extra sidebars (if any) are also docked.
		self.assertIn(("Sidebar", MODULE), linked_sidebars)

	def test_all_shipped_sidebars_are_structurally_valid(self):
		sidebar_paths = sorted((MODULE_DIR / "sidebar").glob("*/*.json"))
		self.assertGreaterEqual(len(sidebar_paths), 1)
		doctypes = _named("doctype")
		doctypes["Country"] = {"name": "Country"}  # standard Frappe reference DocType
		doctypes.update({name: {"name": name} for name in SIRAJ_DOCTYPES})  # required Siraj dependency
		tables = {name for name, meta in doctypes.items() if meta.get("istable")}
		targets = {
			"DocType": doctypes,
			"Report": _named("report"),
			"Page": _named("page"),
			"Workspace": _named("workspace"),
		}
		for path in sidebar_paths:
			sidebar = _json(path)
			with self.subTest(sidebar=path.parent.name):
				self.assertEqual(sidebar["doctype"], "Sidebar")
				self.assertEqual(sidebar["standard"], 1)
				self.assertEqual(sidebar["app"], "camera_archive_management")
				self.assertEqual(sidebar["module"], MODULE)
				self.assertTrue(sidebar.get("header_icon"))
				# rows use only columns every v16 release imports
				for row in sidebar["items"]:
					self.assertLessEqual(set(row) - {"doctype", "name"}, LEGACY_ITEM_COLUMNS, row["label"])
					self.assertIn(row["type"], {"Link", "Section Break"})
				# every link resolves to a shipped record
				links = [row for row in sidebar["items"] if row["type"] == "Link"]
				for row in links:
					self.assertIn(row["link_type"], targets, row["label"])
					self.assertIn(row["link_to"], targets[row["link_type"]], row["label"])
				# The module-named (home) sidebar opens the home workspace; domain sidebars navigate directly.
				first = sidebar["items"][0]
				if sidebar["name"] == MODULE:
					self.assertEqual((first["label"], first["link_type"]), ("Home", "Workspace"))
					self.assertIn(first["link_to"], targets["Workspace"])
				else:
					self.assertIn(first["type"], {"Link", "Section Break"})
				# unique links, no child tables
				keys = [(row["link_type"], row["link_to"]) for row in links]
				self.assertEqual(len(keys), len(set(keys)), "duplicate sidebar links")
				linked_doctypes = {to for kind, to in keys if kind == "DocType"}
				self.assertFalse(linked_doctypes & tables, "child tables have no list view of their own")
				# sections nest correctly
				items = sidebar["items"]
				in_section = False
				for index, row in enumerate(items):
					if row["type"] == "Section Break":
						self.assertEqual(row["indent"], 1, row["label"])
						self.assertEqual(row["child"], 0, row["label"])
						self.assertTrue(row.get("icon"), row["label"])
						following = items[index + 1] if index + 1 < len(items) else {}
						self.assertEqual(following.get("child"), 1, f"{row['label']} is empty")
						in_section = True
					elif row["child"]:
						self.assertTrue(in_section, f"{row['label']} is nested outside a section")
					else:
						in_section = False
						self.assertTrue(row.get("icon"), row["label"])


if __name__ == "__main__":
	unittest.main()
