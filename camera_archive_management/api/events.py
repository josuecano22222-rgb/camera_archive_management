"""Enter, import, find and connect motion events. A person starts every action; nothing arrives by itself."""

from __future__ import annotations

import math
import re
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, now_datetime

from camera_archive_management.api.map import _date_filter
from camera_archive_management.geo import movement
from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.utils import tables
from camera_archive_management.utils.audit import send_download
from camera_archive_management.utils.camera_filters import as_flag, parse_bbox, text_list, within_bbox
from camera_archive_management.utils.database import contains_text, find_same, number, stored_name
from camera_archive_management.utils.limits import limit_per_user
from camera_archive_management.utils.localization import display_value
from camera_archive_management.utils.reporting import NOT_CANCELLED, take_limited_rows

EVENT_FIELDS = {
	"camera": ["Camera", "Camera Name", "Camera ID", "الكاميرا"],
	"detected_at": ["Detected At", "Date", "Time", "Date Time", "Timestamp", "وقت الرصد"],
	"motion_type": ["Motion Type", "Type", "Direction", "نوع الحركة"],
	"vehicle": ["Vehicle", "Vehicle Number", "Plate", "Plate Number", "المركبة"],
	"importance": ["Importance", "Priority", "الأهمية"],
	"confidence": ["Confidence", "الثقة"],
	"subject_description": ["Subject Description", "Subject", "Description", "وصف الهدف"],
	"person_count": ["Person Count", "People", "Persons", "عدد الأشخاص"],
	"vehicle_color": ["Vehicle Color", "Color", "Colour", "لون المركبة"],
	"reference_no": ["Reference No.", "Reference", "Reference Number", "الرقم المرجعي"],
	"track_id": ["Track ID", "Track", "معرّف المسار"],
	"notes": ["Notes", "Note", "Remarks", "ملاحظات"],
}
CHOICES = {
	"motion_type": ("Entry", "Exit"),
	"importance": ("Low", "Medium", "High", "Critical"),
	"confidence": ("Certain", "Probable", "Uncertain"),
}
TEXT_LIMIT = {"vehicle_color": 140, "reference_no": 140, "track_id": 140}
MAX_SEQUENCE = 50
MAX_SEARCH = 500
_TRACK = re.compile(r"[^\x00-\x1f<>\"']{1,140}")


def _read_file(content: str) -> tuple[list[str], list]:
	try:
		return tables.read_table(content)
	except ValueError as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError, title=_("CSV Import"))


def _mapping(header: list[str], fields: dict, given, required: tuple[str, ...]) -> tuple[dict, list[str]]:
	mapping = frappe.parse_json(given) if given else tables.suggest_mapping(header, fields)
	if not isinstance(mapping, dict):
		frappe.throw(_("The column mapping is not valid."), frappe.ValidationError)
	mapping = {column: field for column, field in mapping.items() if field}
	if not set(mapping) <= set(header) or not set(mapping.values()) <= set(fields):
		frappe.throw(_("The column mapping is not valid."), frappe.ValidationError)
	if len(set(mapping.values())) != len(mapping):
		frappe.throw(_("Two columns fill the same field."), frappe.ValidationError)
	return mapping, [field for field in required if field not in mapping.values()]


class _Finder:
	"""Find linked records by ID or name, once per text."""

	def __init__(self):
		self.cache: dict = {}

	def find(self, doctype: str, value: str, *texts: str) -> str | None:
		key = (doctype, value)
		if key not in self.cache:
			if doctype in {"Camera Type", "Vehicle Type"}:
				value = stored_name(doctype, value)
			name = value if frappe.db.exists(doctype, value) else None
			for field in () if name else texts:
				name = find_same(doctype, {field: value})
				if name:
					break
			if name and not frappe.has_permission(doctype, "read", name):
				name = None
			self.cache[key] = name
		return self.cache[key]


def choice(value: str, options: tuple[str, ...], field: str) -> str | None:
	"""Accept raw options first; only fixed choices also accept their translated label."""
	text = value.strip()
	if text in options:
		return text
	folded = text.casefold()
	for option in options:
		if option.casefold() == folded:
			return option
	return next((option for option in options if display_value(field, option).casefold() == folded), None)


