"""What MariaDB and PostgreSQL do differently, in one place.

Frappe's database functions and query builder work on both, so the rest of the app uses those and
never asks which database it runs on. The rules and the reasons are in docs/databases.md.

The main difference is how text is compared. MariaDB takes "Gate 1", "GATE 1" and "Gäte 1" for the
same text in every filter and unique key. PostgreSQL takes them for three.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from functools import wraps
from urllib.parse import unquote

import frappe
from frappe import _
from frappe.model import numeric_fieldtypes
from frappe.model.naming import NamingSeries
from frappe.query_builder import Case
from frappe.query_builder.functions import Cast
from pypika.terms import Criterion, Function, LiteralValue, Term

# A decimal number as the app's coordinate check accepts it. More digits before the point cannot be a
# coordinate, and would not fit. A higher limit makes PostgreSQL slow, and so do groups without "?:".
_NUMBER = r"^[-+]?(?:[0-9]{1,9}(?:\.[0-9]*)?|\.[0-9]+)$"

# MariaDB's utf8mb4_unicode_ci ignores these characters: accents, Hebrew points, Arabic vowel signs and
# invisible characters. An alef with hamza or madda stays another letter than a plain one, so those marks
# are left out. An accent on a Cyrillic letter makes another letter of it, except on the letter Ie.
_IGNORED = (
	"[\u0483-\u0487\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7\u0610-\u061a\u064b-\u0652"
	"\u0656-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7\u06e8\u06ea-\u06ed\u200b-\u200f\u202a-\u202e"
	"\u2060-\u2064\ufeff]|(?<![\u0400-\u0414\u0416-\u0434\u0436-\u052f])[\u0300-\u036f]"
)
_LETTERS = ("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹ς", "01234567890123456789σ")  # noqa: RUF001

SERIALIZATION_FAILURE = "40001"
DEADLOCK_DETECTED = "40P01"

# These DocTypes take their name from a shared Frappe naming-series row.
_SERIES = {
	"Motion Event": "MOT-.#####",
	"CAM Vehicle": "CAM-VEH-.####",
	"Camera": "CAM-.####",
	"Camera Incident Case": "CASE-.YYYY.-.####",
}
_NUMBERED_METHODS = {
	"import_camera_bundle": "Camera",
	"import_cameras": "Camera",
	"import_events": "Motion Event",
	"create_sequence": "Motion Event",
}


def is_postgres() -> bool:
	return frappe.db.db_type == "postgres"


def number(column: Term) -> Term:
	"""Return a text column as a number, or NULL when it does not hold one.

	``CAST`` alone reads an empty text as 0 on MariaDB, and stops the whole query on PostgreSQL.
	"""
	# Both have REGEXP_INSTR, but PostgreSQL answers twice as fast when it need not find the position.
	is_number = (
		Function("REGEXP_LIKE", column, _NUMBER)
		if is_postgres()
		else Function("REGEXP_INSTR", column, _NUMBER) == 1
	)
	return Case().when(is_number, Cast(column, "DECIMAL(65,30)"))


def fold(text: str) -> str:
	"""Return what MariaDB compares of a text: without case, accents and spaces at the end."""
	text = re.sub(_IGNORED, "", unicodedata.normalize("NFKD", text)).lower()
	text = text.translate(str.maketrans(*_LETTERS))
	return text.replace("ß", "ss").replace("œ", "oe").rstrip(" ")


def folded(text: Term | str) -> Term:
	"""Return the expression that does the same as :func:`fold` in PostgreSQL.

	A unique index on this expression replaces MariaDB's unique key, see ``setup/database.py``. A
	changed expression needs new indexes.
	"""
	text = Function("normalize", text, LiteralValue("NFKD"))
	text = Function("lower", Function("regexp_replace", text, _IGNORED, "", "g"))
	text = Function("replace", Function("translate", text, *_LETTERS), "ß", "ss")
	return Function("rtrim", Function("replace", text, "œ", "oe"))


def same_text(column: Term, value: str) -> Criterion:
	"""Compare as MariaDB does. PostgreSQL finds the rows by an index only where one was made for it."""
	# An API client can send a number for a text.
	return folded(column) == folded(str(value)) if is_postgres() else column == value


def contains_text(column: Term, value: str) -> Criterion:
	return folded(column).like(f"%{fold(value)}%") if is_postgres() else column.like(f"%{value}%")


def find_same(
	doctype: str, texts: dict[str, str], scope: dict | None = None, *, other_than: str | None = None
) -> str | None:
	"""Return the name of a record with these texts, whatever their case and accents.

	``scope`` holds the fields that must be exactly equal, such as the parent of a place.
	"""
	table = frappe.qb.DocType(doctype)
	conditions = [same_text(table[fieldname], text) for fieldname, text in texts.items()]
	conditions += [table[fieldname] == value for fieldname, value in (scope or {}).items()]
	if other_than:
		conditions.append(table.name != other_than)
	rows = frappe.qb.from_(table).select(table.name).where(Criterion.all(conditions)).limit(1).run()
	return rows[0][0] if rows else None


def stored_name(doctype: str, name: str | None) -> str | None:
	"""Return a record's name as it is stored, so that a filter finds the record in any spelling."""
	if not name or not isinstance(name, str):
		return name
	if doctype in {"Camera Type", "Vehicle Type"}:
		from camera_archive_management.utils.localization import reference_name

		canonical = reference_name(doctype, name)
		if canonical != name and not frappe.db.exists(doctype, name):
			name = canonical
	if not is_postgres() or frappe.db.exists(doctype, name):
		return name
	return find_same(doctype, {"name": name}) or name


