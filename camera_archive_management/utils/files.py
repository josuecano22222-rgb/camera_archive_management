from __future__ import annotations

from collections.abc import Collection
from urllib.parse import unquote, urlsplit


def is_safe_frappe_file_url(value: str | None) -> bool:
	"""Accept only local Frappe file routes; reject URLs and traversal."""
	if not isinstance(value, str) or not value or len(value) > 512:
		return False
	parsed = urlsplit(value)
	if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
		return False
	path = unquote(parsed.path)
	if not (path.startswith("/files/") or path.startswith("/private/files/")):
		return False
	if "\\" in path or "\x00" in path:
		return False
	return all(part not in {".", ".."} for part in path.split("/"))


def known_readable(rows: list, readable: Collection[tuple[str, str]]) -> bool:
	"""Return whether one of these File rows is public or attached to one of the ``readable`` records.

	``readable`` holds (DocType, name) from a permission-aware list. Frappe opens a private file to
	everyone who can read the record it is attached to, so this answer saves a check for each file.
	"""
	return any(
		not row.is_private
		or (getattr(row, "attached_to_doctype", None), getattr(row, "attached_to_name", None)) in readable
		for row in rows
	)