def _event_values(row: dict, mapping: dict, date_order: str, finder: _Finder) -> tuple[dict, list[str]]:
	values, errors = {}, []
	for column, field in mapping.items():
		text = row.get(column, "")
		if not text:
			continue
		if field == "camera":
			values[field] = finder.find("Camera", text, "camera_name")
			if not values[field]:
				errors.append(_("Camera {0} was not found.").format(text))
		elif field == "vehicle":
			values[field] = finder.find("CAM Vehicle", text, "vehicle_number", "vehicle_name")
			if not values[field]:
				errors.append(_("Vehicle {0} was not found.").format(text))
		elif field == "detected_at":
			try:
				values[field] = tables.read_datetime(text, date_order)
			except ValueError as exc:
				errors.append(f"{text}: {_(str(exc))}")
			else:
				if values[field] > now_datetime():
					errors.append(_("Motion Event detection time cannot be in the future."))
		elif field in CHOICES:
			values[field] = choice(text, CHOICES[field], field)
			if not values[field]:
				errors.append(
					_("{0} is not one of: {1}.").format(
						text, ", ".join(display_value(field, item) for item in CHOICES[field])
					)
				)
		elif field == "person_count":
			if not text.isdecimal() or int(text) > 100_000:
				errors.append(_("Person Count must be a whole number."))
			else:
				values[field] = int(text)
		else:
			if len(text) > TEXT_LIMIT.get(field, 5000):
				errors.append(_("{0} is too long.").format(column))
			values[field] = text
	for field, label in (
		("camera", "Camera"),
		("detected_at", "Detected At"),
		("motion_type", "Motion Type"),
	):
		if field not in values and not any(
			mapping.get(column) == field and row.get(column) for column in mapping
		):
			errors.append(_("{0} is missing.").format(_(label)))
	return values, errors


def _event_key(values: dict) -> tuple:
	return (
		values["camera"],
		str(get_datetime(values["detected_at"]).replace(microsecond=0)),
		values["motion_type"],
		values.get("vehicle") or "",
	)


def _existing_keys(rows: list[dict]) -> set[tuple]:
	if not rows:
		return set()
	times = [get_datetime(row["detected_at"]) for row in rows]
	return {
		_event_key(row)
		for row in frappe.get_all(
			"Motion Event",
			filters={
				"camera": ["in", sorted({row["camera"] for row in rows})],
				"detected_at": ["between", [min(times), max(times) + timedelta(seconds=1)]],
				**NOT_CANCELLED,
			},
			fields=["camera", "detected_at", "motion_type", "vehicle"],
			limit=0,
		)
	}


def _check_events(content: str, mapping, date_order: str) -> dict:
	if not frappe.has_permission("Motion Event", "create"):
		frappe.throw(_("You do not have permission to create Motion Events."), frappe.PermissionError)
	if date_order not in tables.DATE_ORDERS:
		frappe.throw(_("Choose the order of day and month."), frappe.ValidationError)
	header, rows = _read_file(content)
	mapping, missing = _mapping(header, EVENT_FIELDS, mapping, ("camera", "detected_at", "motion_type"))
	checked, finder = [], _Finder()
	for line, row in rows:
		values, errors = _event_values(row, mapping, date_order, finder) if not missing else ({}, [])
		checked.append({"line": line, "values": values, "errors": errors, "duplicate": False})
	good = [row for row in checked if row["values"] and not row["errors"]]
	known = _existing_keys([row["values"] for row in good])
	for row in good:
		key = _event_key(row["values"])
		row["duplicate"] = key in known
		known.add(key)
	return {"header": header, "mapping": mapping, "missing": missing, "rows": checked}


def _summary(checked: dict) -> dict:
	rows = checked["rows"]
	return {
		**{key: checked[key] for key in ("header", "mapping", "missing")},
		"rows": rows[:200],
		"total": len(rows),
		"with_errors": sum(bool(row["errors"]) for row in rows),
		"duplicates": sum(row["duplicate"] for row in rows),
		"ready": 0 if checked["missing"] else sum(not row["errors"] and not row["duplicate"] for row in rows),
	}


@frappe.whitelist(methods=["POST"])
@limit_per_user(30)
def preview_event_import(content: str, mapping: str | dict | None = None, date_order: str = "YMD") -> dict:
	"""Check a CSV table and say what an import would do. Saves nothing."""
	return {
		**_summary(_check_events(content, mapping, date_order)),
		"fields": _labels("Motion Event", EVENT_FIELDS),
	}


def _labels(doctype: str, fields) -> list[dict]:
	meta = frappe.get_meta(doctype)
	return [{"value": field, "label": _(meta.get_label(field))} for field in fields]