def stored_choice(doctype: str, fieldname: str, value: str | None) -> str | None:
	"""Return an option of a Select field as it is stored."""
	if not value or not isinstance(value, str) or not is_postgres():
		return value
	options = (frappe.get_meta(doctype).get_options(fieldname) or "").split("\n")
	return next((option for option in options if fold(option) == fold(value)), value)


def unique_text_fields(meta) -> list:
	"""Return the unique fields that hold text. A site can add others, such as a unique number."""
	return [field for field in meta.get("fields", {"unique": 1}) if field.fieldtype not in numeric_fieldtypes]


def lock_name_checks(doctype: str) -> None:
	"""Let the checks for a second spelling of a name run one at a time. PostgreSQL only.

	MariaDB refuses such a second name through its unique index, which ignores case and accents.
	PostgreSQL has no such key, because *Unique* can be taken off a field in Customize Form. Two requests
	at the same moment could therefore both find no such name and both save. With this lock the second
	one waits until the first has committed, and then finds it. The lock ends with the transaction.
	"""
	if not is_postgres():
		return
	frappe.db.sql("select pg_advisory_xact_lock(hashtext(%s))", (f"camera_archive_management {doctype}",))


def refuse_same_text(doc, method: str | None = None) -> None:
	"""Refuse a second spelling of a unique text, as MariaDB's unique keys do. Hook for ``validate``."""
	if not is_postgres():
		return
	changed = [
		field
		for field in unique_text_fields(doc.meta)
		if doc.get(field.fieldname) and (doc.is_new() or doc.has_value_changed(field.fieldname))
	]
	if changed:
		lock_name_checks(doc.doctype)
	for field in changed:
		value = doc.get(field.fieldname)
		if not find_same(doc.doctype, {field.fieldname: value}, other_than=doc.name):
			continue
		if doc.is_new() and doc.meta.autoname == f"field:{field.fieldname}":
			frappe.throw(
				_("{0} {1} already exists").format(_(doc.doctype), frappe.bold(doc.name)),
				frappe.DuplicateEntryError,
				title=_("Duplicate Name"),
			)
		frappe.throw(_("{0} must be unique").format(_(field.label)), frappe.UniqueValidationError)


def refuse_same_name(doc, method: str | None, old: str, new: str, merge: bool = False) -> None:
	"""Refuse to rename a record to another spelling of an existing name. Hook for ``before_rename``.

	PostgreSQL would accept it. MariaDB refuses it, with a raw database error.
	"""
	if merge:
		return
	lock_name_checks(doc.doctype)
	if find_same(doc.doctype, {"name": new}, other_than=old):
		frappe.throw(
			_("Another {0} with name {1} exists, select another name").format(_(doc.doctype), new),
			frappe.ValidationError,
		)


def in_read_only_mode() -> bool:
	"""Whether this request may not write: maintenance mode, or a read-only transaction around it."""
	return bool(frappe.flags.read_only or getattr(frappe.db, "in_read_only_transaction", False))


def _document_doctypes(value) -> set[str]:
	if isinstance(value, str):
		try:
			value = json.loads(value)
		except (TypeError, ValueError):
			return set()
	if isinstance(value, dict):
		return {value["doctype"]} if isinstance(value.get("doctype"), str) else set()
	if isinstance(value, (list, tuple)):
		return set().union(*(_document_doctypes(item) for item in value))
	return set()


