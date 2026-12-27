"""Reference link search: canonical and translated seeded names, never arbitrary labels."""

from __future__ import annotations

import frappe
from frappe.query_builder import Case
from frappe.utils import cint

from camera_archive_management.utils.database import is_postgres, same_text
from camera_archive_management.utils.localization import VALUES, reference_type

REFERENCE_FIELDS = {"Camera Type": "camera_type", "Vehicle Type": "vehicle_type"}


@frappe.whitelist(methods=["GET", "POST"])
def search_reference(
	doctype: str,
	txt: str = "",
	searchfield: str = "name",
	start: int = 0,
	page_length: int = 10,
	filters: str | dict | list | None = None,
	**kwargs,
):
	"""Keep Frappe's permissions and filters while matching seeded names in either language."""
	if doctype not in REFERENCE_FIELDS:
		return []
	if isinstance(filters, str):
		filters = frappe.parse_json(filters)
	text = (txt or "").strip()
	known = [
		value
		for value in sorted(VALUES[REFERENCE_FIELDS[doctype]])
		if text and text.casefold() in reference_type(doctype, value).casefold()
	]
	or_filters = []
	if text:
		for field in ("name", "type_name"):
			or_filters.append([doctype, field, "ilike" if is_postgres() else "like", f"%{text}%"])
		if known:
			or_filters.append([doctype, "name", "in", known])
	fields = ["name", "type_name"]
	if searchfield and searchfield not in fields and searchfield in {"description", "is_active"}:
		fields.append(searchfield)
	ignore_user_permissions = False
	if (
		cint(kwargs.get("ignore_user_permissions"))
		and kwargs.get("reference_doctype")
		and kwargs.get("link_fieldname")
	):
		from frappe.desk.search import validate_ignore_user_permissions

		ignore_user_permissions = validate_ignore_user_permissions(
			kwargs["reference_doctype"], kwargs["link_fieldname"], doctype
		)
	query = frappe.get_list(
		doctype,
		filters=filters or {},
		or_filters=or_filters,
		fields=fields,
		order_by=None if text else "idx desc, creation desc, name asc",
		offset=max(0, cint(start)),
		limit=max(1, cint(page_length) or 10),
		as_list=not cint(kwargs.get("as_dict")),
		ignore_user_permissions=bool(ignore_user_permissions),
		reference_doctype=kwargs.get("reference_doctype"),
		run=not bool(text),
	)
	if not text:
		return query
	table = frappe.qb.DocType(doctype)
	exact = [value for value in known if reference_type(doctype, value).casefold() == text.casefold()]
	prefix = [
		value for value in known if reference_type(doctype, value).casefold().startswith(text.casefold())
	]
	rank = Case().when(same_text(table.name, text), 0)
	if exact:
		rank = rank.when(table.name.isin(exact), 1)
	if prefix:
		rank = rank.when(table.name.isin(prefix), 2)
	query = query.orderby(rank.else_(3)).orderby(table.name)
	return query.run(as_dict=bool(cint(kwargs.get("as_dict"))))