@frappe.whitelist(methods=["POST"])
@limit_per_user(10)
def import_events(
	content: str,
	mapping: str | dict | None = None,
	date_order: str = "YMD",
	skip_errors: int | str | bool = 0,
	submit: int | str | bool = 0,
) -> dict:
	"""Add the rows of a checked table. All good rows are saved, or none when one of them fails."""
	checked = _check_events(content, mapping, date_order)
	summary = _summary(checked)
	if checked["missing"] or (summary["with_errors"] and not as_flag(skip_errors, "skip_errors")):
		frappe.throw(_("Correct the rows with errors, or choose to skip them."), frappe.ValidationError)
	names = []
	for row in checked["rows"]:
		if row["errors"] or row["duplicate"]:
			continue
		event = frappe.get_doc({"doctype": "Motion Event", "event_source": "Imported", **row["values"]})
		event.insert()
		if as_flag(submit, "submit"):
			event.submit()
		names.append(event.name)
	return {"created": len(names), "names": names[:200], "skipped": len(checked["rows"]) - len(names)}


@frappe.whitelist(methods=["GET"])
def event_import_template() -> None:
	meta = frappe.get_meta("Motion Event")
	header = [meta.get_label(field) for field in EVENT_FIELDS]
	example = ["Gate 1", "2026-01-31 14:05", "Entry", "", "Medium", "Certain", "", "", "", "", "", ""]
	send_download(tables.write_table(header, [example]), "motion-events-template.csv")


# --- entry by hand ----------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@limit_per_user(30)
def create_sequence(events: str | list, track_id: str | None = None, submit: int | str | bool = 0) -> dict:
	"""Add the events of one movement past several cameras, with one track ID."""
	rows = frappe.parse_json(events)
	if (
		not isinstance(rows, list)
		or not 1 <= len(rows) <= MAX_SEQUENCE
		or not all(isinstance(r, dict) for r in rows)
	):
		frappe.throw(_("Add 1 to {0} events.").format(MAX_SEQUENCE), frappe.ValidationError)
	track_id = _track_text(track_id) or (new_track_id() if len(rows) > 1 else "")
	allowed = {*EVENT_FIELDS} - {"track_id"}
	names = []
	for line, row in enumerate(rows, start=1):
		try:
			# Without a value ``get_datetime`` would give the present time.
			if not row.get("detected_at") or not get_datetime(row["detected_at"]):
				raise ValueError
		except (TypeError, ValueError, OverflowError):
			frappe.throw(
				_("Row {0}: {1}").format(line, _("Write the time as 2026-01-31 14:05")),
				frappe.ValidationError,
			)
	for row in sorted(rows, key=lambda row: str(row.get("detected_at") or "")):
		if unknown := set(row) - allowed:
			frappe.throw(_("Unknown fields: {0}").format(", ".join(sorted(unknown))), frappe.ValidationError)
		event = frappe.get_doc({"doctype": "Motion Event", **row, "track_id": track_id})
		event.insert()
		if as_flag(submit, "submit"):
			event.submit()
		names.append(event.name)
	return {"events": names, "track_id": track_id}


@frappe.whitelist(methods=["GET"])
def recent_vehicles(camera: str | None = None) -> list[dict]:
	"""Return the vehicles of the latest events, those at this camera first."""
	frappe.has_permission("Motion Event", "read", throw=True)
	if not frappe.has_permission("CAM Vehicle", "read"):
		return []
	names = []
	for filters in ([{"camera": stored_name("Camera", camera)}] if camera else []) + [{}]:
		names += frappe.get_list(
			"Motion Event",
			filters={**filters, "vehicle": ["is", "set"], **NOT_CANCELLED},
			pluck="vehicle",
			order_by="detected_at desc, name desc",
			limit=100,
		)
	names = list(dict.fromkeys(names))[:12]
	if not names:
		return []
	found = {
		row.name: row
		for row in frappe.get_list(
			"CAM Vehicle",
			filters={"name": ["in", names]},
			fields=["name", "vehicle_name", "vehicle_number", "vehicle_type"],
			limit=12,
		)
	}
	return [found[name] for name in names if name in found]


# --- tracks -----------------------------------------------------------------------------------------


def new_track_id() -> str:
	return f"TRK-{now_datetime():%Y%m%d}-{frappe.generate_hash(length=6).upper()}"


