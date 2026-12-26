from __future__ import annotations

import json
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase

APP = "camera_archive_management"
MODULE = "Camera Archive Management"
SIDEBAR_PATH = (
	Path(__file__).parent / "sidebar" / "camera_archive_management" / "camera_archive_management.json"
)


def _shipped_items() -> list[dict]:
	return json.loads(SIDEBAR_PATH.read_text(encoding="utf-8"))["items"]


def _labels(resolved) -> list[str]:
	return [item["label"] for item in resolved.items]


class TestShippedSidebar(IntegrationTestCase):
	"""install/migrate imports the shipped sidebar, and the desk resolves it per user and language."""

	def setUp(self):
		original_user, original_lang = frappe.session.user, frappe.local.lang
		self.addCleanup(setattr, frappe.local, "lang", original_lang)
		self.addCleanup(frappe.set_user, original_user)
		frappe.set_user("Administrator")
		frappe.local.lang = "en"

	def _resolve(self, user: str, sidebar: str = MODULE):
		from frappe.desk.doctype.sidebar.sidebar import clear_computed_base_cache, resolve_sidebar

		clear_computed_base_cache(MODULE)
		return resolve_sidebar(sidebar, user)

	def test_sidebar_is_imported_as_the_modules_standard_sidebar(self):
		from frappe.desk.doctype.sidebar.sidebar import get_sidebar

		doc = get_sidebar(MODULE)
		self.assertIsNotNone(doc, "migrate did not import the shipped sidebar")
		self.assertEqual((doc.name, doc.app, doc.standard), (MODULE, APP, 1))
		self.assertEqual(
			[(row.type, row.label, row.link_to) for row in doc.items],
			[(row["type"], row["label"], row.get("link_to")) for row in _shipped_items()],
		)

	def test_reference_catalog_sidebar_is_imported_with_all_six_direct_links(self):
		doc = frappe.get_doc("Sidebar", "Camera Reference Catalogs")
		self.assertEqual((doc.app, doc.module, doc.standard), (APP, MODULE, 1))
		links = {row.link_to for row in doc.items if row.type == "Link" and row.link_type == "DocType"}
		self.assertEqual(
			links,
			{"Camera Category", "Camera Account", "Country", "CAM Governorate", "CAM City", "CAM Street"},
		)

	def test_reference_catalog_sidebar_route_has_a_permitted_desk_page(self):
		page = frappe.get_doc("Page", "camera-reference-catalogs")
		self.assertEqual(
			(page.page_name, page.module, page.standard), ("camera-reference-catalogs", MODULE, "Yes")
		)
		self.assertEqual(
			{row.role for row in page.roles},
			{
				"CAM Viewer",
				"CAM Operator",
				"CAM Analyst",
				"CAM Archive Manager",
				"CAM Geo Administrator",
				"System Manager",
			},
		)

	def test_icons_exist_in_the_framework_sprite(self):
		sprite = Path(frappe.get_app_path("frappe", "public", "icons", "lucide", "icons.svg")).read_text(
			encoding="utf-8"
		)
		icons = {row["icon"] for row in _shipped_items() if row.get("icon")}
		icons.add(frappe.db.get_value("Sidebar", MODULE, "header_icon"))
		missing = sorted(icon for icon in icons if f'id="icon-{icon}"' not in sprite)
		self.assertEqual(missing, [])

	def test_administrator_sees_the_whole_sidebar_in_order(self):
		resolved = self._resolve("Administrator")
		self.assertIsNotNone(resolved)
		self.assertEqual(_labels(resolved), [row["label"] for row in _shipped_items()])
		self.assertEqual(resolved.items[0]["link_type"], "Workspace")

	def test_labels_are_translated_for_arabic_users(self):
		frappe.local.lang = "ar"
		labels = _labels(self._resolve("Administrator"))
		self.assertIn("الرئيسية", labels)
		self.assertIn("العمليات", labels)
		self.assertIn("حساب الكاميرا", labels)
		self.assertNotIn("Camera Account", labels)

	def test_items_are_filtered_by_the_users_permissions(self):
		email = f"cam-sidebar-viewer-{frappe.generate_hash(length=8)}@example.invalid"
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Sidebar Viewer",
				"send_welcome_email": 0,
				"user_type": "System User",
				"roles": [{"role": "CAM Viewer"}],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", user.name, force=True, ignore_permissions=True)

		# The desk resolves a sidebar for the session user, and the item check reads the session
		# (`frappe.desk.utils.is_item_allowed` passes everything for a session Administrator), so
		# the viewer has to be the session user here, as it is on a real boot.
		frappe.set_user(email)
		labels = _labels(self._resolve(email))
		for visible in (
			"Home",
			"Operations",
			"Camera",
			"Camera Account",
			"Motion Event",
			"CAM Vehicle",
		):
			self.assertIn(visible, labels)
		self.assertIn("Camera Type", _labels(self._resolve(email, "Camera Archive Settings")))
		# CAM Viewer has no permission on the settings, so their sidebar must not offer them.
		geography = _labels(self._resolve(email, "Geographic Camera Management"))
		self.assertIn("Country", geography)
		self.assertIn("CAM City", geography)
		self.assertNotIn("Geo Dataset", geography)
		self.assertNotIn("Siraj Boundary Dataset", geography)
		self.assertNotIn("CAM Geo Settings", geography)
