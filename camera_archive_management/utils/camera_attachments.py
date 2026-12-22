"""Central Camera attachment policy built on Frappe's native File folders and links.

Files remain at Frappe's supported /private/files/<file_name> URLs. The File.folder
hierarchy supplies the application/camera organization without inventing disk paths
or bypassing File's native write, permission, hashing, and delete lifecycle.
"""

from __future__ import annotations

import hashlib
import json
import re
from contextlib import contextmanager
from functools import partial
from pathlib import PurePosixPath

import frappe
from frappe import _

from camera_archive_management.utils.files import is_safe_frappe_file_url

APP_FOLDER = "Camera Archive Management"
ROOT_FOLDER = f"Home/{APP_FOLDER}"
MAX_FOLDER_TOKEN = 48
# Folder names of version 2.2.0: ``<IP address or email>--<Camera ID>-<hash>``.
_LABEL_WITH_ADDRESS = re.compile(r".+--(.+-[0-9a-f]{8})")


def _folder_token(value: str) -> str:
	value = (value or "").strip()
	value = re.sub(r"[^A-Za-z0-9._@+-]+", "-", value).strip(".-")
	return (value or "camera")[:MAX_FOLDER_TOKEN]


def camera_folder_label(camera_name: str) -> str:
	"""Name the folder by Camera ID, with a stable hash against sanitized-name collisions.

	Every Desk user can list folders, so the name must not contain the camera's IP address or email.
	"""
	name = _folder_token(str(camera_name))[:40]
	suffix = hashlib.sha256(str(camera_name).encode("utf-8")).hexdigest()[:8]
	return f"{name}-{suffix}"


def camera_folder_path(camera_name: str) -> str:
	"""Return the record name of the folder. Frappe names a folder by its path."""
	return f"{ROOT_FOLDER}/{camera_folder_label(camera_name)}"


def _ensure_folder(path: str) -> str:
	if not frappe.db.exists("File", path):
		parent, _separator, file_name = path.rpartition("/")
		frappe.get_doc({"doctype": "File", "file_name": file_name, "folder": parent, "is_folder": 1}).insert(
			ignore_permissions=True, ignore_if_duplicate=True
		)
	return path


def ensure_camera_folder(camera) -> str:
	"""Create the native File folder ``Home/App/CameraID-hash`` if absent."""
	_ensure_folder(ROOT_FOLDER)
	return _ensure_folder(camera_folder_path(camera.name))


def _is_private_url(url: str) -> bool:
	return url.startswith("/private/files/")


def _delete_public_blob_if_unreferenced(url: str) -> None:
	if not url.startswith("/files/") or frappe.db.exists("File", {"file_url": url}):
		return
	from frappe.utils.file_manager import delete_file

	delete_file(url)


def _schedule_public_blob_cleanup(url: str) -> None:
	if not url.startswith("/files/"):
		return
	callback = partial(_delete_public_blob_if_unreferenced, url)
	frappe.db.after_commit.add(callback)
	frappe.db.after_rollback.add(callback)


def readable_file(rows: list):
	"""Return the first of these File rows that the user may read.

	Frappe stores identical content once: every record that uses it has its own File row with the same
	URL. As in Frappe's download check, one readable row is enough.
	"""
	file_doc = None
	for row in rows:
		file_doc = frappe.get_doc("File", row.name)
		if file_doc.has_permission("read"):
			return file_doc
	if file_doc:
		file_doc.check_permission("read")
	return None


def _read_frappe_file(file_doc) -> bytes:
	if file_doc.is_remote_file:
		frappe.throw(_("Remote URLs cannot be used as Camera attachments."), frappe.ValidationError)
		return b""
	content = file_doc.get_content()
	return content.encode("utf-8") if isinstance(content, str) else content


