"""Cameras as a table: import from CSV after a check, and export as CSV, JSON or GeoJSON."""

from __future__ import annotations

import json
import math

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from camera_archive_management.api.events import _Finder, _labels, _mapping, _read_file, choice
from camera_archive_management.geo import fov
from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.utils import tables
from camera_archive_management.utils.audit import log_access, send_download
from camera_archive_management.utils.camera_filters import as_flag, camera_filters
from camera_archive_management.utils.database import find_same, fold
from camera_archive_management.utils.limits import limit_per_user
from camera_archive_management.utils.localization import display_value

LINKS = {
	"camera_type": "Camera Type",
	"account": "Camera Account",
	"camera_category": "Camera Category",
	"country": "Country",
	"province": "CAM Governorate",
	"city": "CAM City",
}
SELECTS = (
	"status",
	"importance",
	"location_source",
	"fov_shape",
	"fov_source",
	"fov_confidence",
	"mount_type",
	"indoor_outdoor",
)
NUMBERS = (
	"location_accuracy_m",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"near_range_m",
	"tilt_deg",
	"mount_height_m",
	"focal_length_mm",
	"resolution_px",
)
DATES = ("installation_date", "last_verified_on")
TEXTS = (
	"camera_name",
	"serial_number",
	"registration_code",
	"latitude",
	"longitude",
	"address",
	"description",
)
# Connection data and credentials are never part of a table.
TABLE_FIELDS = (
	"camera_name",
	"status",
	"camera_type",
	"importance",
	"account",
	"camera_category",
	"serial_number",
	"registration_code",
	"installation_date",
	"latitude",
	"longitude",
	"location_accuracy_m",
	"location_source",
	"country",
	"province",
	"city",
	"address",
	"fov_shape",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"near_range_m",
	"fov_source",
	"fov_confidence",
	"last_verified_on",
	"mount_type",
	"indoor_outdoor",
	"mount_height_m",
	"tilt_deg",
	"focal_length_mm",
	"resolution_px",
	"description",
)
OTHER_NAMES = {
	"camera_name": ["Name"],
	"registration_code": ["Camera Number", "Camera number"],
	"latitude": ["Lat"],
	"longitude": ["Lon", "Lng", "Long"],
	"serial_number": ["Serial", "S/N"],
	"camera_type": ["Camera Type"],
	"city": ["Area", "Camera Area", "Locality"],
	"importance": ["Importance"],
	"bearing_deg": ["Bearing", "Azimuth", "Heading"],
	"horizontal_fov_deg": ["FOV", "HFOV", "Horizontal FOV", "View Angle"],
	"view_range_m": ["Range", "View Range"],
	"location_accuracy_m": ["Accuracy"],
	"description": ["Installation Notes", "Installation notes", "Field of View", "Field Of View"],
}
MAX_EXPORT = 10_000


def _names() -> dict[str, list[str]]:
	meta = frappe.get_meta("Camera")
	result = {}
	for field in TABLE_FIELDS:
		label = meta.get_label(field)
		result[field] = [label, _(label), *OTHER_NAMES.get(field, [])]
	return result


