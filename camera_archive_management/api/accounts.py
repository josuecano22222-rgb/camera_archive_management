from __future__ import annotations

import frappe
from frappe import _


_CAMERA_FIELDS = [
	"name",
	"camera_name",
	"account",
	"camera_category",
	"camera_type",
	"configuration_type",
	"status",
	"importance",
	"country",
	"province",
	"city",
	"address",
	"latitude",
	"longitude",
	"primary_image",
]
_FILTER_FIELDS = {
	"category": "camera_category",
	"country": "country",
	"province": "province",
	"city": "city",
	"status": "status",
	"priority": "importance",
	"type": "camera_type",
}


def _clean_filter(value, label: str) -> str | None:
	if value in (None, ""):
		return None
	if not isinstance(value, str) or len(value) > 140:
		frappe.throw(_("{0} filter is invalid.").format(label), frappe.ValidationError)
	return value.strip() or None


@frappe.whitelist(methods=["GET", "POST"])
def get_account_cameras(
	account: str,
	category: str | None = None,
	country: str | None = None,
	province: str | None = None,
	city: str | None = None,
	status: str | None = None,
	priority: str | None = None,
	type: str | None = None,
	query: str | None = None,
) -> list[dict]:
	"""Return only safe overview fields for independent Camera records owned by one account."""
	if not isinstance(account, str) or not account or len(account) > 140:
		frappe.throw(_("A valid Camera Account is required."), frappe.ValidationError)
	if not frappe.has_permission("Camera Account", "read", account):
		frappe.throw(_("You do not have permission to view this Camera Account."), frappe.PermissionError)
	if not frappe.has_permission("Camera", "read"):
		frappe.throw(_("You do not have permission to view cameras."), frappe.PermissionError)
	if not frappe.db.exists("Camera Account", account):
		frappe.throw(_("Camera Account does not exist."), frappe.DoesNotExistError)

	filters = {"account": account}
	for argument, fieldname in _FILTER_FIELDS.items():
		value = _clean_filter(locals()[argument], argument)
		if value:
			filters[fieldname] = value
	query = _clean_filter(query, "Search")
	or_filters = None
	if query:
		pattern = f"%{query}%"
		or_filters = [("camera_name", "like", pattern), ("serial_number", "like", pattern)]
		or_filters.extend((field, "like", pattern) for field in ("country", "province", "city", "address"))

	return frappe.get_list(
		"Camera",
		filters=filters,
		or_filters=or_filters,
		fields=_CAMERA_FIELDS,
		order_by="camera_name asc, name asc",
		limit=0,
	)
