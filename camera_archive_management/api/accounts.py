from __future__ import annotations

import frappe
from frappe import _

from camera_archive_management.utils.database import same_text, stored_choice, stored_name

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
	"street",
	"address",
	"latitude",
	"longitude",
	"primary_image",
]


def _clean_filter(value, label: str) -> str | None:
	if value in (None, ""):
		return None
	if not isinstance(value, str) or len(value) > 140:
		frappe.throw(_("{0} filter is invalid.").format(label), frappe.ValidationError)
	return value.strip() or None


def _place_names(doctype: str, title_field: str, value: str, parent_filter: dict | None = None) -> list[str]:
	"""Accept either the Link document name or its human-facing title in API filters."""
	name = stored_name(doctype, value)
	if frappe.db.exists(doctype, name):
		return [name]
	same_title = same_text(frappe.qb.DocType(doctype)[title_field], value)
	return frappe.get_list(doctype, filters=[parent_filter or {}, same_title], pluck="name", limit=0)


def _replace_link_titles(rows: list[dict], fieldname: str, doctype: str, title_field: str) -> None:
	names = sorted({row.get(fieldname) for row in rows if row.get(fieldname)})
	if not names:
		return
	titles = frappe.get_list(
		doctype,
		filters={"name": ["in", names]},
		fields=["name", title_field],
		limit=0,
	)
	by_name = {row.name: row.get(title_field) for row in titles}
	for row in rows:
		if row.get(fieldname):
			row[fieldname] = by_name.get(row[fieldname], row[fieldname])


@frappe.whitelist(methods=["GET", "POST"])
def get_account_cameras(
	account: str,
	category: str | None = None,
	country: str | None = None,
	province: str | None = None,
	city: str | None = None,
	street: str | None = None,
	status: str | None = None,
	priority: str | None = None,
	type: str | None = None,
	query: str | None = None,
) -> list[dict]:
	"""Return safe overview fields for an account's independent Camera records."""
	if not isinstance(account, str) or not account or len(account) > 140:
		frappe.throw(_("A valid Camera Account is required."), frappe.ValidationError)
	account = stored_name("Camera Account", account)
	if not frappe.has_permission("Camera Account", "read", account):
		frappe.throw(_("You do not have permission to view this Camera Account."), frappe.PermissionError)
	if not frappe.has_permission("Camera", "read"):
		frappe.throw(_("You do not have permission to view cameras."), frappe.PermissionError)
	if not frappe.db.exists("Camera Account", account):
		frappe.throw(_("Camera Account does not exist."), frappe.DoesNotExistError)

	filters = {"account": account}
	category = _clean_filter(category, "category")
	country = _clean_filter(country, "country")
	province = _clean_filter(province, "province")
	city = _clean_filter(city, "city")
	street = _clean_filter(street, "street")
	status = _clean_filter(status, "status")
	priority = _clean_filter(priority, "priority")
	type = _clean_filter(type, "type")
	query = _clean_filter(query, "Search")
	country = stored_name("Country", country)
	for value, fieldname in (
		(stored_name("Camera Category", category), "camera_category"),
		(country, "country"),
		(stored_choice("Camera", "status", status), "status"),
		(stored_choice("Camera", "importance", priority), "importance"),
		(stored_name("Camera Type", type), "camera_type"),
	):
		if value:
			filters[fieldname] = value

	# A place that does not exist has no cameras. As a filter, an empty list would find those without one.
	governorate_names = None
	if province:
		governorate_parent = {"country": country} if country else None
		governorate_names = _place_names("CAM Governorate", "governorate_name", province, governorate_parent)
		if not governorate_names:
			return []
		filters["province"] = ["in", governorate_names]
	city_names = None
	if city:
		if governorate_names:
			city_parent = {"governorate": ["in", governorate_names]}
		else:
			city_parent = {"country": country} if country else None
		city_names = _place_names("CAM City", "city_name", city, city_parent)
		if not city_names:
			return []
		filters["city"] = ["in", city_names]
	if street:
		if city_names:
			street_parent = {"city": ["in", city_names]}
		elif governorate_names:
			street_parent = {"governorate": ["in", governorate_names]}
		else:
			street_parent = {"country": country} if country else None
		street_names = _place_names("CAM Street", "street_name", street, street_parent)
		if not street_names:
			return []
		filters["street"] = ["in", street_names]

	fields = list(_CAMERA_FIELDS)
	if query:
		fields.append("serial_number")
	rows = frappe.get_list(
		"Camera",
		filters=filters,
		fields=fields,
		order_by="camera_name asc, name asc",
		limit=0,
	)
	_replace_link_titles(rows, "province", "CAM Governorate", "governorate_name")
	_replace_link_titles(rows, "city", "CAM City", "city_name")
	_replace_link_titles(rows, "street", "CAM Street", "street_name")
	if query:
		needle = query.casefold()
		rows = [
			row
			for row in rows
			if any(
				needle in str(row.get(field) or "").casefold()
				for field in (
					"camera_name",
					"serial_number",
					"country",
					"province",
					"city",
					"street",
					"address",
				)
			)
		]
		for row in rows:
			row.pop("serial_number", None)
	return rows