def _camera_values(row: dict, mapping: dict, date_order: str, finder: _Finder) -> tuple[dict, list[str]]:
	values, errors = {}, []
	meta = frappe.get_meta("Camera")
	for column, field in mapping.items():
		text = row.get(column, "")
		if not text:
			continue
		if field in LINKS:
			title = {"Camera Account": "account_name"}.get(LINKS[field])
			titles = [title] if title and frappe.get_meta(LINKS[field]).has_field(title) else []
			if LINKS[field] == "CAM Governorate":
				titles = ["governorate_name"]
			elif LINKS[field] == "CAM City":
				titles = ["city_name"]
			values[field] = finder.find(LINKS[field], text, *titles)
			if not values[field]:
				errors.append(_("{0} {1} was not found.").format(_(LINKS[field]), text))
		elif field in SELECTS:
			options = tuple(option for option in meta.get_options(field).split("\n") if option)
			values[field] = choice(text, options, field)
			if not values[field]:
				errors.append(
					_("{0} is not one of: {1}.").format(
						text, ", ".join(display_value(field, item) for item in options)
					)
				)
		elif field in NUMBERS:
			try:
				values[field] = float(text.replace(",", "."))
				if not math.isfinite(values[field]):
					raise ValueError
			except ValueError:
				errors.append(_("{0}: {1} is not a number.").format(column, text))
		elif field in DATES:
			try:
				values[field] = str(tables.read_datetime(text, date_order).date())
			except ValueError as exc:
				errors.append(f"{text}: {_(str(exc))}")
		else:
			if len(text) > (140 if meta.get_field(field).fieldtype == "Data" else 5000):
				errors.append(_("{0} is too long.").format(column))
			values[field] = text
	if not values.get("camera_name"):
		errors.append(_("{0} is missing.").format(_("Camera Name")))
	errors += _check_place_and_view(values)
	return values, errors


def _check_place_and_view(values: dict) -> list[str]:
	try:
		latitude, longitude = validate_pair(values.get("latitude"), values.get("longitude"))
	except ValueError as exc:
		return [_(str(exc))]
	has_point = latitude is not None and longitude is not None
	if has_point:
		values.setdefault("location_source", "Imported")
	if values.get("last_verified_on") and getdate(values["last_verified_on"]) > getdate():
		return [_("A verification date cannot be in the future.")]
	if values.get("fov_shape") == "Polygon":
		return [_("A table cannot hold a drawn view. Leave the view shape empty and draw it on the map.")]
	circle = values.get("fov_shape") == "360" or values.get("horizontal_fov_deg") == 360
	complete = values.get("view_range_m") and (
		circle or (values.get("horizontal_fov_deg") and "bearing_deg" in values)
	)
	if not (has_point and complete):
		return []
	try:
		fov.build_geometry(
			float(latitude),
			float(longitude),
			bearing=flt(values.get("bearing_deg")) % 360,
			width=360 if circle else values["horizontal_fov_deg"],
			view_range=values["view_range_m"],
			near_range=flt(values.get("near_range_m")),
		)
	except ValueError as exc:
		return [_(str(exc))]
	values.update(fov_enabled=1, fov_shape="360" if circle else "Wedge")
	values.setdefault("fov_source", "Imported")
	return []


def _check_cameras(content: str, mapping, date_order: str) -> dict:
	if not frappe.has_permission("Camera", "create"):
		frappe.throw(_("You do not have permission to create Cameras."), frappe.PermissionError)
	if date_order not in tables.DATE_ORDERS:
		frappe.throw(_("Choose the order of day and month."), frappe.ValidationError)
	header, rows = _read_file(content)
	mapping, missing = _mapping(header, _names(), mapping, ("camera_name",))
	checked, finder, names, serials = [], _Finder(), set(), set()
	for line, row in rows:
		values, errors = _camera_values(row, mapping, date_order, finder) if not missing else ({}, [])
		warnings, duplicate = [], False
		name, serial = fold(values.get("camera_name") or ""), fold(values.get("serial_number") or "")
		if name:
			duplicate = name in names or bool(find_same("Camera", {"camera_name": values["camera_name"]}))
			names.add(name)
		if serial:
			if serial in serials or find_same("Camera", {"serial_number": values["serial_number"]}):
				warnings.append(_("Another camera has the same serial number."))
			serials.add(serial)
		checked.append(
			{"line": line, "values": values, "errors": errors, "warnings": warnings, "duplicate": duplicate}
		)
	return {"header": header, "mapping": mapping, "missing": missing, "rows": checked}


def _summary(checked: dict) -> dict:
	from camera_archive_management.api.events import _summary as summary

	return {**summary(checked), "with_warnings": sum(bool(row["warnings"]) for row in checked["rows"])}