def _create_private_file(camera, file_name: str, content: bytes, attached_to_field: str | None = None):
	new_file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": file_name,
			"content": content,
			"is_private": 1,
			"attached_to_doctype": "Camera",
			"attached_to_name": camera.name,
			"attached_to_field": attached_to_field,
			"folder": ensure_camera_folder(camera),
		}
	)
	new_file.flags.camera_doc = camera
	new_file.insert(ignore_permissions=True)
	if not new_file.is_private or not _is_private_url(new_file.file_url):
		frappe.throw(_("Camera attachments must be stored as private Frappe Files."), frappe.ValidationError)
	if hashlib.sha256(_read_frappe_file(new_file)).digest() != hashlib.sha256(content).digest():
		frappe.throw(
			_("Camera attachment verification failed; the original file was retained."),
			frappe.ValidationError,
		)
	return new_file


def _private_copy(camera, source, attached_to_field: str | None = None):
	"""Create a private File record with native lifecycle; never overwrite an existing blob."""
	if not frappe.flags.in_migrate and not frappe.flags.in_install:
		source.check_permission("read")
	content = _read_frappe_file(source)
	return _create_private_file(camera, source.file_name or "camera-attachment", content, attached_to_field)


def _camera_reference_fields(camera) -> list[str]:
	return [
		field.fieldname
		for field in camera.meta.fields
		if field.fieldtype in {"Attach", "Attach Image"} and camera.get(field.fieldname)
	]


def _gallery_urls(camera) -> list[str]:
	try:
		photos = json.loads(camera.get("camera_photos_json") or "[]")
	except (TypeError, json.JSONDecodeError):
		return []
	if not isinstance(photos, list):
		return []
	return [photo.get("url") for photo in photos if isinstance(photo, dict) and photo.get("url")]


def _replace_camera_url(camera, old_url: str, new_url: str, *, persist: bool) -> None:
	changed_fields = set()
	for fieldname in _camera_reference_fields(camera):
		if camera.get(fieldname) == old_url:
			camera.set(fieldname, new_url)
			changed_fields.add(fieldname)

	try:
		photos = json.loads(camera.get("camera_photos_json") or "[]")
	except (TypeError, json.JSONDecodeError):
		photos = None
	if isinstance(photos, list):
		changed = False
		for photo in photos:
			if isinstance(photo, dict) and photo.get("url") == old_url:
				photo["url"] = new_url
				changed = True
		if changed:
			photos = _merge_same_url(photos)
			camera.camera_photos_json = json.dumps(photos, ensure_ascii=False, separators=(",", ":"))
			changed_fields.add("camera_photos_json")

	if persist and changed_fields:
		for fieldname in changed_fields:
			frappe.db.set_value(
				"Camera", camera.name, fieldname, camera.get(fieldname), update_modified=False
			)


def _merge_same_url(photos: list[dict]) -> list[dict]:
	"""Keep one entry per URL: a public and a private copy of one image become the same File."""
	merged = {}
	for photo in photos:
		kept = merged.setdefault(photo.get("url"), photo)
		kept["is_primary"] = bool(kept.get("is_primary") or photo.get("is_primary"))
	for index, photo in enumerate(merged.values()):
		photo["sort_order"] = index
	return list(merged.values())


def _file_rows(url: str) -> list:
	return frappe.get_all(
		"File",
		filters={"file_url": url, "is_folder": 0},
		fields=[
			"name",
			"file_url",
			"file_name",
			"folder",
			"is_private",
			"content_hash",
			"attached_to_doctype",
			"attached_to_name",
			"attached_to_field",
		],
		order_by="creation asc, name asc",
		limit=0,
	)


