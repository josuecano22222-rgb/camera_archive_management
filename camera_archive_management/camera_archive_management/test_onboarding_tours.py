"""Onboarding tours contract: standard Form Tours, step wiring, and navigation rules.

The setup checklist is a shipped deliverable, so its three layers are checked here the
same way the workspace test checks the workspace: against the JSON that a site imports,
not against a running browser.

* Layer 1 — the Module Onboarding: every navigation step is optional, at least one
  required step exists and it is data-driven, and a settings step is validated.
* Layer 2 — Form Tours on the two complex forms, each attached to a Create Entry step,
  each step pointing at a real, visible field of that DocType.
* Layer 2b — the map page UI tour: a route, an existing Page, and selectors that the
  page really renders.

Nothing here reaches the network, plays a video, or opens an external site: the app
stays local-first, so the tours may not either.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "camera_archive_management"
MODULE = "Camera Archive Management"
ONBOARDING_NAME = "Camera Archive Management Setup"
MAP_PAGE = "camera-archive-map"

# Fields whose control is never drawn in the form, so a tour step could not point at them.
NON_INPUT_FIELDTYPES = {"Section Break", "Column Break", "Tab Break", "HTML"}


def _json(path: Path) -> dict:
	return json.loads(path.read_text(encoding="utf-8"))


def _tours() -> dict[str, dict]:
	return {
		data["name"]: data for path in APP.glob("form_tour/*/*.json") if (data := _json(path)).get("name")
	}


def _steps() -> dict[str, dict]:
	return {
		data["name"]: data
		for path in APP.glob("onboarding_step/*/*.json")
		if (data := _json(path)).get("name")
	}


def _onboarding() -> dict:
	return _json(
		APP
		/ "module_onboarding"
		/ "camera_archive_management_setup"
		/ f"{ONBOARDING_NAME.lower().replace(' ', '_')}.json"
	)


def _doctypes() -> dict[str, dict]:
	return {
		data["name"]: data
		for path in APP.glob("doctype/*/*.json")
		if (data := _json(path)).get("doctype") == "DocType" and data.get("name")
	}


def _fields(doctype: str) -> dict[str, dict]:
	return {field["fieldname"]: field for field in _doctypes()[doctype].get("fields", [])}


def _form_tours() -> dict[str, dict]:
	return {name: tour for name, tour in _tours().items() if not tour.get("ui_tour")}


def _ui_tours() -> dict[str, dict]:
	return {name: tour for name, tour in _tours().items() if tour.get("ui_tour")}


def _descendant_tour_steps(tour: dict) -> list[dict]:
	return tour.get("steps") or []


def _every_tour_is_a_standard_record():
	tours = _tours()
	assert tours, "the app ships no Form Tour"
	for name, tour in tours.items():
		assert tour.get("doctype") == "Form Tour", name
		assert tour.get("is_standard") == 1, f"{name} must be a standard record imported on migrate"
		assert tour.get("module") == MODULE, name
		# Form Tour is named by its title (autoname field:title).
		assert tour.get("title") == name, f"{name} is named by its title, so the two must match"
		rows = _descendant_tour_steps(tour)
		assert rows, f"{name} has no steps"
		assert [row.get("idx") for row in rows] == list(range(1, len(rows) + 1)), name
		for row in rows:
			assert row.get("title"), name
			# The description is an HTML Editor field, so it is required and not markup-only.
			text = re.sub(r"<[^>]+>", "", row.get("description") or "").strip()
			assert text, f"{name}: a step has no description"
			assert row.get("doctype") == "Form Tour Step", name
			assert row.get("ui_tour") == tour.get("ui_tour", 0), (
				f"{name}: a step's ui_tour must match its tour's, or it is drawn by the wrong renderer"
			)


def _form_tour_steps_point_at_real_visible_fields():
	doctypes = _doctypes()
	for name, tour in _form_tours().items():
		doctype = tour.get("reference_doctype")
		assert doctype in doctypes, f"{name} targets unknown DocType {doctype!r}"
		fields = _fields(doctype)
		seen = set()
		for row in tour["steps"]:
			fieldname = row.get("fieldname")
			assert fieldname in fields, f"{name}: {doctype} has no field {fieldname!r}"
			field = fields[fieldname]
			assert not field.get("hidden"), (
				f"{name}: {doctype}.{fieldname} is hidden in the form, so the step can never be shown"
			)
			assert field.get("fieldtype") not in NON_INPUT_FIELDTYPES, (
				f"{name}: {doctype}.{fieldname} is a {field.get('fieldtype')} with no input control"
			)
			assert fieldname not in seen, f"{name}: {fieldname} appears in two steps"
			seen.add(fieldname)
			assert row.get("position"), f"{name}: {fieldname} has no popover position"


def _the_map_tour_is_a_page_route_with_rendered_selectors():
	tours = _ui_tours()
	assert len(tours) == 1, f"expected exactly one UI tour, found {sorted(tours)}"
	name, tour = next(iter(tours.items()))
	assert tour.get("view_name") == "Page" and tour.get("page_name") == MAP_PAGE, name
	assert json.loads(tour.get("page_route") or "[]") == [MAP_PAGE], (
		f"{name}: boot hands the router this route, so it must be the page's route"
	)
	pages = {
		data["name"]: data
		for path in APP.glob("page/*/*.json")
		if (data := _json(path)).get("doctype") == "Page"
	}
	assert MAP_PAGE in pages, f"{name} points at a page the app does not ship"
	assert pages[MAP_PAGE].get("roles"), "the tour's page must restrict who may open it"
	source = (APP / "page" / "camera_archive_map" / "camera_archive_map.js").read_text(encoding="utf-8")
	selectors = [row.get("element_selector") for row in tour["steps"]]
	assert all(selectors), f"{name}: every step needs an element selector"
	assert len(set(selectors)) == len(selectors), f"{name}: a selector is used twice"
	for selector in selectors:
		assert selector.startswith((".", "#")), f"{name}: {selector!r} is not a CSS selector"
		assert selector.lstrip(".#") in source, (
			f"{name}: {selector!r} does not occur in the map page, so the step would be skipped"
		)


def _every_form_tour_is_reachable_from_a_create_entry_step():
	steps = _steps()
	tours = _form_tours()
	wired = set()
	for step_name, step in steps.items():
		tour_name = step.get("form_tour")
		if not tour_name:
			continue
		assert tour_name in tours, f"{step_name} points at unknown Form Tour {tour_name!r}"
		tour = tours[tour_name]
		assert step.get("action") == "Create Entry", f"{step_name}: a tour starts from a Create Entry step"
		assert step.get("show_form_tour") == 1, f"{step_name} must set Show Form Tour"
		assert step.get("show_full_form") == 1, (
			f"{step_name}: the tour runs on the form, so the step must open the full form"
		)
		assert tour.get("reference_doctype") == step.get("reference_document"), (
			f"{step_name}: the tour coaches {tour.get('reference_doctype')}, the step creates "
			f"{step.get('reference_document')}"
		)
		wired.add(tour_name)
	assert wired == set(tours), (
		f"Form Tours nobody can start from the checklist: {sorted(set(tours) - wired)}"
	)


def _update_settings_steps_are_validated():
	doctypes = _doctypes()
	for step_name, step in _steps().items():
		if step.get("action") != "Update Settings":
			continue
		doctype = step.get("reference_document")
		assert doctype in doctypes, f"{step_name}: unknown settings DocType {doctype!r}"
		assert doctypes[doctype].get("issingle"), f"{step_name}: {doctype} is not a Single"
		assert step.get("validate_action") == 1, f"{step_name}: the saved value must be checked"
		assert step.get("field") in _fields(doctype), f"{step_name}: {doctype} has no {step.get('field')!r}"
		assert step.get("value_to_validate"), f"{step_name}: nothing to validate against"
		assert step.get("is_single") == 1, f"{step_name}: the user is sent to a Single's form"
		assert not step.get("path"), f"{step_name}: a settings step navigates by DocType, not by path"
		assert step.get("action_label"), f"{step_name}: the button needs a label"


def _navigation_is_optional_and_there_is_required_work():
	onboarding = _onboarding()
	steps = _steps()
	required = [row["step"] for row in onboarding["steps"] if not row.get("is_optional")]
	optional = [row["step"] for row in onboarding["steps"] if row.get("is_optional")]
	assert required, (
		"an onboarding whose every step is optional completes on its own and disappears; "
		"keep at least one required step"
	)
	for step_name in required:
		# A required step must be able to notice that the work was done by someone else,
		# otherwise it stays open forever on a site that already has the data.
		assert steps[step_name].get("action") == "Create Entry", (
			f"{step_name} is required but is not data-driven"
		)
	for step_name in optional:
		assert step_name in steps
	for step_name, step in steps.items():
		if step.get("action") == "Go to Page":
			row = next(row for row in onboarding["steps"] if row["step"] == step_name)
			assert row.get("is_optional"), f"{step_name} only opens a page but gates the checklist"


def _tours_stay_offline():
	for name, tour in _tours().items():
		assert not tour.get("video_url") and not tour.get("intro_video_url"), name
		for row in tour["steps"]:
			text = " ".join(
				str(row.get(key) or "") for key in ("title", "description", "ondemand_description")
			)
			assert not re.search(r"https?://|www\.", text, re.I), (
				f"{name}: a step links out to the internet; the app stays local-first"
			)
			assert not row.get("next_form_tour"), f"{name}: tours chained across pages are not used here"
	for step_name, step in _steps().items():
		assert step.get("action") != "Watch Video", f"{step_name}: videos are not shipped with the app"


PANEL_JS = ROOT / "public" / "js" / "camera_onboarding_panel.js"
PANEL_CSS = ROOT / "public" / "css" / "camera_onboarding_panel.css"


def _panel_js() -> str:
	return PANEL_JS.read_text(encoding="utf-8")


def _every_step_action_has_a_branch_in_the_panel():
	js = _panel_js()
	actions = {step.get("action") for step in _steps().values() if step.get("action")}
	missing = sorted(action for action in actions if f'step.action === "{action}"' not in js)
	assert missing == [], f"the panel would do nothing for {missing}"


def _the_panel_uses_the_records_not_a_store_of_its_own():
	js = _panel_js()
	# Progress is the server's reading of the work, and ticking goes through Frappe's own endpoint,
	# so the workspace block, the panel and the API cannot disagree.
	assert "frappe.desk.doctype.onboarding_step.onboarding_step.get_onboarding_steps" in js
	assert "frappe.desk.desktop.update_onboarding_step" in js
	# Nothing is invented: the panel reads a Module Onboarding, its steps and their Form Tours.
	assert 'frappe.model.with_doc(\n\t\t\t\t\t"Module Onboarding"' in js or '"Module Onboarding"' in js
	assert "Form Tour" in js or "form_tour" in js
	# A site-wide switch and the onboarding's own role list decide who sees it, as the block does.
	assert "enable_onboarding" in js
	assert "allow_roles" in js


def _the_panel_can_carry_another_project():
	js = _panel_js()
	assert "onboarding: null" in js, "the onboarding name must be a setting, not a constant"
	assert "routes: []" in js, "the routes must be a setting, not a constant"
	assert "window.cam_onboarding" in js
	assert 'onboarding: "Camera Archive Management Setup"' in js
	assert '"camera-archive-management"' in js


def _the_panel_is_on_the_workspace_route():
	js = _panel_js()
	assert 'routes: ["camera-archive-management"]' in js, "the panel names the route it belongs on"
	names = {_json(path)["name"] for path in APP.glob("workspace/*/*.json")}
	slugs = {name.lower().replace(" ", "-") for name in names}
	assert "camera-archive-management" in slugs, f"no workspace answers to that route: {sorted(slugs)}"


def _the_panel_starts_the_tour_its_step_names():
	js = _panel_js()
	assert "frm.tour" in js and "tour_name: step.form_tour" in js
	tours = _tours()
	for name, step in _steps().items():
		tour = step.get("form_tour")
		if not tour:
			continue
		assert tour in tours, f"{name} names a tour that is not shipped: {tour!r}"
		assert step.get("show_form_tour") == 1, f"{name} would open its form without its tour"


def _the_panel_is_readable_right_to_left():
	css = PANEL_CSS.read_text(encoding="utf-8")
	# Logical offsets and alignment put the card in the bottom-left corner in Arabic, where the
	# workspace itself is mirrored, instead of on top of the sidebar.
	assert "inset-inline-end" in css
	assert "inset-block-end" in css
	assert "text-align: start" in css


class OnboardingTourTests(unittest.TestCase):
	def test_every_tour_is_a_standard_record(self):
		_every_tour_is_a_standard_record()

	def test_form_tour_steps_point_at_real_visible_fields(self):
		_form_tour_steps_point_at_real_visible_fields()

	def test_map_tour_is_a_page_route_with_rendered_selectors(self):
		_the_map_tour_is_a_page_route_with_rendered_selectors()

	def test_every_form_tour_is_reachable_from_a_create_entry_step(self):
		_every_form_tour_is_reachable_from_a_create_entry_step()

	def test_update_settings_steps_are_validated(self):
		_update_settings_steps_are_validated()

	def test_navigation_is_optional_and_there_is_required_work(self):
		_navigation_is_optional_and_there_is_required_work()

	def test_the_panel_is_shipped_as_a_desk_asset(self):
		hooks = (ROOT / "hooks.py").read_text(encoding="utf-8")
		self.assertIn("js/camera_onboarding_panel.js", hooks)
		self.assertIn("css/camera_onboarding_panel.css", hooks)
		self.assertTrue(PANEL_JS.is_file(), "the panel script is missing")
		self.assertTrue(PANEL_CSS.is_file(), "the panel stylesheet is missing")

	def test_the_panel_has_a_branch_for_every_step_action(self):
		_every_step_action_has_a_branch_in_the_panel()

	def test_the_panel_uses_the_records_not_a_store_of_its_own(self):
		_the_panel_uses_the_records_not_a_store_of_its_own()

	def test_the_panel_can_carry_another_project(self):
		_the_panel_can_carry_another_project()

	def test_the_panel_is_on_the_workspace_route(self):
		_the_panel_is_on_the_workspace_route()

	def test_the_panel_starts_the_tour_its_step_names(self):
		_the_panel_starts_the_tour_its_step_names()

	def test_the_panel_is_readable_right_to_left(self):
		_the_panel_is_readable_right_to_left()

	def test_tours_stay_offline(self):
		_tours_stay_offline()


try:  # on a bench, also check what a site actually imported
	import frappe
	from frappe.tests import IntegrationTestCase
except Exception:  # pragma: no cover - plain python, no bench
	frappe = None


if frappe:

	class TestOnboardingToursOnASite(IntegrationTestCase):
		def setUp(self):
			self.addCleanup(frappe.set_user, "Administrator")
			frappe.set_user("Administrator")

		def test_tours_are_imported_as_standard_records(self):
			for name, tour in _tours().items():
				self.assertTrue(frappe.db.exists("Form Tour", name), f"{name} was not imported on migrate")
				stored = frappe.get_doc("Form Tour", name)
				self.assertEqual(stored.is_standard, 1)
				self.assertEqual(stored.module, MODULE)
				self.assertEqual(len(stored.steps), len(tour["steps"]))

		def test_the_map_tour_is_offered_to_the_desk_on_its_route(self):
			from frappe.desk.doctype.form_tour.form_tour import get_onboarding_ui_tours

			enabled = frappe.db.get_single_value("System Settings", "enable_onboarding")
			self.addCleanup(frappe.db.set_single_value, "System Settings", "enable_onboarding", enabled)
			frappe.db.set_single_value("System Settings", "enable_onboarding", 1)
			frappe.clear_cache()
			offered = {row[0]: row[1] for row in get_onboarding_ui_tours()}
			self.assertIn("Camera archive map tour", offered)
			self.assertEqual(offered["Camera archive map tour"], [MAP_PAGE])

		def test_the_settings_step_follows_the_active_dataset(self):
			# The step asks for a saved active dataset, so a site that already has one starts with
			# it done and a site without one does not. Both directions are read from the setting,
			# not from a click, which is why this test changes it and puts it back.
			step = frappe.get_doc("Onboarding Step", "Review geographic settings")
			self.assertEqual(step.action, "Update Settings")
			self.assertEqual(step.field, "active_dataset")
			active = frappe.db.get_single_value("CAM Geo Settings", "active_dataset")
			self.addCleanup(frappe.db.set_single_value, "CAM Geo Settings", "active_dataset", active)

			frappe.db.set_single_value("CAM Geo Settings", "active_dataset", None)
			self.assertFalse(
				frappe.get_doc("Onboarding Step", "Review geographic settings").is_work_done(),
				"without an active dataset the step must read as unfinished",
			)

			frappe.db.set_single_value("CAM Geo Settings", "active_dataset", "natural-earth-admin0-110m")
			self.assertTrue(
				frappe.get_doc("Onboarding Step", "Review geographic settings").is_work_done(),
				"a saved active dataset must finish the step",
			)

		def test_a_ticked_step_survives_a_reimport(self):
			# Standard records are re-imported on migrate. Frappe's import keeps the site's
			# is_complete/is_skipped flags for these two DocTypes; this pins that down, because
			# a migrate that reset them would reopen a finished checklist for everyone.
			from frappe.modules.import_file import import_file_by_path

			name = "Set vehicle classifications"
			path = (
				APP / "onboarding_step" / "set_vehicle_classifications" / "set_vehicle_classifications.json"
			)
			frappe.db.set_value("Onboarding Step", name, "is_complete", 1)
			self.addCleanup(frappe.db.set_value, "Onboarding Step", name, "is_complete", 0)
			import_file_by_path(str(path), force=True)
			self.assertEqual(frappe.db.get_value("Onboarding Step", name, "is_complete"), 1)

		def test_the_panel_gets_a_row_for_every_step(self):
			# What the panel draws is this call: one entry per step, in the onboarding's order, each
			# with the text and the action it needs. A step the panel cannot draw would be a step
			# nobody can start from the corner.
			from frappe.desk.doctype.onboarding_step.onboarding_step import get_onboarding_steps

			steps = frappe.get_doc("Module Onboarding", ONBOARDING_NAME).steps
			rows = get_onboarding_steps(steps)
			self.assertEqual(len(rows), len(steps))
			for row in rows:
				self.assertTrue(row.get("name"))
				self.assertTrue(row.get("title"))
				self.assertIn(
					row.get("action"),
					{
						"Create Entry",
						"Update Settings",
						"View Report",
						"Go to Page",
						"View Docs",
						"Show Form Tour",
						"Complete Onboarding",
					},
				)
				self.assertIn(row.get("is_complete"), (0, 1))
				self.assertIn(row.get("is_optional"), (0, 1))
				self.assertTrue(row.get("description"), row.get("name"))

		def test_the_step_files_do_not_carry_a_ticked_state(self):
			# Standard records are re-imported on every migrate, so the files must not ship a
			# completion flag: it would be written back over what a site really did.
			for step_name, step in _steps().items():
				self.assertEqual(step.get("is_complete") or 0, 0, step_name)
				self.assertEqual(step.get("is_skipped") or 0, 0, step_name)
