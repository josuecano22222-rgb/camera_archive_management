"""Read and write CSV tables that people make in a spreadsheet."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import datetime

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLUMNS = 100
DATE_ORDERS = ("YMD", "DMY", "MDY")
_NUMBER = re.compile(r"^[-+]?\d+(?:[.,]\d+)?$")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def read_table(text: str) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
	"""Return the column names and the rows with their line number. Raises ValueError with the reason."""
	if not isinstance(text, str) or not text.strip():
		raise ValueError("The file is empty")
	if len(text.encode("utf-8", "replace")) > MAX_BYTES:
		raise ValueError("The file is too large")
	text = text.lstrip("\ufeff")
	first = text.split("\n", 1)[0]
	delimiter = max(",;\t|", key=first.count)
	reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
	try:
		header = [cell.strip() for cell in next(reader)]
		if not any(header) or len(header) > MAX_COLUMNS:
			raise ValueError("The first line must hold the column names")
		names = [name for name in header if name]
		if len({name.casefold() for name in names}) != len(names):
			raise ValueError("Two columns have the same name")
		rows = []
		for cells in reader:
			if not any(cell.strip() for cell in cells):
				continue
			if len(rows) >= MAX_ROWS:
				raise ValueError(f"A file can hold at most {MAX_ROWS} rows")
			rows.append(
				(
					reader.line_num,
					{name: plain(cell) for name, cell in zip(header, cells, strict=False) if name},
				)
			)
	except csv.Error as exc:
		raise ValueError("The file is not a valid CSV table") from exc
	if not rows:
		raise ValueError("The file has column names but no rows")
	return names, rows


def plain(cell: str) -> str:
	"""Undo the quote that ``safe_cell`` puts before a text."""
	cell = cell.strip()
	return cell[1:] if len(cell) > 1 and cell[0] == "'" and cell[1] in "=+-@" else cell


def safe_cell(value) -> str:
	"""Keep a spreadsheet from running a text as a formula. Numbers such as -70.1 stay as they are."""
	text = "" if value is None else str(value)
	return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") and not _NUMBER.match(text) else text


def write_table(header: list[str], rows: list[list]) -> bytes:
	buffer = io.StringIO()
	writer = csv.writer(buffer, lineterminator="\r\n")
	writer.writerow(header)
	writer.writerows([safe_cell(value) for value in row] for row in rows)
	# Without this mark Excel reads Arabic text in the wrong character set.
	return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")


def _key(text: str) -> str:
	return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def suggest_mapping(header: list[str], fields: dict[str, list[str]]) -> dict[str, str]:
	"""Match columns with fields by name. ``fields`` holds the names each field is known by."""
	known = {_key(name): field for field, names in fields.items() for name in (field, *names)}
	mapping, used = {}, set()
	for column in header:
		field = known.get(_key(column))
		if field and field not in used:
			mapping[column] = field
			used.add(field)
	return mapping


def read_datetime(text: str, order: str = "YMD") -> datetime:
	"""Read a date and time. The order of day and month comes from the person, never from a guess."""
	text = re.sub(r"\s+", " ", text.translate(_DIGITS).strip().replace("T", " "))
	match = re.fullmatch(
		r"(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,4})(?:,? (\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?: ?([AaPp])\.?[Mm]\.?)?)?",
		text,
	)
	if not match:
		raise ValueError("Write the time as 2026-01-31 14:05")
	parts = list(match.groups()[:3])
	if len(parts[0]) == 4:
		year, month, day = parts
	elif order == "YMD" or len(parts[2]) != 4:
		raise ValueError("Write the time as 2026-01-31 14:05, or choose the order of day and month")
	else:
		day, month, year = parts if order == "DMY" else (parts[1], parts[0], parts[2])
	hour = int(match[4] or 0)
	if match[7]:
		if not 1 <= hour <= 12:
			raise ValueError("The hour does not fit AM or PM")
		hour = hour % 12 + (12 if match[7].lower() == "p" else 0)
	try:
		return datetime(int(year), int(month), int(day), hour, int(match[5] or 0), int(match[6] or 0))
	except ValueError as exc:
		raise ValueError("This date does not exist") from exc