def _ensure_reference(camera, url: str, fieldname: str | None, *, persist: bool) -> None:
	if not is_safe_frappe_file_url(url):
		frappe.throw(_("Camera attachments must use a local Frappe file URL."), frappe.ValidationError)

	rows = _file_rows(url)
	camera_rows = [
		row for row in rows if row.attached_to_doctype == "Camera" and row.attached_to_name == camera.name
	]
	# The same image uploaded twice to one Camera gives two rows with this URL.
	private_row = next((row for row in camera_rows if row.is_private), None)
	if private_row:
		if fieldname and not any(row.attached_to_field == fieldname for row in camera_rows):
			frappe.db.set_value(
				"File", private_row.name, "attached_to_field", fieldname, update_modified=False
			)
		return

	if not rows:
		frappe.throw(
			_(
				"Camera attachment {0} has no Frappe File record. Upload it through Frappe or use a Camera bundle import."
			).format(PurePosixPath(url).name),
			frappe.ValidationError,
		)
	if len({row.content_hash for row in rows if row.content_hash}) > 1:
		frappe.throw(
			_("Conflicting Frappe File records use the same Camera attachment URL."), frappe.ValidationError
		)

	private_file = _private_copy(camera, readable_file(camera_rows or rows), fieldname)
	_replace_camera_url(camera, url, private_file.file_url, persist=persist)

	# Remove only File records owned by this Camera, and only after the new private
	# blob and all Camera references have been verified. Other documents keep theirs.
	for row in camera_rows:
		frappe.delete_doc("File", row.name, ignore_permissions=True, force=True)
	_schedule_public_blob_cleanup(url)


@contextmanager
def _skip_unusable_file_in_patch(camera, url: str):
	"""Log a photo whose File row or file on disk is gone, instead of stopping the upgrade.

	Versions before 2.2 kept the reference when a user deleted the File of a photo. Nothing is lost by
	leaving it as it is: these errors are raised before any reference or File row changes.
	"""
	try:
		yield
	except (frappe.ValidationError, OSError):
		if not frappe.flags.in_patch:
			raise
		frappe.log_error(
			title="Camera attachment could not be organized",
			message=f"{url}\n\n{frappe.get_traceback()}",
			reference_doctype="Camera",
			reference_name=camera.name,
		)


def prepare_camera_attachment_references(camera) -> None:
	"""Attach/privatize referenced Attach fields and gallery images before validation."""
	if not camera.name:
		return
	urls = {}
	for fieldname in _camera_reference_fields(camera):
		urls[camera.get(fieldname)] = fieldname
	for url in _gallery_urls(camera):
		urls.setdefault(url, None)
	for url, fieldname in urls.items():
		with _skip_unusable_file_in_patch(camera, url):
			_ensure_reference(camera, url, fieldname, persist=not camera.is_new())


def prepare_camera_file(file_doc, method=None) -> None:
	"""Enforce private storage and the native Camera folder for every File insert/update."""
	if file_doc.is_folder:
		return
	before = file_doc.get_doc_before_save()
	if (
		before
		and before.attached_to_doctype == "Camera"
		and (
			file_doc.attached_to_doctype != "Camera"
			or file_doc.attached_to_name != before.attached_to_name
			or file_doc.file_url != before.file_url
		)
	):
		handle_camera_file_trash(before)
	if file_doc.attached_to_doctype != "Camera":
		if before and before.attached_to_doctype == "Camera":
			# Keep a moved/unlinked Camera File in Frappe's shared attachments folder;
			# never leave it in the old Camera's application folder.
			folder = frappe.db.get_value(
				"File", {"is_folder": 1, "file_name": "Attachments", "folder": "Home"}, "name"
			)
			if folder:
				file_doc.folder = folder
		return

	camera = file_doc.flags.get("camera_doc")
	if not camera:
		if not file_doc.attached_to_name or not frappe.db.exists("Camera", file_doc.attached_to_name):
			frappe.throw(
				_("A Camera attachment must reference an existing Camera record."), frappe.ValidationError
			)
		camera = frappe.get_doc("Camera", file_doc.attached_to_name)
	if not frappe.flags.in_patch and not frappe.flags.in_migrate and not file_doc.flags.ignore_permissions:
		camera.check_permission("write")
	file_doc.is_private = 1
	file_doc.folder = ensure_camera_folder(camera)

	if file_doc.file_url and not is_safe_frappe_file_url(file_doc.file_url):
		frappe.throw(
			_("Remote URLs cannot be attached to a Camera; upload a private Frappe File."),
			frappe.ValidationError,
		)

	if file_doc.file_url and not _is_private_url(file_doc.file_url):
		if file_doc.is_new():
			# New File records referencing a public blob must be copied through the
			# native writer as private content; never just flip the URL's access mode.
			old_url = file_doc.file_url
			source_rows = _file_rows(old_url)
			if source_rows:
				source = frappe.get_doc("File", source_rows[0].name)
				if not frappe.flags.in_patch and not frappe.flags.in_migrate and not frappe.flags.in_install:
					source.check_permission("read")
				content = _read_frappe_file(source)
			else:
				# Frappe only reads a public file through a record that is marked public.
				file_doc.is_private = 0
				content = _read_frappe_file(file_doc)
			file_doc.is_private = 1
			file_doc.file_url = ""
			file_doc.content = content
			file_doc.flags.copy_from_existing_file = False
			# The File controller's before_insert hook runs before doc_events and may
			# already have written an initial public upload. Re-run its native writer
			# now that private mode is set, then discard the public blob after commit
			# only if no File row references it.
			file_doc.save_file(content=content)
			other_rows = frappe.get_all(
				"File",
				filters={"file_url": old_url},
				fields=["name"],
				limit=1,
			)
			if not other_rows:
				_schedule_public_blob_cleanup(old_url)
		else:
			# For existing File rows let Frappe's native privacy-change lifecycle
			# atomically move the blob and update every legitimate reference.
			file_doc.is_private = 1


