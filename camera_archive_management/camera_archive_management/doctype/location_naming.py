"""Human-readable, unique document IDs for the camera locality catalog."""

from __future__ import annotations

import hashlib

import frappe
from frappe import _

from camera_archive_management.utils.database import find_same

MAX_NAME_LENGTH = 140


def _bounded_name(value: str) -> str:
	"""Keep a contextual name inside Frappe's 140-character document-name limit."""
	if len(value) <= MAX_NAME_LENGTH:
		return value
	digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
	return f"{value[: MAX_NAME_LENGTH - len(digest) - 1].rstrip()}-{digest}"


def set_human_location_name(doc, label_field: str, parent_context: list[str] | tuple[str, ...] = ()) -> None:
	"""Use the locality label as its ID, adding parent context only on collisions.

	A plain place name stays the document ID whenever it is unique. If the same
	name exists elsewhere (for example, two cities named Springfield), append
	its parent hierarchy to retain a stable, understandable, globally unique ID.
	The DocType title field remains the unqualified place name for normal UI display.
	"""
	label = (doc.get(label_field) or "").strip()
	if not label:
		frappe.throw(_("{0} is required").format(doc.meta.get_label(label_field)))
	doc.set(label_field, label)

	context = [str(value).strip() for value in parent_context if value and str(value).strip()]
	candidate = _bounded_name(label)
	if candidate == doc.doctype:
		context.insert(0, _("Locality"))

	if find_same(doc.doctype, {"name": candidate}):
		suffix = " - ".join(context) or _("Locality")
		base = _bounded_name(f"{label} - {suffix}")
		candidate = base
		sequence = 2
		while find_same(doc.doctype, {"name": candidate}):
			candidate = _bounded_name(f"{base} - {sequence}")
			sequence += 1

	doc.name = candidate