@frappe.whitelist(methods=["POST"])
@limit_per_user(30)
def preview_camera_import(content: str, mapping: str | dict | None = None, date_order: str = "YMD") -> dict:
	"""Check a CSV table and say what an import would do. Saves nothing."""
	return {
		**_summary(_check_cameras(content, mapping, date_order)),
		"fields": _labels("Camera", TABLE_FIELDS),
	}


@frappe.whitelist(methods=["POST"])
@limit_per_user(10)
def import_cameras(
	content: str,
	mapping: str | dict | None = None,
	date_order: str = "YMD",
	skip_errors: int | str | bool = 0,
) -> dict:
	"""Add the cameras of a checked table. Existing cameras are never changed."""
	checked = _check_cameras(content, mapping, date_order)
	if checked["missing"] or (
		any(row["errors"] for row in checked["rows"]) and not as_flag(skip_errors, "skip_errors")
	):
		frappe.throw(_("Correct the rows with errors, or choose to skip them."), frappe.ValidationError)
	names = []
	for row in checked["rows"]:
		if row["errors"] or row["duplicate"]:
			continue
		camera = frappe.get_doc(
			{"doctype": "Camera", "status": "Active", "camera_photos_json": "[]", **row["values"]}
		)
		camera.flags.no_hints = True
		camera.insert()
		names.append(camera.name)
	return {"created": len(names), "names": names[:200], "skipped": len(checked["rows"]) - len(names)}


@frappe.whitelist(methods=["GET"])
def camera_import_template() -> None:
	meta = frappe.get_meta("Camera")
	example = {
		"camera_name": "Gate 1",
		"status": "Active",
		"latitude": "31.9539",
		"longitude": "35.9106",
		"fov_shape": "Wedge",
		"bearing_deg": "90",
		"horizontal_fov_deg": "60",
		"view_range_m": "40",
	}
	content = tables.write_table(
		[meta.get_label(field) for field in TABLE_FIELDS],
		[[example.get(field, "") for field in TABLE_FIELDS]],
	)
	send_download(content, "cameras-template.csv")


@frappe.whitelist(methods=["GET"])
@limit_per_user(10)
def export_cameras(
	file_format: str = "csv",
	camera_status: str | None = "all",
	area: str | None = None,
	camera_type: str | None = None,
	importance: str | None = None,
	account: str | None = None,
	fov_state: str | None = None,
	include_demo: int | str | bool | None = 0,
) -> None:
	"""Download the cameras that match the filters, without connection data and credentials."""
	if not frappe.has_permission("Camera", "export"):
		frappe.throw(_("You do not have permission to export Cameras."), frappe.PermissionError)
	if file_format not in ("csv", "json", "geojson"):
		frappe.throw(_("Choose CSV, JSON or GeoJSON."), frappe.ValidationError)
	fields = [*TABLE_FIELDS, "fov_enabled", "fov_geometry", "data_completeness_pct"]
	rows = frappe.get_list(
		"Camera",
		filters=camera_filters(
			status=camera_status,
			area=area,
			camera_type=camera_type,
			importance=importance,
			account=account,
			fov_state=fov_state,
			include_demo=as_flag(include_demo, "include_demo"),
		),
		fields=["name", *fields],
		order_by="name asc",
		limit=MAX_EXPORT + 1,
	)
	if len(rows) > MAX_EXPORT:
		frappe.throw(
			_("An export can hold at most {0} cameras. Use more filters.").format(MAX_EXPORT),
			frappe.ValidationError,
		)
	if file_format == "csv":
		meta = frappe.get_meta("Camera")
		header = [meta.get_label(field) for field in TABLE_FIELDS]
		content = tables.write_table(header, [[_cell(row, field) for field in TABLE_FIELDS] for row in rows])
	else:
		for row in rows:
			row.fov_geometry = (
				json.loads(row.fov_geometry) if row.fov_geometry and cint(row.fov_enabled) else None
			)
		data = (
			_geojson(rows)
			if file_format == "geojson"
			else {"format": "cameras", "version": 1, "cameras": rows}
		)
		content = json.dumps(data, ensure_ascii=False, indent=1, default=str).encode("utf-8")
	file_name = f"cameras-{frappe.utils.today()}.{file_format}"
	log_access(
		"Export",
		_("Camera list ({0})").format(file_format.upper()),
		file_name=file_name,
		content=content,
		record_count=len(rows),
		details={
			"status": camera_status,
			"area": area,
			"camera_type": camera_type,
			"importance": importance,
			"account": account,
			"fov_state": fov_state,
		},
	)
	send_download(content, file_name)


