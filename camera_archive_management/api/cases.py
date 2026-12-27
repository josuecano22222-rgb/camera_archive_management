"""Incident cases: collect exhibits, show their timeline and export a bundle that proves its content."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile

import frappe
from frappe import _
from frappe.utils import escape_html, now_datetime

from camera_archive_management.utils.audit import log_access, send_download
from camera_archive_management.utils.camera_attachments import _read_frappe_file, readable_file
from camera_archive_management.utils.camera_filters import text_list
from camera_archive_management.utils.database import stored_name
from camera_archive_management.utils.limits import limit_per_user
from camera_archive_management.utils.localization import display_value

MAX_BUNDLE_BYTES = 200 * 1024 * 1024
CAMERA_FIELDS = (
	"camera_name",
	"status",
	"camera_type",
	"city",
	"serial_number",
	"latitude",
	"longitude",
	"address",
	"fov_enabled",
	"fov_shape",
	"bearing_deg",
	"horizontal_fov_deg",
	"view_range_m",
	"fov_source",
	"fov_confidence",
	"last_verified_on",
)
EVENT_FIELDS = (
	"camera",
	"motion_type",
	"detected_at",
	"docstatus",
	"importance",
	"confidence",
	"event_source",
	"vehicle",
	"vehicle_color",
	"person_count",
	"subject_description",
	"reference_no",
	"track_id",
	"notes",
	"camera_name_snapshot",
	"administrative_area_snapshot",
	"address_snapshot",
	"latitude_snapshot",
	"longitude_snapshot",
)


def _case(name: str, action: str = "read"):
	doc = frappe.get_doc("Camera Incident Case", stored_name("Camera Incident Case", name))
	doc.check_permission(action)
	return doc


@frappe.whitelist(methods=["GET"])
def case_timeline(case: str) -> dict:
	"""Return the exhibits in order of time, with what each event recorded."""
	doc = _case(case)
	names = [row.motion_event for row in doc.exhibits if row.motion_event]
	events = (
		{
			row.name: row
			for row in frappe.get_list(
				"Motion Event", filters={"name": ["in", names]}, fields=["name", *EVENT_FIELDS], limit=0
			)
		}
		if names
		else {}
	)
	entries = []
	for row in doc.exhibits:
		event = events.get(row.motion_event)
		entries.append(
			{
				"exhibit_label": row.exhibit_label,
				"motion_event": row.motion_event or "",
				"camera": row.camera or "",
				"detected_at": row.detected_at,
				"note": row.note or "",
				"event": event,
				"cancelled": bool(event and event.docstatus == 2),
			}
		)
	entries.sort(
		key=lambda row: (row["detected_at"] is None, str(row["detected_at"] or ""), row["exhibit_label"])
	)
	return {"case": doc.name, "entries": entries}


@frappe.whitelist(methods=["POST"])
def add_exhibits(case: str, events: str | list | None = None, cameras: str | list | None = None) -> dict:
	"""Add records that the user chose. Records that are already in the case are left as they are."""
	doc = _case(case, "write")
	events, cameras = text_list(events), text_list(cameras)
	if not events + cameras:
		frappe.throw(_("Choose at least one event or camera."), frappe.ValidationError)
	present = {row.motion_event for row in doc.exhibits} | {
		row.camera for row in doc.exhibits if not row.motion_event
	}
	added = 0
	for field, names in (("motion_event", events), ("camera", cameras)):
		for name in dict.fromkeys(names):
			if name not in present:
				doc.append("exhibits", {field: name})
				added += 1
	if added:
		doc.save()
	return {"case": doc.name, "added": added}


def build_case_bundle(case: str) -> tuple[bytes, dict]:
	"""Return a ZIP with the case, its exhibits and their files, and the manifest with all checksums."""
	doc = _case(case)
	if not frappe.has_permission("Camera Incident Case", "export"):
		frappe.throw(_("You do not have permission to export cases."), frappe.PermissionError)
	entries = case_timeline(doc.name)["entries"]
	hidden = [row["exhibit_label"] for row in entries if row["motion_event"] and not row["event"]]
	if hidden:
		# A bundle must not look complete when it is not.
		frappe.throw(
			_("You may not read these exhibits, so the case cannot be exported: {0}").format(
				", ".join(hidden)
			),
			frappe.PermissionError,
		)
	cameras = {}
	for name in sorted({row["camera"] for row in entries if row["camera"]}):
		camera = frappe.get_doc("Camera", name)
		camera.check_permission("read")
		cameras[name] = {field: camera.get(field) for field in CAMERA_FIELDS}
		cameras[name]["fov_geometry"] = frappe.parse_json(camera.fov_geometry) if camera.fov_enabled else None
	data = {
		"case": {
			field: doc.get(field)
			for field in (
				"name",
				"title",
				"status",
				"severity",
				"case_owner",
				"city",
				"date_from",
				"date_to",
				"description",
				"legal_hold",
				"legal_hold_reason",
			)
		},
		"exhibits": entries,
		"cameras": cameras,
	}
	exported = {"exported_by": frappe.session.user, "exported_at": str(now_datetime())}
	files = [("case.json", frappe.as_json({**data, **exported}).encode("utf-8"))]
	attachments, total = _attachments(doc, entries), 0
	listed = []
	for path, label, file_doc in attachments:
		content = _read_frappe_file(file_doc)
		total += len(content)
		if total > MAX_BUNDLE_BYTES:
			frappe.throw(_("The files of this case exceed the bundle size limit."), frappe.ValidationError)
		files.append((path, content))
		listed.append((path, label, hashlib.sha256(content).hexdigest()))
	files.append(("report.html", _report(data, exported, listed).encode("utf-8")))
	manifest = {
		"format": "camera-archive-case",
		"version": 1,
		"case": doc.name,
		**exported,
		"files": [
			{"path": path, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
			for path, content in files
		],
	}
	checksums = "".join(f"{row['sha256']}  {row['path']}\n" for row in manifest["files"])
	buffer = io.BytesIO()
	with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
		archive.writestr("manifest.json", frappe.as_json(manifest))
		# ``sha256sum -c SHA256SUMS`` checks the bundle without this app.
		archive.writestr("SHA256SUMS", checksums)
		for path, content in files:
			archive.writestr(path, content)
	return buffer.getvalue(), manifest


def _attachments(doc, entries: list) -> list[tuple]:
	"""Files of the case, its events and its cameras that the user may read, each once."""
	sources = [("Camera Incident Case", doc.name, "case")]
	sources += [
		("Motion Event", row["motion_event"], row["exhibit_label"]) for row in entries if row["motion_event"]
	]
	sources += [
		("Camera", row["camera"], row["exhibit_label"])
		for row in entries
		if row["camera"] and not row["motion_event"]
	]
	result, seen = [], set()
	for doctype, name, label in sources:
		for row in frappe.get_all(
			"File",
			filters={"attached_to_doctype": doctype, "attached_to_name": name, "is_folder": 0},
			fields=["name", "file_url", "file_name"],
			order_by="creation asc, name asc",
			limit=0,
		):
			if row.file_url in seen or not (row.file_url or "").startswith(("/files/", "/private/files/")):
				continue
			seen.add(row.file_url)
			safe = re.sub(r"[^\w.\-]+", "_", row.file_name or "file").strip("._") or "file"
			folder = re.sub(r"[^\w\-]+", "_", label)
			result.append(
				(f"files/{folder}/{len(result) + 1:03d}-{safe[-120:]}", label, readable_file([row]))
			)
	return result


def _report(data: dict, exported: dict, files: list) -> str:
	"""One page without scripts or outside links. A browser can print it or save it as PDF."""
	case = data["case"]

	def row(label: str, value) -> str:
		return f"<tr><th>{escape_html(_(label))}</th><td>{escape_html(str(value))}</td></tr>" if value else ""

	exhibits = ""
	for entry in data["exhibits"]:
		event = entry["event"] or {}
		camera = data["cameras"].get(entry["camera"], {})
		exhibits += (
			f"<h3>{escape_html(entry['exhibit_label'])}"
			+ (f" <em>({escape_html(_('Cancelled'))})</em>" if entry["cancelled"] else "")
			+ "</h3><table>"
			+ row("Detected At", entry["detected_at"])
			+ row("Motion Event", entry["motion_event"])
			+ row(
				"Camera",
				f"{event.get('camera_name_snapshot') or camera.get('camera_name') or ''} ({entry['camera']})",
			)
			+ row("Motion Type", display_value("motion_type", event.get("motion_type")))
			+ row("Address", event.get("address_snapshot") or camera.get("address"))
			+ row(
				"Coordinates",
				", ".join(
					value
					for value in (
						event.get("latitude_snapshot") or camera.get("latitude"),
						event.get("longitude_snapshot") or camera.get("longitude"),
					)
					if value
				),
			)
			+ row("Vehicle", event.get("vehicle"))
			+ row("Vehicle Color", event.get("vehicle_color"))
			+ row("Person Count", event.get("person_count"))
			+ row("Subject Description", event.get("subject_description"))
			+ row("Confidence", display_value("confidence", event.get("confidence")))
			+ row("Track ID", event.get("track_id"))
			+ row("Notes", event.get("notes"))
			+ row("Exhibit Note", entry["note"])
			+ "</table>"
		)
	listed = "".join(
		f"<tr><td>{escape_html(label)}</td><td>{escape_html(path)}</td><td><code>{checksum}</code></td></tr>"
		for path, label, checksum in files
	)
	rtl = frappe.local.lang in ("ar", "he", "fa", "ur")
	description = frappe.utils.strip_html(case["description"] or "")
	return f"""<!doctype html>
