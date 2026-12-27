"""Framework bootstrap for a Frappe v15 backup restored into a v16 Bench."""


def sync_frappe_core() -> None:
	"""Sync only Frappe core before installing Siraj; never bypass Camera's migration guard."""
	import frappe
	from frappe.model.sync import sync_for

	previous_migrate = getattr(frappe.flags, "in_migrate", False)
	previous_patch = getattr(frappe.flags, "in_patch", False)
	frappe.flags.in_migrate = frappe.flags.in_patch = True
	try:
		frappe.clear_cache()
		sync_for("frappe")
	finally:
		frappe.flags.in_migrate = previous_migrate
		frappe.flags.in_patch = previous_patch