def _track_text(value: str | None) -> str:
	value = (value or "").strip()
	if value and not _TRACK.fullmatch(value):
		frappe.throw(_("The Track ID contains characters that are not allowed."), frappe.ValidationError)
	return value


@frappe.whitelist(methods=["POST"])
def set_track(events: str | list, track_id: str | None = None, remove: int | str | bool = 0) -> dict:
	"""Group events as one movement, or take them out of their group. A person chose the events."""
	names = text_list(events)
	if not 1 <= len(names) <= 200:
		frappe.throw(_("Choose 1 to 200 events."), frappe.ValidationError)
	remove = as_flag(remove, "remove")
	track_id = "" if remove else _track_text(track_id) or new_track_id()
	for name in dict.fromkeys(names):
		event = frappe.get_doc("Motion Event", stored_name("Motion Event", name))
		event.check_permission("write")
		if event.docstatus == 2:
			frappe.throw(_("Motion Event {0} is cancelled.").format(event.name), frappe.ValidationError)
		if (event.track_id or "") != track_id:
			event.track_id = track_id
			event.save()
	return {"track_id": track_id, "events": len(set(names))}


SEARCH_FIELDS = [
	"name",
	"camera",
	"camera_name_snapshot",
	"administrative_area_snapshot",
	"latitude_snapshot",
	"longitude_snapshot",
	"motion_type",
	"detected_at",
	"vehicle",
	"importance",
	"confidence",
	"subject_description",
	"person_count",
	"vehicle_color",
	"reference_no",
	"track_id",
	"docstatus",
]


@frappe.whitelist(methods=["GET"])
@limit_per_user(60)
def search_events(
	start: str | None = None,
	end: str | None = None,
	area: str | None = None,
	camera: str | None = None,
	vehicle: str | None = None,
	track_id: str | None = None,
	text: str | None = None,
	bbox: str | None = None,
	include_demo: int | str | bool | None = 0,
) -> dict:
	"""Return the events of a place and period in the order in which they happened."""
	frappe.has_permission("Motion Event", "read", throw=True)
	Event = frappe.qb.DocType("Motion Event")
	exact = {**_date_filter(start, end), **NOT_CANCELLED}
	for field, doctype, value in (("camera", "Camera", camera), ("vehicle", "CAM Vehicle", vehicle)):
		if value:
			exact[field] = stored_name(doctype, value)
	if track_id:
		exact["track_id"] = track_id
	if not as_flag(include_demo, "include_demo"):
		exact["is_demo_record"] = 0
	filters = [exact]
	if area:
		exact["administrative_area_snapshot"] = stored_name("CAM City", area)
	if text and text.strip():
		if len(text) > 140:
			frappe.throw(_("The search text is too long."), frappe.ValidationError)
		condition = None
		for field in (
			"subject_description",
			"notes",
			"reference_no",
			"vehicle_color",
			"camera_name_snapshot",
		):
			part = contains_text(Event[field], text.strip())
			condition = part if condition is None else condition | part
		filters.append(condition)
	section = parse_bbox(bbox)
	if section:
		# Where the camera was when the event happened, not where it is now.
		west, south, east, north = section
		filters.append(
			(number(Event.latitude_snapshot) >= south)
			& (number(Event.latitude_snapshot) <= north)
			& (number(Event.longitude_snapshot) >= west)
			& (number(Event.longitude_snapshot) <= east)
		)
	rows = frappe.get_list(
		"Motion Event",
		filters=filters,
		fields=SEARCH_FIELDS,
		order_by="detected_at desc, name desc",
		limit=MAX_SEARCH + 1,
	)
	rows, truncated = take_limited_rows(rows, MAX_SEARCH)
	return {"events": rows[::-1], "truncated": truncated, "limit": MAX_SEARCH}


