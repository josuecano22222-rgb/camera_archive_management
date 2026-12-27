"""Camera-specific location writes; geographic imports and resolution belong to Siraj."""

from __future__ import annotations

import frappe
from frappe import _

from camera_archive_management.geo.coordinates import validate_pair
from camera_archive_management.geo.resolver import get_dataset, resolve_point
from camera_archive_management.utils.database import repeat_after_conflict, transaction_was_undone


def import_geo_dataset(dataset_name):
	"""Legacy queued jobs must not run an archive importer after the Siraj migration."""
	frappe.throw(
		_(
			"Import geographic data in Siraj Research > Boundary Dataset. Legacy archive data is preserved read-only."
		),
		frappe.ValidationError,
	)


def _store_lookup(camera, result):
	boundary = result.get("boundary") if not result.get("ambiguous") else None
	if boundary and boundary.get("name"):
		camera.siraj_boundary = boundary["name"]
	elif not result.get("ambiguous"):
		camera.siraj_boundary = None
	# Historical archive links and immutable event snapshots are never rewritten.
	camera.lookup_source = result.get("provenance") or "no_local_match"
	camera.lookup_confidence = result.get("confidence") or 0
	camera.lookup_ambiguous = int(bool(result.get("ambiguous")))
	camera.lookup_resolved_at = frappe.utils.now_datetime()


@repeat_after_conflict
def resolve_camera_batch(camera_names, dataset=None, overwrite=False, requested_by=None):
	if not isinstance(camera_names, list) or len(camera_names) > 250:
		frappe.throw(_("Invalid camera batch size."), frappe.ValidationError)
	if not isinstance(requested_by, str) or not requested_by:
		frappe.throw(_("Missing requesting user."), frappe.ValidationError)
	get_dataset(dataset)
	updated = skipped = 0
	failed = []
	for name in camera_names:
		camera = frappe.get_doc("Camera", name) if frappe.db.exists("Camera", name) else None
		if not camera or (
			not overwrite
			and (camera.get("siraj_boundary") or camera.get("geo_admin_area") or camera.get("geo_boundary"))
		):
			skipped += 1
			continue
		try:
			lat, lon = validate_pair(camera.latitude, camera.longitude)
		except ValueError:
			lat = lon = None
		if lat is None or lon is None:
			skipped += 1
			continue
		frappe.db.savepoint("cam_lookup")
		try:
			_store_lookup(camera, resolve_point(lat, lon, dataset=dataset))
			camera.save(ignore_permissions=True)
			updated += 1
		except Exception as exc:
			if transaction_was_undone(exc):
				raise
			frappe.db.rollback(save_point="cam_lookup")
			failed.append(f"{name}: {frappe.utils.strip_html(str(exc)) or type(exc).__name__}")
	if failed:
		frappe.log_error(
			title=f"Location lookup failed for {len(failed)} of {len(camera_names)} cameras",
			message="\n".join(failed),
		)
	counts = {"updated": updated, "skipped": skipped, "failed": len(failed)}
	frappe.logger("camera_archive_management.geo").info("Location lookup for %s: %s", requested_by, counts)
	return counts
