from __future__ import annotations

import json
import math

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_datetime, now_datetime, time_diff_in_hours

from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.geo.geometry import bearing_degrees, compass_8, haversine_m
from camera_archive_management.utils.database import number
from camera_archive_management.utils.settings import int_setting

# What the camera looked like when the event was recorded.
SNAPSHOT_FIELDS = (
	"camera_name_snapshot",
	"camera_type_snapshot",
	"camera_area_snapshot",
	"administrative_area_snapshot",
	"address_snapshot",
	"latitude_snapshot",
	"longitude_snapshot",
	"location_snapshot",
	"geo_admin_area_snapshot",
	"location_source_snapshot",
	"location_confidence_snapshot",
	"location_ambiguous_snapshot",
	"location_resolved_at_snapshot",
)
NEARBY_FIELDS = (
	"camera",
	"distance_m",
	"bearing_deg",
	"bearing_compass",
	"area",
	"legacy_area",
	"camera_status",
	"note",
)


class MotionEvent(Document):
	def before_insert(self) -> None:
		original = frappe.get_doc("Motion Event", self.amended_from) if self.amended_from else None
		if original and original.camera == self.camera:
			# The camera may have moved since. Correcting an event must not move the event with it.
			self._keep_original_snapshot(original)
		elif original:
			self._take_new_snapshot()
		else:
			self._snapshot_camera_context()
			self._populate_nearby_cameras()

	def validate(self) -> None:
		previous = self.get_doc_before_save()
		if previous and previous.camera != self.camera:
			# Only a draft can get here: Frappe rejects a changed camera on a submitted event.
			self._take_new_snapshot()
		elif previous and not self.flags.get("allow_snapshot_edit"):
			for field in SNAPSHOT_FIELDS:
				if self.get(field) != previous.get(field):
					frappe.throw(
						_("Motion Event camera/location snapshots are immutable."), frappe.PermissionError
					)
		try:
			validate_pair(self.latitude_snapshot, self.longitude_snapshot)
		except ValueError as exc:
			frappe.throw(str(exc), frappe.ValidationError)
		if self.detected_at and get_datetime(self.detected_at) > now_datetime():
			frappe.throw(_("Motion Event detection time cannot be in the future."), frappe.ValidationError)
		if self.detected_at and not self.camera:
			frappe.throw(_("A Motion Event requires a Camera."), frappe.ValidationError)
		self.event_source = self.event_source or "Manual log"
		self.track_id = (self.track_id or "").strip()
		if cint(self.person_count) < 0:
			frappe.throw(_("Person Count cannot be negative."), frappe.ValidationError)
		if not previous:
			self._warn_about_a_late_entry()

	def before_update_after_submit(self) -> None:
		self.track_id = (self.track_id or "").strip()

	def _warn_about_a_late_entry(self) -> None:
		"""A wrong year or a swapped day and month shows up as an event of long ago."""
		if (
			self.amended_from
			or self.event_source == "Imported"
			or frappe.flags.in_import
			or not self.detected_at
		):
			return
		limit = int_setting("event_drift_warning_hours")
		hours = time_diff_in_hours(now_datetime(), get_datetime(self.detected_at))
		if limit and hours > limit:
			frappe.msgprint(
				_("This event happened {0} days ago. Check the date and time.").format(round(hours / 24, 1)),
				title=_("Please check"),
				indicator="orange",
				alert=True,
			)

	def before_submit(self) -> None:
		if not self.camera or not self.detected_at or not self.motion_type:
			frappe.throw(_("Camera, event time, and motion type are required before submission."))

	def _keep_original_snapshot(self, original: Document) -> None:
		for field in SNAPSHOT_FIELDS:
			self.set(field, original.get(field))
		self.set(
			"nearby_cameras",
			[{field: row.get(field) for field in NEARBY_FIELDS} for row in original.nearby_cameras],
		)
		self.importance = self.importance or original.importance

	def _take_new_snapshot(self) -> None:
		"""Describe another camera: the copied nearby cameras belong to the previous one."""
		self.set("nearby_cameras", [])
		self._snapshot_camera_context()
		self._populate_nearby_cameras()

	def _snapshot_camera_context(self) -> None:
		if not self.camera:
			return
		fields = [
			"camera_name",
			"camera_type",
			"importance",
			"area",
			"city",
			"province",
			"country",
			"address",
			"latitude",
			"longitude",
			"location",
			"geo_admin_area",
			"lookup_source",
			"lookup_confidence",
			"lookup_ambiguous",
			"lookup_resolved_at",
		]
		camera = frappe.db.get_value("Camera", self.camera, fields, as_dict=True)
		if not camera:
			frappe.throw(_("Selected Camera does not exist."), frappe.ValidationError)
		mappings = {
			"camera_name_snapshot": "camera_name",
			"camera_type_snapshot": "camera_type",
			"camera_area_snapshot": "area",
			"address_snapshot": "address",
			"latitude_snapshot": "latitude",
			"longitude_snapshot": "longitude",
			"geo_admin_area_snapshot": "geo_admin_area",
			"location_source_snapshot": "lookup_source",
			"location_confidence_snapshot": "lookup_confidence",
			"location_ambiguous_snapshot": "lookup_ambiguous",
			"location_resolved_at_snapshot": "lookup_resolved_at",
		}
		for target, source in mappings.items():
			self.set(target, camera.get(source))
		self.administrative_area_snapshot = (
			camera.get("city") or camera.get("province") or camera.get("country")
		)
		if not self.importance:
			self.importance = (
				camera.get("importance")
				or frappe.db.get_single_value("CAM Geo Settings", "default_motion_importance")
				or "Medium"
			)
		value = camera.get("location")
		self.location_snapshot = (
			value if isinstance(value, str) else json.dumps(value, separators=(",", ":")) if value else None
		)
		if not camera.get("lookup_source") and (
			camera.get("latitude") is not None or camera.get("longitude") is not None
		):
			self.location_source_snapshot = "manual"

	def _populate_nearby_cameras(self) -> None:
		if self.nearby_cameras or not self.camera:
			return
		try:
			settings = frappe.get_single("CAM Geo Settings")
		except Exception:
			return
		if not settings.enable_nearby_camera_alerts:
			return
		try:
			radius = int(settings.nearby_camera_radius or 0)
		except (TypeError, ValueError):
			radius = 0

		lat = lon = None
		if self.latitude_snapshot is not None and self.longitude_snapshot is not None:
			try:
				lat, lon = float(self.latitude_snapshot), float(self.longitude_snapshot)
			except (TypeError, ValueError):
				pass

		cameras: dict[str, dict] = {}
		if radius and lat is not None and lon is not None:
			lat_delta = radius / 110_574.0
			lon_delta = min(180.0, radius / (111_320.0 * max(0.01, math.cos(math.radians(lat)))))
			Camera = frappe.qb.DocType("Camera")
			latitude, longitude = number(Camera.latitude), number(Camera.longitude)
			west, east = lon - lon_delta, lon + lon_delta
			if west < -180:
				longitude_matches = (longitude >= west + 360) | (longitude <= east)
			elif east > 180:
				longitude_matches = (longitude >= west) | (longitude <= east - 360)
			else:
				longitude_matches = (longitude >= west) & (longitude <= east)
			rows = (
				frappe.qb.from_(Camera)
				.select(
					Camera.name,
					Camera.city,
					Camera.province,
					Camera.country,
					Camera.status,
					Camera.latitude,
					Camera.longitude,
				)
				.where((Camera.status == "Active") & (Camera.name != self.camera))
				.where((latitude >= max(-90, lat - lat_delta)) & (latitude <= min(90, lat + lat_delta)))
				.where(longitude_matches)
				.orderby(Camera.name)
				.limit(500)
				.run(as_dict=True)
			)
			for row in rows:
				try:
					distance = haversine_m(lat, lon, float(row.latitude), float(row.longitude))
				except (TypeError, ValueError):
					continue
				if distance > radius:
					continue
				bearing = bearing_degrees(lat, lon, float(row.latitude), float(row.longitude))
				cameras[row.name] = {
					"camera": row.name,
					"distance_m": round(distance, 1),
					"bearing_deg": round(bearing, 1),
					"bearing_compass": compass_8(bearing),
					"area": row.city or row.province or row.country,
					"camera_status": row.status,
					"note": "",
				}

		connected_rows = frappe.get_all(
			"Camera Nearby Camera",
			filters={
				"parent": self.camera,
				"parenttype": "Camera",
				"parentfield": "nearby_cameras",
			},
			fields=["camera", "note", "idx"],
			order_by="idx asc",
			limit=500,
		)
		incoming_rows = frappe.get_all(
			"Camera Nearby Camera",
			filters={
				"camera": self.camera,
				"parenttype": "Camera",
				"parentfield": "nearby_cameras",
			},
			fields=["parent", "note", "idx"],
			order_by="idx asc",
			limit=500,
		)
		linked_notes: dict[str, str] = {}
		for row in connected_rows:
			if row.camera and row.camera != self.camera:
				linked_notes.setdefault(row.camera, row.note or "")
		for row in incoming_rows:
			if row.parent and row.parent != self.camera:
				linked_notes.setdefault(row.parent, row.note or "")
		if linked_notes:
			linked_cameras = frappe.get_all(
				"Camera",
				filters={"name": ["in", sorted(linked_notes)]},
				fields=["name", "city", "province", "country", "status", "latitude", "longitude"],
				order_by="name asc",
				limit=500,
			)
			for row in linked_cameras:
				entry = cameras.get(
					row.name,
					{
						"camera": row.name,
						"distance_m": None,
						"bearing_deg": None,
						"bearing_compass": "",
						"area": row.city or row.province or row.country,
						"camera_status": row.status,
					},
				)
				if entry["distance_m"] is None and lat is not None and lon is not None:
					try:
						target_lat, target_lon = float(row.latitude), float(row.longitude)
						distance = haversine_m(lat, lon, target_lat, target_lon)
						bearing = bearing_degrees(lat, lon, target_lat, target_lon)
					except (TypeError, ValueError):
						pass
					else:
						entry.update(
							{
								"distance_m": round(distance, 1),
								"bearing_deg": round(bearing, 1),
								"bearing_compass": compass_8(bearing),
							}
						)
				link_note = (linked_notes.get(row.name) or "").strip()
				entry["note"] = "Configured connection" + (f": {link_note}" if link_note else "")
				cameras[row.name] = entry

		for name in sorted(cameras):
			self.append("nearby_cameras", cameras[name])


def on_doctype_update() -> None:
	"""Index the events of one camera or vehicle by time. Frappe calls this after it created the table."""
	frappe.db.add_index("Motion Event", ["camera", "detected_at"])
	frappe.db.add_index("Motion Event", ["vehicle", "detected_at"])