def on_camera_rename(camera, method=None, old=None, new=None, merge=False) -> None:
	"""Move the photos to the folder of the new Camera ID."""
	sync_camera_attachments(camera)
	_delete_folder_if_empty(camera_folder_path(old))


def on_camera_update(camera, method=None) -> None:
	"""Post-save policy for normal requests; migration has its own explicit patch."""
	if frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_install:
		return
	# Not only with the first photo: of several uploads at the same time, one would create the folder
	# and the database would refuse the others.
	ensure_camera_folder(camera)
	sync_camera_attachments(camera)


def sync_camera_attachments(camera, method=None) -> None:
	"""Repair folders and privatize legacy File rows without deleting unreferenced uploads."""
	prepare_camera_attachment_references(camera)
	rows = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "Camera", "attached_to_name": camera.name, "is_folder": 0},
		fields=["name", "file_url", "file_name", "folder", "is_private", "attached_to_field"],
		order_by="creation asc, name asc",
		limit=0,
	)
	folder = ensure_camera_folder(camera) if rows else None
	left_folders = set()
	for row in rows:
		if row.is_private:
			if row.folder != folder:
				frappe.db.set_value("File", row.name, "folder", folder, update_modified=False)
				left_folders.add(row.folder)
			continue
		with _skip_unusable_file_in_patch(camera, row.file_url):
			old_file = frappe.get_doc("File", row.name)
			new_file = _private_copy(camera, old_file, row.attached_to_field)
			_replace_camera_url(camera, row.file_url, new_file.file_url, persist=True)
			frappe.delete_doc("File", row.name, ignore_permissions=True, force=True)
			_schedule_public_blob_cleanup(row.file_url)

	# Removed gallery/Attach references intentionally retain their native File rows.
	for left_folder in left_folders:
		_delete_folder_if_empty(left_folder)


def handle_camera_file_trash(file_doc, method=None) -> None:
	"""Remove stale gallery/Attach references when a native Camera File is deleted."""
	if file_doc.attached_to_doctype != "Camera" or not file_doc.attached_to_name:
		return
	_schedule_public_blob_cleanup(file_doc.file_url)
	if not frappe.db.exists("Camera", file_doc.attached_to_name):
		return
	remaining = frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": "Camera",
			"attached_to_name": file_doc.attached_to_name,
			"file_url": file_doc.file_url,
			"name": ["!=", file_doc.name],
		},
		fields=["name"],
		limit=1,
	)
	if remaining:
		return

	camera = frappe.get_doc("Camera", file_doc.attached_to_name)
	for field in _camera_reference_fields(camera):
		if camera.get(field) == file_doc.file_url:
			camera.set(field, None)
			frappe.db.set_value("Camera", camera.name, field, None, update_modified=False)
	try:
		gallery = json.loads(camera.camera_photos_json or "[]")
	except (TypeError, json.JSONDecodeError):
		gallery = []
	if any(isinstance(item, dict) and item.get("url") == file_doc.file_url for item in gallery):
		gallery = [
			item for item in gallery if isinstance(item, dict) and item.get("url") != file_doc.file_url
		]
		if gallery and not any(item.get("is_primary") for item in gallery):
			gallery[0]["is_primary"] = True
		for index, item in enumerate(gallery):
			item["sort_order"] = index
		updated = json.dumps(gallery, ensure_ascii=False, separators=(",", ":"))
		camera.camera_photos_json = updated
		frappe.db.set_value("Camera", camera.name, "camera_photos_json", updated, update_modified=False)
		primary = next((item.get("url") for item in gallery if item.get("is_primary")), None)
		camera.primary_image = primary
		frappe.db.set_value("Camera", camera.name, "primary_image", primary, update_modified=False)


