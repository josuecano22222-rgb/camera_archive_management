"""Indexes and unique keys that MariaDB and PostgreSQL need in a different way."""

from __future__ import annotations

import frappe
from frappe.query_builder.functions import Count, Min

from camera_archive_management.utils.database import folded, is_postgres, unique_text_fields

MODULE = "Camera Archive Management"


def ensure_postgres_indexes() -> None:
	"""Create the indexes that a PostgreSQL site lacks. Runs after installing and migrating.

	Frappe v16 names an index after its field. PostgreSQL knows such a name only once per site, so the
	index is silently left out when another table has one for a field of the same name. Frappe also
	indexes the parent of child rows and the creation time on MariaDB only.
	"""
	if not is_postgres():
		return
	for doctype in frappe.get_all("DocType", {"module": MODULE, "issingle": 0, "custom": 0}, pluck="name"):
		meta = frappe.get_meta(doctype)
		for field in meta.get("fields", {"search_index": 1}):
			_ensure_index(doctype, field.fieldname)
		_ensure_index(doctype, "parent" if meta.istable else "creation")
		for field in unique_text_fields(meta):
			_ensure_text_index(doctype, field.fieldname)
		if not (meta.autoname or meta.istable):
			# A City, Governorate or Street is called like the place itself.
			_ensure_text_index(doctype, "name")


def _ensure_index(doctype: str, column: str) -> None:
	name = _index_name(doctype, [column], "index")
	if not frappe.db.has_index(f"tab{doctype}", column) and not frappe.db.has_index(f"tab{doctype}", name):
		frappe.db.add_index(doctype, [column], index_name=name)


def _ensure_text_index(doctype: str, column: str) -> None:
	"""Index a text without case and accents, so that ``find_same`` need not read the whole table.

	The record's name in the index makes every entry different, so this index refuses nothing. That is
	left to ``refuse_same_text``, because "Unique" can be taken off a field in Customize Form. It has to
	be a unique index all the same: see ``_index_name`` for what Frappe does with other ones.
	"""
	_create_unique_index(doctype, [column, "name"], "folded", [folded(_column(doctype, column)), "name"])


def _create_unique_index(doctype: str, columns: list[str], kind: str, terms: list) -> None:
	name = _index_name(doctype, columns, kind)
	if not frappe.db.has_index(f"tab{doctype}", name):
		definition = ", ".join(
			f'"{term}"' if isinstance(term, str) else term.get_sql(quote_char='"') for term in terms
		)
		frappe.db.sql_ddl(f'CREATE UNIQUE INDEX "{name}" ON "tab{doctype}" ({definition})')


def _index_name(doctype: str, columns: list[str], kind: str) -> str:
	"""Return a name in the style of PostgreSQL, which starts with the name of the table.

	Frappe takes a field for indexed when its name occurs anywhere in the definition of an index that is
	not unique. If the DocType has no index on that field, Frappe drops the index called like the field,
	of whatever table. The name "camera_nearby_camera_parent" would do so to an index "camera".
	"""
	return "_".join([f"tab{doctype}", *columns, kind])


def _column(doctype: str, column: str):
	return frappe.qb.DocType(doctype)[column]


def same_codes(doctype: str, scope: str, code: str) -> list[frappe._dict]:
	"""Return up to ten codes that exist more than once within the same ``scope``."""
	scope_column, code_column = _column(doctype, scope), _column(doctype, code)
	terms = (scope_column, folded(code_column) if is_postgres() else code_column)
	return (
		frappe.qb.from_(doctype)
		.select(scope_column, Min(code_column).as_(code), Count("*").as_("row_count"))
		.where(code_column.isnotnull())
		.groupby(*terms)
		.having(Count("*") > 1)
		.orderby(*terms)
		.limit(10)
		.run(as_dict=True)
	)


def add_unique_code(doctype: str, scope: str, code: str, constraint_name: str) -> None:
	"""Let the database refuse a second record with the same code in the same ``scope``."""
	if not is_postgres():
		frappe.db.add_unique(doctype, [scope, code], constraint_name=constraint_name)
		return
	# Frappe recognizes the error of a unique key by "_key" in its name.
	_create_unique_index(doctype, [scope, code], "folded_key", [scope, folded(_column(doctype, code))])
	# An earlier version made this one, which tells "nl" from "NL".
	frappe.db.sql_ddl(f'ALTER TABLE "tab{doctype}" DROP CONSTRAINT IF EXISTS "{constraint_name}"')