def _cell(row, field: str):
	"""An unset number is empty in the table, so that an import does not read it as zero."""
	if field in ("bearing_deg", "horizontal_fov_deg", "view_range_m", "near_range_m") and not cint(
		row.fov_enabled
	):
		return row.get(field) or ""
	if field == "fov_shape" and (not cint(row.fov_enabled) or row.fov_shape == "Polygon"):
		return ""
	if field in NUMBERS and field != "bearing_deg":
		return row.get(field) or ""
	return row.get(field)


def _geojson(rows: list) -> dict:
	features = []
	for row in rows:
		properties = {key: value for key, value in row.items() if key != "fov_geometry"}
		try:
			latitude, longitude = validate_pair(row.latitude, row.longitude)
		except ValueError:
			latitude = longitude = None
		point = (
			{"type": "Point", "coordinates": [float(longitude), float(latitude)]}
			if latitude is not None and longitude is not None
			else None
		)
		features.append(
			{
				"type": "Feature",
				"id": row.name,
				"geometry": point,
				"properties": {**properties, "kind": "camera"},
			}
		)
		if row.fov_geometry:
			features.append(
				{
					"type": "Feature",
					"id": f"{row.name}-view",
					"geometry": row.fov_geometry,
					"properties": {
						"kind": "field_of_view",
						"camera": row.name,
						"camera_name": row.camera_name,
					},
				}
			)
	return {"type": "FeatureCollection", "features": features}


@frappe.whitelist(methods=["GET"])
def camera_card(camera: str) -> dict:
	"""Return the facts and the QR code of a printable identity card. The code only holds a link."""
	import io

	import pyqrcode

	from camera_archive_management.utils.database import stored_name

	doc = frappe.get_doc("Camera", stored_name("Camera", camera))
	doc.check_permission("read")
	url = frappe.utils.get_url_to_form("Camera", doc.name)
	buffer = io.BytesIO()
	pyqrcode.create(url, error="M").svg(buffer, scale=4, quiet_zone=2, xmldecl=False)
	facts = []
	for field in (
		"camera_name",
		"status",
		"camera_type",
		"city",
		"serial_number",
		"registration_code",
		"installation_date",
		"latitude",
		"longitude",
		"address",
		"mount_type",
		"mount_height_m",
	):
		if doc.get(field):
			df = doc.meta.get_field(field)
			facts.append(
				{
					"label": _(df.label),
					"value": display_value(field, doc.get(field))
					if field == "camera_type" or df.fieldtype == "Select"
					else str(doc.get(field)),
				}
			)
	if cint(doc.fov_enabled):
		view = (
			_("Drawn polygon")
			if doc.fov_shape == "Polygon"
			else f"{doc.horizontal_fov_deg:g}° · {doc.view_range_m:g} m"
		)
		if doc.fov_shape == "Wedge":
			view = f"{_(fov.compass_16(doc.bearing_deg))} {doc.bearing_deg:g}° · {view}"
		facts.append({"label": _("Field of View"), "value": view})
	return {"name": doc.name, "facts": facts, "url": url, "qr_svg": buffer.getvalue().decode("utf-8")}