def _delete_folder_if_empty(folder: str | None) -> None:
	"""Remove one per-Camera folder when nothing is left in it. Every other folder stays."""
	if not folder or folder.rpartition("/")[0] != ROOT_FOLDER:
		return
	if frappe.db.exists("File", folder) and not frappe.db.exists("File", {"folder": folder}):
		frappe.delete_doc("File", folder, ignore_permissions=True, force=True)


def cleanup_empty_camera_folders(doc, method=None) -> None:
	"""Remove the per-Camera folder that a deleted File or a deleted Camera without photos leaves empty.

	This hook runs for every File on the site, so it looks at the folder of that record only.
	"""
	_delete_folder_if_empty(camera_folder_path(doc.name) if doc.doctype == "Camera" else doc.folder)


def rename_camera_folders() -> int:
	"""Rename folders of version 2.2.0, which started with the camera's IP address or email.

	Folder rows and the ``folder`` of the File rows inside change. File URLs, files on disk and
	attachments stay as they are. Empty folders with such a name are removed. Returns the number of
	folders that lost their old name.
	"""
	folders = frappe.get_all(
		"File", filters={"is_folder": 1, "folder": ROOT_FOLDER}, fields=["name", "file_name"], limit=0
	)
	content = {}
	for row in frappe.get_all(
		"File",
		filters={"folder": ["like", f"{ROOT_FOLDER}/%"]},
		fields=["name", "folder", "attached_to_doctype", "attached_to_name"],
		limit=0,
	):
		content.setdefault(row.folder, []).append(row)

	File = frappe.qb.DocType("File")
	paths = {folder.name for folder in folders}
	renamed, obsolete = 0, []
	for folder in folders:
		rows = content.get(folder.name, [])
		label = _label_without_address(folder.file_name, rows)
		path = f"{ROOT_FOLDER}/{label}"
		if path == folder.name:
			continue
		names = [row.name for row in rows]
		for offset in range(0, len(names), 500):
			chunk = {"name": ["in", names[offset : offset + 500]]}
			frappe.db.set_value("File", chunk, "folder", path, update_modified=False)
		if not rows or path in paths:
			obsolete.append(folder.name)
		else:
			frappe.qb.update(File).set(File.name, path).set(File.file_name, label).where(
				File.name == folder.name
			).run()
			paths.add(path)
		renamed += 1
	for offset in range(0, len(obsolete), 500):
		frappe.db.delete("File", {"name": ["in", obsolete[offset : offset + 500]], "is_folder": 1})
	return renamed


def _label_without_address(label: str, rows: list) -> str:
	camera = next((row.attached_to_name for row in rows if row.attached_to_doctype == "Camera"), None)
	if camera:
		return camera_folder_label(camera)
	with_address = _LABEL_WITH_ADDRESS.fullmatch(label)
	return with_address.group(1) if with_address else label


def migrate_camera_attachment_folders() -> int:
	"""One-time backfill; URLs stay stable unless a public Camera file must be privatized."""
	cameras = frappe.get_all("Camera", pluck="name", order_by="name asc", limit=0)
	for name in cameras:
		sync_camera_attachments(frappe.get_doc("Camera", name))
	frappe.logger("camera_archive_management.attachments").info(
		"Camera attachment folders synchronized for %s records", len(cameras)
	)
	return len(cameras)
