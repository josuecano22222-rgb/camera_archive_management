from __future__ import annotations

import json
from pathlib import PurePosixPath

import frappe
from frappe import _
from frappe.model.document import Document

from camera_archive_management.geo.coordinates import (
	normalize_frappe_geolocation,
	point_feature_collection,
	point_from_geojson,
	validate_pair,
)
from camera_archive_management.utils.camera_attachments import _file_rows, readable_file
from camera_archive_management.utils.camera_fov import completeness, show_view_warnings, validate_view
from camera_archive_management.utils.files import is_safe_frappe_file_url
from camera_archive_management.utils.ports import normalize_ports, parse_ports

MAX_PHOTO_CAPTION_LENGTH = 240
MAX_PHOTO_DESCRIPTION_LENGTH = 1200
_ALLOWED_IMAGE_SUFFIXES = {".avif", ".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
# Camera credential values remain ordinary Data fields at permlevel 1. Broad map
# payloads omit all credentials, and normal read/export permission checks honor the field level.
CREDENTIAL_VALUE_FIELDS = ("username", "password", "secondary_secret")
CREDENTIAL_PROFILE_FIELDS = ("credential_label", "last_rotated_at", "credential_notes")


def _gallery_items(value) -> list[dict]:
	if not value:
		return []
	try:
		items = json.loads(value) if isinstance(value, str) else value
	except (TypeError, json.JSONDecodeError):
		frappe.throw(_("Camera image gallery data must be valid JSON."), frappe.ValidationError)
	if not isinstance(items, list):
		frappe.throw(_("Camera gallery data must be a JSON array."), frappe.ValidationError)

	result = []
	seen_urls = set()
	orders = []
	primary_count = 0
	for item in items:
		if not isinstance(item, dict):
			frappe.throw(_("Each camera gallery item must be an object."), frappe.ValidationError)
		url = item.get("url")
		if not is_safe_frappe_file_url(url):
			frappe.throw(_("Camera images must use a safe local Frappe file URL."), frappe.ValidationError)
		if url in seen_urls:
			frappe.throw(
				_("A camera image cannot appear more than once in its gallery."), frappe.ValidationError
			)
		seen_urls.add(url)

		caption = item.get("caption") or ""
		description = item.get("description") or ""
		if not isinstance(caption, str) or len(caption) > MAX_PHOTO_CAPTION_LENGTH:
			frappe.throw(
				_("Image captions must be at most {0} characters.").format(MAX_PHOTO_CAPTION_LENGTH),
				frappe.ValidationError,
			)
		if not isinstance(description, str) or len(description) > MAX_PHOTO_DESCRIPTION_LENGTH:
			frappe.throw(
				_("Image descriptions must be at most {0} characters.").format(MAX_PHOTO_DESCRIPTION_LENGTH),
				frappe.ValidationError,
			)

		order = item.get("sort_order")
		if isinstance(order, bool) or not isinstance(order, int) or order < 0:
			frappe.throw(
				_("Every camera image requires a non-negative integer sort order."), frappe.ValidationError
			)
		is_primary = item.get("is_primary")
		if not isinstance(is_primary, bool):
			frappe.throw(_("The camera image main-image flag must be true or false."), frappe.ValidationError)
		primary_count += int(is_primary)
		orders.append(order)
		result.append(
			{
				"url": url,
				"caption": caption.strip(),
				"description": description.strip(),
				"is_primary": is_primary,
				"sort_order": order,
			}
		)

	if sorted(orders) != list(range(len(result))):
		frappe.throw(
			_("Camera image order must be a unique, contiguous sequence starting at zero."),
			frappe.ValidationError,
		)
	result.sort(key=lambda photo: photo["sort_order"])
	if result and primary_count != 1:
		frappe.throw(
			_("Choose exactly one main image for a camera with gallery images."), frappe.ValidationError
		)
	return result


class Camera(Document):
	def save_version(self) -> None:
		"""Never persist credential values in Frappe's human-readable Version history."""
		if frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_install:
			return
		before = self.get_doc_before_save()
		if not before:
			return super().save_version()

		current_values = {
			field: self.get(field) for field in CREDENTIAL_VALUE_FIELDS + CREDENTIAL_PROFILE_FIELDS
		}
		try:
			for field in current_values:
				self.set(field, before.get(field))
			return super().save_version()
		finally:
			for field, value in current_values.items():
				self.set(field, value)

	def onload(self) -> None:
		self.set_onload("missing_data", completeness(self)[1])

	def validate(self) -> None:
		try:
			latitude, longitude = validate_pair(self.latitude, self.longitude)
			point = point_from_geojson(self.location)
		except ValueError as exc:
			frappe.throw(str(exc), frappe.ValidationError)
			return

		if point and latitude is None:
			self.latitude, self.longitude = str(point[0]), str(point[1])
		elif point and (latitude != point[0] or longitude != point[1]):
			frappe.throw(
				_("Camera Location point and latitude/longitude disagree. Update them together explicitly."),
				frappe.ValidationError,
			)

		if point:
			self.location = normalize_frappe_geolocation(self.location)
		elif latitude is not None and longitude is not None:
			self.location = point_feature_collection(latitude, longitude)

		self._validate_ports()
		self._validate_location_catalog()
		self._validate_image_gallery()
		self._validate_credentials()

		nearby_names = [row.camera for row in self.nearby_cameras if row.camera]
		if self.name in nearby_names or len(nearby_names) != len(set(nearby_names)):
			frappe.throw(
				_("Nearby cameras must be unique and cannot include this camera."), frappe.ValidationError
			)

		validate_view(self)
		self.data_completeness_pct = completeness(self)[0]
		show_view_warnings(self)

	def _validate_ports(self) -> None:
		"""The Port field holds one or more ports; store them in canonical ascending order."""
		if not self.port:
			return
		try:
			parse_ports(self.port)
		except ValueError as exc:
			frappe.throw(str(exc), frappe.ValidationError)
		self.port = normalize_ports(self.port)

	def _validate_location_catalog(self) -> None:
		"""A selected lower-level place is authoritative and fills its ancestors."""
		if self.street:
			place = frappe.db.get_value(
				"CAM Street", self.street, ["country", "governorate", "city", "is_active"], as_dict=True
			)
			if not place or not place.is_active:
				frappe.throw(
					_("Select an active Street from the Camera location catalog."), frappe.ValidationError
				)
			self.country = place.country
			self.province = place.governorate
			self.city = place.city
		elif self.city:
			place = frappe.db.get_value(
				"CAM City", self.city, ["country", "governorate", "is_active"], as_dict=True
			)
			if not place or not place.is_active:
				frappe.throw(
					_("Select an active City from the Camera location catalog."), frappe.ValidationError
				)
			self.country = place.country
			self.province = place.governorate
		elif self.province:
			place = frappe.db.get_value(
				"CAM Governorate", self.province, ["country", "is_active"], as_dict=True
			)
			if not place or not place.is_active:
				frappe.throw(
					_("Select an active Governorate from the Camera location catalog."),
					frappe.ValidationError,
				)
			self.country = place.country

	def _validate_credentials(self) -> None:
		"""Credential profiles are optional; profile metadata without any value is rejected.

		Credential fields are plain-text Data values restricted to System Managers at permission level 1.
		"""
		has_value = any(self.get(field) for field in CREDENTIAL_VALUE_FIELDS)
		has_profile = any(self.get(field) for field in CREDENTIAL_PROFILE_FIELDS)
		if has_profile and not has_value:
			frappe.throw(
				_("At least one credential value (username, password, or secondary secret) is required."),
				frappe.ValidationError,
			)

	def _validate_image_gallery(self) -> None:
		photos = _gallery_items(self.camera_photos_json)
		if photos:
			urls = [photo["url"] for photo in photos]
			files = frappe.get_all(
				"File",
				filters={
					"file_url": ["in", urls],
					"attached_to_doctype": "Camera",
					"attached_to_name": self.name,
				},
				fields=["file_url", "file_name"],
				order_by="file_url asc, name asc",
				limit=0,
			)
			files_by_url = {}
			for file_doc in files:
				files_by_url.setdefault(file_doc.file_url, []).append(file_doc)
			for photo in photos:
				# One image uploaded twice to this Camera gives two File rows with the same URL.
				matches = files_by_url.get(photo["url"], [])
				if not matches and self.is_new():
					# Frappe's duplicate flow copies field values before a new Camera name
					# exists. Permit a readable source File during validation; the post-insert
					# hook creates a private Camera-owned copy before the record is returned.
					source_file = readable_file(_file_rows(photo["url"]))
					if source_file:
						if source_file.attached_to_doctype == "Camera" and source_file.attached_to_name:
							frappe.get_doc("Camera", source_file.attached_to_name).check_permission("read")
						matches = [source_file]
				if not matches:
					frappe.throw(
						_("Every gallery image must be attached to this Camera as a Frappe File."),
						frappe.ValidationError,
					)
				file_doc = matches[0]
				suffix = PurePosixPath(file_doc.file_name or "").suffix.lower()
				if suffix not in _ALLOWED_IMAGE_SUFFIXES:
					frappe.throw(
						_("Camera gallery files must be recognized image formats."), frappe.ValidationError
					)

		self.camera_photos_json = json.dumps(photos, ensure_ascii=False, separators=(",", ":"))
		self.primary_image = next((photo["url"] for photo in photos if photo["is_primary"]), None)

	def before_save(self) -> None:
		# Location and address are deliberately not reverse-geocoded here. A user
		# must call the explicit lookup API and choose which fields to apply.
		if self.location and not isinstance(self.location, str):
			self.location = json.dumps(self.location, separators=(",", ":"))