def _numbered_doctypes(request, form) -> set[str]:
	if request.method != "POST":
		return set()
	path = unquote(request.path or "").strip("/").split("/")
	if len(path) >= 3 and path[0] == "api":
		if path[1] == "resource" and path[2] in _SERIES:
			return {path[2]}
		if path[1:3] == ["v1", "resource"] and len(path) >= 4 and path[3] in _SERIES:
			return {path[3]}
		if path[1:3] == ["v2", "document"] and len(path) >= 4 and path[3] in _SERIES:
			return {path[3]}
	method = path[2] if len(path) >= 3 and path[1] == "method" else ""
	if len(path) >= 4 and path[1] in {"v1", "v2"} and path[2] == "method":
		method = path[3]
	method = method or (form.get("cmd") if isinstance(form.get("cmd"), str) else "")
	if doctype := _NUMBERED_METHODS.get(method.rsplit(".", 1)[-1]):
		return {doctype}
	if method in {"frappe.client.insert", "frappe.client.save", "frappe.desk.form.save.savedocs"}:
		if isinstance(form.get("doctype"), str) and form["doctype"] in _SERIES:
			return {form["doctype"]}
	return _SERIES.keys() & (_document_doctypes(form.get("doc")) | _document_doctypes(form.get("docs")))


def _prepare_number_series(doctypes: set[str]) -> bool:
	"""Create an absent counter without racing another first insert; never reset an existing counter."""
	prepared = False
	for doctype in sorted(doctypes):
		prefix = NamingSeries(_SERIES[doctype]).get_prefix()
		if frappe.db.sql("select name from `tabSeries` where name=%s", (prefix,)):
			continue
		frappe.db.multisql(
			{
				"mariadb": "insert ignore into `tabSeries` (`name`, `current`) values (%s, 0)",
				"postgres": "insert into `tabSeries` (`name`, `current`) values (%s, 0) on conflict (`name`) do nothing",
			},
			(prefix,),
		)
		prepared = True
	return prepared


def wait_for_the_next_number() -> None:
	"""Let requests that add records at the same moment wait for each other. Hook for ``before_request``.

	All records of a DocType take their number from one row. PostgreSQL, and MariaDB from 11.6 on, refuse
	the second request with an error, because that row has changed since the request began. At the level
	READ COMMITTED the request waits and takes the next number. Frappe's automation engine works like that.
	"""
	request, form = getattr(frappe.local, "request", None), getattr(frappe.local, "form_dict", None)
	if not request or not (doctypes := _numbered_doctypes(request, form or {})):
		return
	if in_read_only_mode():
		return  # The transaction may not write, and cannot change its own isolation level.
	postgres = is_postgres()
	if not postgres:
		setting = frappe.db.sql("show variables like 'innodb_snapshot_isolation'")
		needs_isolation = bool(setting and setting[0][1] == "ON")
	else:
		needs_isolation = True
	if needs_isolation:
		frappe.db.multisql(
			{
				"mariadb": "SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED",
				"postgres": "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL READ COMMITTED",
			}
		)
		# The level counts from the next transaction. Nothing of the request itself has been done yet.
		frappe.db.commit()  # nosemgrep: frappe-manual-commit
	if _prepare_number_series(doctypes):
		# An absent counter is inserted under a conflict-safe statement. Commit it before Frappe's
		# SELECT FOR UPDATE so simultaneous first requests can lock the same row, even on old MariaDB.
		frappe.db.commit()  # nosemgrep: frappe-manual-commit


def transaction_was_undone(error: Exception) -> bool:
	"""Whether the database gave up because of another transaction. Everything has to be done again."""
	return isinstance(error, frappe.QueryDeadlockError | frappe.QueryTimeoutError) or getattr(
		error, "pgcode", None
	) in {SERIALIZATION_FAILURE, DEADLOCK_DETECTED}


def repeat_after_conflict(job: Callable) -> Callable:
	"""Let a background job run again after such an error.

	Frappe v16 does so by itself for its wrapped MariaDB errors, but not for raw PostgreSQL
	serialization or deadlock errors. It ends the job there, as any other error does.
	"""

	@wraps(job)
	def run(*args, **kwargs):
		try:
			return job(*args, **kwargs)
		except Exception as error:
			if getattr(error, "pgcode", None) in {SERIALIZATION_FAILURE, DEADLOCK_DETECTED}:
				raise frappe.RetryBackgroundJobError from error
			raise

	return run
