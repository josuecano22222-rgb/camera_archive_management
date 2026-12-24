"""Follow one camera through the core workflow on a running, disposable v16 site.

Like ``live_jobs_check.py`` this uses only the HTTP API, while a real ``bench worker`` runs the jobs:

1. import a GeoJSON boundary dataset,
2. create a camera with neighbours, and attach a photo that only signed-in users can open,
3. let the bulk lookup find the boundary of the camera,
4. record a motion event, and compare its snapshot and nearby cameras,
5. submit it, move the camera, and see that the event stays as it was; then cancel it.

Created records are deleted afterwards and changed settings restored.
The first failed expectation ends the check. Results are printed as GitHub annotations.

Environment: ``LIVE_BASE_URL``, ``LIVE_API_KEY``, ``LIVE_API_SECRET`` (see ``live_jobs_check.py``).
"""

from __future__ import annotations

import base64
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

from live_jobs_check import AUTH, BASE, HTTPStatusError, annotate, call, resource, square, upload_private_file

# In the South Pacific, far from any demo or real camera.
LATITUDE, LONGITUDE = "-48.500", "-123.400"
METRES_PER_DEGREE = 111_195  # of latitude, on the sphere that the app uses
RADIUS = 200
PNG = base64.b64decode(
	"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
SPATIAL = "/api/method/camera_archive_management.api.spatial"

created: list[tuple[str, str]] = []


def expect(actual, expected, what: str) -> None:
	if actual != expected:
		raise AssertionError(f"{what}: expected {expected!r}, got {actual!r}")


def send(method: str, path: str, values: dict) -> dict:
	return call(method, path, body=json.dumps(values).encode(), content_type="application/json")


def create(doctype: str, **values) -> dict:
	doc = send("POST", resource(doctype), values)["data"]
	created.append((doctype, doc["name"]))
	return doc


def read(doctype: str, name: str) -> dict:
	return call("GET", resource(doctype, name))["data"]


def update(doctype: str, name: str, **values) -> dict:
	return send("PUT", resource(doctype, name), values)["data"]


def expect_refused(exception: str, doctype: str, name: str, **values) -> None:
	try:
		update(doctype, name, **values)
	except HTTPStatusError as error:
		if exception not in str(error):
			raise
	else:
		raise AssertionError(f"{doctype} accepted {values}, expected {exception}")


def wait_for(doctype: str, name: str, field: str, done, timeout: int = 180) -> dict:
	deadline = time.monotonic() + timeout
	while True:
		doc = read(doctype, name)
		if done(doc.get(field)):
			return doc
		if time.monotonic() > deadline:
			raise AssertionError(f"{doctype}.{field} is still {doc.get(field)!r} after {timeout}s")
		time.sleep(1)


def download(url: str, signed_in: bool) -> tuple[int, bytes]:
	request = urllib.request.Request(BASE + url, headers={"Authorization": AUTH} if signed_in else {})
	try:
		with urllib.request.urlopen(request, timeout=60) as response:
			return response.status, response.read()
	except urllib.error.HTTPError as error:
		return error.code, b""


def check_lifecycle_metadata() -> None:
	"""Administrator can submit any DocType, so without the flag only other users would be refused."""
	docs = call("GET", "/api/method/frappe.desk.form.load.getdoctype", params={"doctype": "Motion Event"})
	flags = {doc["name"]: doc["is_submittable"] for doc in docs["docs"]}
	expect(flags, {"Motion Event": 1, "Motion Event Nearby Camera": 0}, "Runtime is_submittable")


def import_boundary(nonce: str) -> tuple[str, str]:
	code = f"E2E-{nonce}"
	feature = {
		"type": "Feature",
		"properties": {"boundary_code": code, "label": "E2E area", "level": 0},
		"geometry": square(-124.0, -49.0, 1.0),
	}
	content = json.dumps({"type": "FeatureCollection", "features": [feature]}).encode()
	source = upload_private_file(f"e2e-{nonce}.geojson", content)
	created.append(("File", source["name"]))
	dataset = create(
		"Geo Dataset",
		dataset_id=f"e2e-{nonce}",
		label=f"E2E {nonce}",
		source="CI",
		license_id="CC0-1.0",
		attribution="CI",
		source_file=source["file_url"],
	)["name"]
	call("POST", f"{SPATIAL}.queue_geo_dataset_import", data={"dataset_name": dataset})
	doc = wait_for("Geo Dataset", dataset, "import_status", lambda status: status in ("Complete", "Failed"))
	rows = call("GET", resource("Geo Boundary"), params={"filters": json.dumps({"dataset": dataset})})["data"]
	created.extend(("Geo Boundary", row["name"]) for row in rows)
	expect((doc["import_status"], doc.get("import_error")), ("Complete", None), "Dataset import")
	expect((doc["feature_count"], len(rows)), (1, 1), "Imported boundaries")
	annotate("notice", "Workflow: geo import job", f"{dataset} complete, boundary {rows[0]['name']}")
	return dataset, rows[0]["name"]


def make_cameras(nonce: str) -> tuple[dict, str, str]:
	def camera(label: str, latitude: str, **values) -> dict:
		values = {"status": "Active", "latitude": latitude, "longitude": LONGITUDE, **values}
		return create("Camera", camera_name=f"E2E {label} {nonce}", **values)

	near = camera("near", "-48.499")["name"]
	linked = camera("linked", "-48.490")["name"]
	camera("near but inactive", "-48.501", status="Inactive")
	camera("far", "-48.480")
	main = camera(
		"main",
		LATITUDE,
		importance="High",
		address="E2E gate 1",
		nearby_cameras=[{"camera": linked, "note": "Same road"}],
	)
	point = json.loads(main["location"])["features"][0]["geometry"]
	expect(point, {"type": "Point", "coordinates": [float(LONGITUDE), float(LATITUDE)]}, "Camera point")
	return main, near, linked


def attach_photo(camera: str, nonce: str) -> None:
	photo = upload_private_file(f"e2e-{nonce}.png", PNG, "image/png", doctype="Camera", docname=camera)
	created.append(("File", photo["name"]))
	expect((photo["is_private"], photo["attached_to_name"]), (1, camera), "Attached photo")
	item = {"url": photo["file_url"], "caption": "Gate", "is_primary": True, "sort_order": 0}
	doc = update("Camera", camera, camera_photos_json=json.dumps([item]))
	expect(doc["primary_image"], photo["file_url"], "Main image")
	expect(download(photo["file_url"], signed_in=True), (200, PNG), "Photo for a signed-in user")
	expect(download(photo["file_url"], signed_in=False)[0], 403, "Photo for a guest")
	annotate("notice", "Workflow: camera and photo", f"{camera}, private photo {photo['name']}")


def geolocate(camera: str, dataset: str, boundary: str) -> dict:
	call(
		"POST",
		f"{SPATIAL}.queue_camera_resolution",
		data={"camera_names": json.dumps([camera]), "dataset": dataset},
	)
	doc = wait_for("Camera", camera, "lookup_resolved_at", bool)
	expect((doc["geo_boundary"], doc["lookup_source"]), (boundary, "local_boundary"), "Camera lookup")
	annotate("notice", "Workflow: camera lookup job", f"{camera} is in {boundary}")
	return doc


def record_event(camera: dict, near: str, linked: str) -> None:
	event = create(
		"Motion Event", camera=camera["name"], motion_type="Entry", detected_at="2026-01-01 12:00:00"
	)
	name = event["name"]
	snapshot = {
		"camera_name_snapshot": camera["camera_name"],
		"address_snapshot": "E2E gate 1",
		"latitude_snapshot": LATITUDE,
		"longitude_snapshot": LONGITUDE,
		"location_snapshot": camera["location"],
		"location_source_snapshot": "local_boundary",
		"location_confidence_snapshot": camera["lookup_confidence"],
		"location_resolved_at_snapshot": camera["lookup_resolved_at"],
		"importance": "High",
	}

	def nearby(doc: dict) -> dict:
		return {
			row["camera"]: (row["distance_m"], row["bearing_compass"], row.get("note") or "")
			for row in doc["nearby_cameras"]
		}

	neighbours = {
		near: (round(0.001 * METRES_PER_DEGREE, 1), "N", ""),
		linked: (round(0.010 * METRES_PER_DEGREE, 1), "N", "Configured connection: Same road"),
	}

	def expect_event(docstatus: int, when: str) -> None:
		doc = read("Motion Event", name)
		expect(doc["docstatus"], docstatus, f"docstatus {when}")
		expect({field: doc.get(field) for field in snapshot}, snapshot, f"Snapshot {when}")
		expect(nearby(doc), neighbours, f"Nearby cameras {when}")

	expect_event(0, "of the draft")
	expect_refused("PermissionError", "Motion Event", name, latitude_snapshot="0")
	update("Motion Event", name, docstatus=1)
	expect_event(1, "after submission")

	update(
		"Camera", camera["name"], latitude="-47.5", longitude="-122.5", location=None, address="E2E gate 2"
	)
	expect(read("Camera", camera["name"])["latitude"], "-47.5", "Moved camera")
	expect_event(1, "after the camera moved")
	expect_refused("UpdateAfterSubmitError", "Motion Event", name, camera=near)

	update("Motion Event", name, docstatus=2)
	expect_event(2, "after cancellation")
	annotate(
		"notice", "Workflow: motion event", f"{name}: draft, submitted, cancelled; {len(neighbours)} nearby"
	)


def clean_up() -> list[str]:
	"""Delete everything that is left, newest first. Attached files go with their document."""
	problems = []
	for doctype, name in reversed(created):
		try:
			if doctype == "Motion Event" and read(doctype, name)["docstatus"] == 1:
				update(doctype, name, docstatus=2)
			call("DELETE", resource(doctype, name))
		except HTTPStatusError as error:
			if error.status != 404:
				problems.append(f"{doctype} {name}: {error}")
	return problems


def main() -> int:
	nonce = uuid.uuid4().hex[:8]
	fields = ("enable_nearby_camera_alerts", "nearby_camera_radius")
	settings = ("CAM Geo Settings", "CAM Geo Settings")
	before = read(*settings)
	ok = True
	try:
		check_lifecycle_metadata()
		update(*settings, enable_nearby_camera_alerts=1, nearby_camera_radius=RADIUS)
		dataset, boundary = import_boundary(nonce)
		camera, near, linked = make_cameras(nonce)
		attach_photo(camera["name"], nonce)
		record_event(geolocate(camera["name"], dataset, boundary), near, linked)
	except Exception as error:
		annotate("error", "Workflow check failed", f"{type(error).__name__}: {error}")
		ok = False
	finally:
		problems = clean_up()
		update(*settings, **{field: before.get(field) for field in fields})
	if problems:
		annotate("error", "Workflow check left records behind", "\n".join(problems))
	return 0 if ok and not problems else 1


if __name__ == "__main__":
	sys.exit(main())