@frappe.whitelist(methods=["GET"])
@limit_per_user(60)
def next_cameras(
	event: str,
	radius_m: int | str | float = 2000,
	hours: int | str | float = 2,
	kind: str | None = None,
) -> dict:
	"""Suggest where to look next, from distance, direction, view and time. Changes nothing."""
	doc = frappe.get_doc("Motion Event", stored_name("Motion Event", event))
	doc.check_permission("read")
	frappe.has_permission("Camera", "read", throw=True)
	radius = max(50.0, min(20_000.0, flt(radius_m) or 2000.0))
	hours = max(0.1, min(48.0, flt(hours) or 2.0))
	kind = kind or ("vehicle" if doc.vehicle or doc.vehicle_color else "person")
	if kind not in movement.SPEEDS:
		frappe.throw(_("Choose a person or a vehicle."), frappe.ValidationError)
	origin = _place(doc.latitude_snapshot, doc.longitude_snapshot)
	if not origin:
		frappe.throw(_("This event has no coordinates."), frappe.ValidationError)
	moment = get_datetime(doc.detected_at)
	direction = movement.heading(_places_before(doc, origin))
	margin_y = radius / 110_574
	margin_x = min(180.0, margin_y / max(0.01, math.cos(math.radians(origin[0]))))
	cameras = frappe.get_list(
		"Camera",
		filters=[
			{"status": "Active", "name": ["!=", doc.camera], "is_demo_record": doc.is_demo_record or 0},
			within_bbox(
				(origin[1] - margin_x, origin[0] - margin_y, origin[1] + margin_x, origin[0] + margin_y)
			),
		],
		fields=[
			"name",
			"camera_name",
			"city",
			"province",
			"country",
			"latitude",
			"longitude",
			"fov_enabled",
			"fov_shape",
			"bearing_deg",
		],
		order_by="name asc",
		limit=500,
	)
	linked = {
		row.camera for row in doc.nearby_cameras if (row.note or "").startswith("Configured connection")
	}
	later: dict[str, list] = {}
	if cameras:
		for row in frappe.get_list(
			"Motion Event",
			filters={
				"camera": ["in", [camera.name for camera in cameras]],
				"detected_at": ["between", [moment, moment + timedelta(hours=hours)]],
				"name": ["!=", doc.name],
				**NOT_CANCELLED,
			},
			fields=["name", "camera", "detected_at", "vehicle", "track_id", "motion_type", "vehicle_color"],
			order_by="detected_at asc, name asc",
			limit=1000,
		):
			# Another known vehicle is no continuation of this one.
			if not (doc.vehicle and row.vehicle and doc.vehicle != row.vehicle):
				later.setdefault(row.camera, []).append(row)
	suggestions = []
	for camera in cameras:
		place = _place(camera.latitude, camera.longitude)
		if not place:
			continue
		facts = {
			"lat": place[0],
			"lon": place[1],
			"shape": camera.fov_shape if camera.fov_enabled else None,
			"bearing": camera.bearing_deg,
			"linked": camera.name in linked,
		}
		options = []
		for found in later.get(camera.name) or [None]:
			gap = (get_datetime(found.detected_at) - moment).total_seconds() if found else None
			scored = movement.score_candidate(
				origin, facts, kind=kind, radius=radius, direction=direction, gap_seconds=gap
			)
			if scored:
				options.append({**scored, "event": found})
		if not options:
			continue
		best = max(options, key=lambda row: row["score"])
		suggestions.append(
			{
				"camera": camera.name,
				"label": camera.camera_name or camera.name,
				"area": camera.city or camera.province or camera.country or "",
				"latitude": camera.latitude,
				"longitude": camera.longitude,
				"look_from": moment + timedelta(seconds=best["earliest_seconds"]),
				"look_until": moment + timedelta(seconds=best["latest_seconds"]),
				**best,
			}
		)
	suggestions.sort(key=lambda row: (-row["score"], row["distance_m"], row["camera"]))
	return {
		"event": doc.name,
		"kind": kind,
		"direction_deg": None if direction is None else round(direction, 1),
		"suggestions": suggestions[:10],
	}


def _place(latitude, longitude) -> tuple[float, float] | None:
	try:
		lat, lon = validate_pair(latitude, longitude)
	except ValueError:
		return None
	return None if lat is None or lon is None else (float(lat), float(lon))


def _places_before(doc, origin) -> list[tuple[float, float]]:
	"""Earlier places of the same track or vehicle in the last hours, oldest first."""
	same = {"track_id": doc.track_id} if doc.track_id else {"vehicle": doc.vehicle} if doc.vehicle else None
	if not same:
		return []
	moment = get_datetime(doc.detected_at)
	rows = frappe.get_list(
		"Motion Event",
		filters={
			**same,
			**NOT_CANCELLED,
			"name": ["!=", doc.name],
			"detected_at": ["between", [moment - timedelta(hours=6), moment]],
		},
		fields=["latitude_snapshot", "longitude_snapshot"],
		order_by="detected_at desc, name desc",
		limit=20,
	)
	places = [_place(row.latitude_snapshot, row.longitude_snapshot) for row in reversed(rows)]
	return [place for place in places if place] + [origin]
