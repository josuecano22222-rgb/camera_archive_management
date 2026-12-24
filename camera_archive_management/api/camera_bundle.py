"""Permission-checked Camera bundle import/export with private File attachments."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import PurePosixPath

import frappe
from frappe import _

from camera_archive_management.utils.audit import log_access, send_download
from camera_archive_management.utils.camera_attachments import _read_frappe_file, readable_file
from camera_archive_management.utils.database import find_same, stored_name
from camera_archive_management.utils.files import is_safe_frappe_file_url

MAX_BUNDLE_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 501
SECRET_FIELDS = {"username", "password", "secondary_secret"}
SYSTEM_FIELDS = {
	"name",
	"owner",
	"creation",
	"modified",
	"modified_by",
	"docstatus",
	"idx",
	"doctype",
	"parent",
	"parentfield",
	"parenttype",
}


def build_camera_bundle(camera_name: str) -> bytes:
	"""Build a deterministic ZIP with non-restricted Camera fields and all attached Files."""
	camera = frappe.get_doc("Camera", stored_name("Camera", camera_name))
	camera.check_permission("read")
	data = {"doctype": "Camera"}
	for field in camera.meta.fields:
		if field.fieldname in SYSTEM_FIELDS or field.fieldname in SECRET_FIELDS or field.permlevel:
			continue
		value = camera.get(field.fieldname)
		if value is not None:
			data[field.fieldname] = value

	rows = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "Camera", "attached_to_name": camera.name, "is_folder": 0},
		fields=["name", "file_url", "file_name", "attached_to_field", "is_private"],
		order_by="file_url asc, creation asc, name asc",
		limit=0,
	)
	files = []
	seen_urls = set()
	payloads = []
	total_bytes = 0
	for index, row in enumerate(rows):
		if row.file_url in seen_urls:
			continue
		seen_urls.add(row.file_url)
		file_doc = frappe.get_doc("File", row.name)
		file_doc.check_permission("read")
		content = _read_frappe_file(file_doc)
		total_bytes += len(content)
		if total_bytes > MAX_UNPACKED_BYTES:
			frappe.throw(_("The Camera attachments exceed the bundle size limit."), frappe.ValidationError)
		path = f"attachments/{index:04d}.bin"
		files.append(
			{
				"source_url": row.file_url,
				"file_name": row.file_name,
				"attached_to_field": row.attached_to_field,
				"path": path,
				"sha256": hashlib.sha256(content).hexdigest(),
			}
		)
		payloads.append((path, content))

	manifest = {"format": "camera-archive-bundle", "version": 1, "camera": data, "attachments": files}
	buffer = io.BytesIO()
	with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
		archive.writestr("manifest.json", frappe.as_json(manifest, indent=None))
		for path, content in payloads:
			archive.writestr(path, content)
	result = buffer.getvalue()
	if len(result) > MAX_BUNDLE_BYTES:
		frappe.throw(
			_("The Camera bundle exceeds the {0} MB download limit.").format(
				MAX_BUNDLE_BYTES // (1024 * 1024)
			)
		)
	return result


def _read_bundle(content: bytes) -> tuple[dict, dict[str, bytes]]:
	if not content or len(content) > MAX_BUNDLE_BYTES:
		frappe.throw(
			_("The uploaded Camera bundle is empty or exceeds the size limit."), frappe.ValidationError
		)
	try:
		archive = zipfile.ZipFile(io.BytesIO(content))
	except (zipfile.BadZipFile, OSError):
		frappe.throw(_("The uploaded file is not a valid Camera bundle."), frappe.ValidationError)

	infos = archive.infolist()
	if len(infos) > MAX_ARCHIVE_ENTRIES:
		frappe.throw(_("The Camera bundle contains too many entries."), frappe.ValidationError)
	if sum(entry.file_size for entry in infos) > MAX_UNPACKED_BYTES:
		frappe.throw(_("The unpacked Camera bundle exceeds the size limit."), frappe.ValidationError)
	by_name = {}
	for entry in infos:
		path = PurePosixPath(entry.filename)
		file_type = (entry.external_attr >> 16) & 0o170000
		if (
			path.is_absolute()
			or ".." in path.parts
			or "\\" in entry.filename
			or "\x00" in entry.filename
			or entry.is_dir()
			or entry.flag_bits & 0x1
			or file_type not in (0, 0o100000)
		):
			frappe.throw(
				_("The Camera bundle contains an unsafe path or unsupported entry."), frappe.ValidationError
			)
		if entry.filename in by_name:
			frappe.throw(_("The Camera bundle contains duplicate paths."), frappe.ValidationError)
		by_name[entry.filename] = entry
	if "manifest.json" not in by_name or by_name["manifest.json"].file_size > 5 * 1024 * 1024:
		frappe.throw(_("The Camera bundle manifest is missing or too large."), frappe.ValidationError)

	try:
		manifest = json.loads(archive.read("manifest.json"))
	except (UnicodeDecodeError, json.JSONDecodeError, KeyError, RuntimeError, zipfile.BadZipFile):
		frappe.throw(_("The Camera bundle manifest is not valid JSON."), frappe.ValidationError)
	if (
		not isinstance(manifest, dict)
		or manifest.get("format") != "camera-archive-bundle"
		or manifest.get("version") != 1
	):
		frappe.throw(_("The Camera bundle format or version is not supported."), frappe.ValidationError)
	camera = manifest.get("camera")
	attachments = manifest.get("attachments")
	if not isinstance(camera, dict) or camera.get("doctype") != "Camera" or not isinstance(attachments, list):
		frappe.throw(_("The Camera bundle manifest is malformed."), frappe.ValidationError)
	if len(attachments) > 500:
		frappe.throw(_("The Camera bundle contains too many attachments."), frappe.ValidationError)

	files = {}
	seen_urls = set()
	for item in attachments:
		if not isinstance(item, dict):
			frappe.throw(_("A Camera bundle attachment record is malformed."), frappe.ValidationError)
		path = item.get("path")
		file_name = item.get("file_name")
		source_url = item.get("source_url")
		fieldname = item.get("attached_to_field")
		if not isinstance(path, str) or not path.startswith("attachments/") or path not in by_name:
			frappe.throw(_("A Camera bundle attachment is missing."), frappe.ValidationError)
		if (
			not isinstance(file_name, str)
			or not file_name.strip()
			or len(file_name) > 255
			or "/" in file_name
			or "\\" in file_name
			or "\x00" in file_name
		):
			frappe.throw(_("A Camera bundle attachment has an invalid file name."), frappe.ValidationError)
		if not is_safe_frappe_file_url(source_url) or source_url in seen_urls:
			frappe.throw(
				_("A Camera bundle attachment URL is invalid or duplicated."), frappe.ValidationError
			)
		seen_urls.add(source_url)
		if fieldname is not None and not isinstance(fieldname, str):
			frappe.throw(
				_("A Camera bundle attachment field reference is malformed."), frappe.ValidationError
			)
		checksum = item.get("sha256")
		if not isinstance(checksum, str) or len(checksum) != 64:
			frappe.throw(_("A Camera bundle attachment checksum is malformed."), frappe.ValidationError)
		try:
			payload = archive.read(path)
		except (KeyError, RuntimeError, zipfile.BadZipFile):
			frappe.throw(_("The Camera bundle attachment could not be read."), frappe.ValidationError)
		if hashlib.sha256(payload).hexdigest() != item.get("sha256"):
			frappe.throw(_("Camera bundle attachment checksum verification failed."), frappe.ValidationError)
		files[path] = payload
	if set(by_name) != {"manifest.json", *files}:
		frappe.throw(_("The Camera bundle contains unlisted files."), frappe.ValidationError)
	return manifest, files


def _available_camera_name(value: str | None) -> str | None:
	"""Avoid a unique-name collision when importing a bundle as a new Camera."""
	if not value:
		return value
	base = value.strip()
	candidate = base
	counter = 0
	while find_same("Camera", {"camera_name": candidate}):
		counter += 1
		suffix = " (imported)" if counter == 1 else f" (imported {counter})"
		candidate = f"{base[: 140 - len(suffix)].rstrip()}{suffix}"
	return candidate


def import_camera_bundle_content(content: bytes, camera_name: str | None = None) -> str:
	"""Create/update a Camera and its private Files from a validated bundle."""
	manifest, file_payloads = _read_bundle(content)
	values = manifest["camera"]
	if camera_name:
		camera = frappe.get_doc("Camera", stored_name("Camera", camera_name))
		camera.check_permission("write")
	else:
		if not frappe.has_permission("Camera", "create"):
			frappe.throw(_("You do not have permission to create Cameras."), frappe.PermissionError)
		camera = frappe.new_doc("Camera")

	allowed = {
		field.fieldname
		for field in camera.meta.fields
		if field.fieldname not in SYSTEM_FIELDS
		and field.fieldname not in SECRET_FIELDS
		and not field.permlevel
	}
	attach_fields = {
		field.fieldname for field in camera.meta.fields if field.fieldtype in {"Attach", "Attach Image"}
	}
	for item in manifest["attachments"]:
		if item.get("attached_to_field") not in attach_fields | {None}:
			frappe.throw(_("A Camera bundle references an unknown attachment field."), frappe.ValidationError)
	for key, value in values.items():
		if key in allowed:
			camera.set(key, value)
	if camera.is_new():
		camera.camera_name = _available_camera_name(camera.camera_name)
	for field in SECRET_FIELDS:
		# Never accept credentials embedded in a portable attachment bundle.
		if not camera_name:
			camera.set(field, None)

	# Clear attachment references while the target is created so File rows can be
	# linked only after its stable name exists. Preserve their values for remapping.
	original_references = {field: camera.get(field) for field in attach_fields if camera.get(field)}
	gallery_value = camera.get("camera_photos_json")
	try:
		gallery = json.loads(gallery_value or "[]")
	except (TypeError, json.JSONDecodeError):
		gallery = []
	for field in original_references:
		camera.set(field, None)
	camera.camera_photos_json = "[]"
	camera.primary_image = None
	# The bundle sets the area, account and other links, so it can put the Camera out of the user's reach.
	camera.check_permission("create" if camera.is_new() else "write")
	if camera.is_new():
		camera.insert(ignore_permissions=True)
	else:
		camera.save(ignore_permissions=True)

	url_map = {}
	for item in manifest["attachments"]:
		file_name = item["file_name"]
		path = item["path"]
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"content": file_payloads[path],
				"is_private": 1,
				"attached_to_doctype": "Camera",
				"attached_to_name": camera.name,
				"attached_to_field": item.get("attached_to_field"),
			}
		)
		file_doc.insert(ignore_permissions=True)
		source_url = item["source_url"]
		url_map[source_url] = file_doc.file_url

	for field, old_url in original_references.items():
		if old_url not in url_map:
			frappe.throw(
				_("The Camera bundle is missing an attachment referenced by field {0}.").format(field),
				frappe.ValidationError,
			)
		camera.set(field, url_map[old_url])
	if isinstance(gallery, list):
		for item in gallery:
			if isinstance(item, dict) and item.get("url"):
				if item["url"] not in url_map:
					frappe.throw(
						_("The Camera bundle is missing a gallery attachment."), frappe.ValidationError
					)
				item["url"] = url_map[item["url"]]
	camera.camera_photos_json = json.dumps(gallery, ensure_ascii=False, separators=(",", ":"))
	camera.save(ignore_permissions=True)
	return camera.name


@frappe.whitelist(methods=["GET"])
def export_camera_bundle(camera_name: str) -> None:
	"""Download a portable bundle; secret credential values are intentionally excluded."""
	if not frappe.has_permission("Camera", "export"):
		frappe.throw(_("You do not have permission to export Cameras."), frappe.PermissionError)
	content = build_camera_bundle(camera_name)
	file_name = "camera-archive-bundle.zip"
	log_access(
		"Export",
		_("Camera bundle"),
		reference=("Camera", stored_name("Camera", camera_name)),
		file_name=file_name,
		content=content,
		record_count=1,
	)
	send_download(content, file_name)


@frappe.whitelist(methods=["POST"])
def import_camera_bundle(file_url: str, camera_name: str | None = None) -> dict:
	"""Import an uploaded private Frappe File bundle into a new or existing Camera."""
	if not is_safe_frappe_file_url(file_url) or not file_url.startswith("/private/files/"):
		frappe.throw(_("Upload the bundle as a private Frappe File first."), frappe.ValidationError)
	# A bundle that was uploaded before has a second File row with the same URL and content.
	rows = frappe.get_all("File", filters={"file_url": file_url, "is_private": 1}, fields=["name"], limit=0)
	if not rows:
		frappe.throw(_("The uploaded private bundle File is missing or ambiguous."), frappe.ValidationError)

	file_doc = readable_file(rows)
	name = import_camera_bundle_content(_read_frappe_file(file_doc), camera_name)
	return {"camera": name}