<html lang="{escape_html(frappe.local.lang or "en")}" dir="{"rtl" if rtl else "ltr"}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape_html(case["name"])}</title><style>
body{{font:14px/1.5 sans-serif;max-width:900px;margin:2em auto;padding:0 1em}}
table{{border-collapse:collapse;width:100%;margin-bottom:1em}}
th,td{{border:1px solid #bbb;padding:4px 8px;text-align:start;vertical-align:top}}th{{width:30%}}
code{{font-size:11px;word-break:break-all}}h3{{break-after:avoid}}table{{break-inside:avoid}}
</style></head><body>
<h1>{escape_html(case["title"])}</h1><table>
{row("Case", case["name"])}{row("Status", display_value("case_status", case["status"]))}{row("Severity", display_value("severity", case["severity"]))}
{row("Case Owner", case["case_owner"])}{row("City", case.get("city") or "")}{row("From", case["date_from"])}{row("To", case["date_to"])}
{row("Description", description)}{row("Legal Hold", case["legal_hold_reason"] if case["legal_hold"] else "")}
{row("Exported By", exported["exported_by"])}{row("Exported At", exported["exported_at"])}</table>
<h2>{escape_html(_("Exhibits"))}</h2>{exhibits}
<h2>{escape_html(_("Files"))}</h2><table>{listed}</table>
</body></html>"""


@frappe.whitelist(methods=["GET"])
@limit_per_user(10)
def export_case(case: str) -> None:
	"""Download the bundle, and write who took it to the export log."""
	content, manifest = build_case_bundle(case)
	file_name = f"{manifest['case']}.zip"
	log_access(
		"Export",
		_("Case bundle"),
		reference=("Camera Incident Case", manifest["case"]),
		file_name=file_name,
		content=content,
		record_count=len(manifest["files"]),
		details={"files": manifest["files"]},
	)
	send_download(content, file_name)


@frappe.whitelist(methods=["GET"])
@limit_per_user(10)
def case_report(case: str) -> dict:
	"""Return the report alone, for printing or saving as PDF from the browser."""
	content, manifest = build_case_bundle(case)
	html = zipfile.ZipFile(io.BytesIO(content)).read("report.html")
	log_access(
		"Export",
		_("Case report"),
		reference=("Camera Incident Case", manifest["case"]),
		content=html,
		record_count=1,
	)
	return {"html": html.decode("utf-8")}
