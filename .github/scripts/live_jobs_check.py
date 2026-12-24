"""Live background-job and REST API check for a running v16 site (CI `upgrade` job).

Everything goes through the HTTP API with token authentication, exactly as an integration
client would, while a real ``bench worker`` and ``bench schedule`` are running:

1. upload a tiny private GeoJSON FeatureCollection (``upload_file``),
2. create a Geo Dataset (``/api/resource``) and queue its import through the whitelisted
   ``queue_geo_dataset_import`` endpoint, then wait for the RQ worker to finish it,
3. enqueue the app's daily Scheduled Job Type (``execute_event``) and wait for its log.

Created rows are deleted afterwards. Results are printed as GitHub annotations.

Environment: ``LIVE_BASE_URL`` (default http://127.0.0.1:8000), ``LIVE_API_KEY``, ``LIVE_API_SECRET``.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

BASE = os.environ.get("LIVE_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
AUTH = f"token {os.environ['LIVE_API_KEY']}:{os.environ['LIVE_API_SECRET']}"
SCHEDULED_METHOD = "camera_archive_management.tasks.reconcile.requeue_pending_work"


class HTTPStatusError(RuntimeError):
	def __init__(self, status: int, message: str):
		super().__init__(message)
		self.status = status


def annotate(level: str, title: str, message: str) -> None:
	print(
		f"::{level} title={title}::{message.replace('%', '%25').replace(chr(10), '%0A')[:3500]}", flush=True
	)


def call(method: str, path: str, *, params=None, data=None, body=None, content_type=None) -> dict:
	url = f"{BASE}{path}"
	if params:
		url += "?" + urllib.parse.urlencode(params)
	headers = {"Authorization": AUTH, "Accept": "application/json"}
	if data is not None:
		body = urllib.parse.urlencode(data).encode()
		content_type = "application/x-www-form-urlencoded"
	if content_type:
		headers["Content-Type"] = content_type
	request = urllib.request.Request(url, data=body, headers=headers, method=method)
	try:
		with urllib.request.urlopen(request, timeout=60) as response:
			raw = response.read()
	except urllib.error.HTTPError as exc:
		raise HTTPStatusError(exc.code, f"{method} {path} -> HTTP {exc.code}: {exc.read()[:600]!r}") from exc
	return json.loads(raw) if raw else {}


def resource(doctype: str, name: str | None = None) -> str:
	path = f"/api/resource/{urllib.parse.quote(doctype)}"
	return f"{path}/{urllib.parse.quote(name)}" if name else path


def upload_private_file(
	filename: str, content: bytes, content_type: str = "application/geo+json", **fields: str
) -> dict:
	boundary = uuid.uuid4().hex
	form_fields = "".join(
		f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
		for name, value in {"is_private": "1", **fields}.items()
	)
	file_header = (
		f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
		+ f"Content-Type: {content_type}\r\n\r\n"
	)
	parts = [form_fields.encode(), file_header.encode() + content + b"\r\n", f"--{boundary}--\r\n".encode()]
	return call(
		"POST",
		"/api/method/upload_file",
		body=b"".join(parts),
		content_type=f"multipart/form-data; boundary={boundary}",
	)["message"]


def square(lon: float, lat: float, size: float) -> dict:
	ring = [[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]
	return {"type": "Polygon", "coordinates": [ring]}


def check_import() -> bool:
	nonce = uuid.uuid4().hex[:8]
	payload = {
		"type": "FeatureCollection",
		"features": [
			{
				"type": "Feature",
				"properties": {"boundary_code": f"CI-{nonce}-P", "label": "CI parent", "level": 0},
				"geometry": square(4.0, 52.0, 2.0),
			},
			{
				"type": "Feature",
				"properties": {
					"boundary_code": f"CI-{nonce}-C",
					"label": "CI child",
					"level": 1,
					"parent_code": f"CI-{nonce}-P",
				},
				"geometry": square(4.5, 52.5, 0.5),
			},
		],
	}
	file_doc = upload_private_file(f"ci-live-import-{nonce}.geojson", json.dumps(payload).encode())
	dataset = call(
		"POST",
		resource("Geo Dataset"),
		body=json.dumps(
			{
				"dataset_id": f"ci-live-{nonce}",
				"label": "CI live import",
				"source": "CI",
				"license_id": "CC0-1.0",
				"attribution": "CI",
				"source_file": file_doc["file_url"],
			}
		).encode(),
		content_type="application/json",
	)["data"]
	call(
		"POST",
		"/api/method/camera_archive_management.api.spatial.queue_geo_dataset_import",
		data={"dataset_name": dataset["name"]},
	)

	status, error, started = "Queued", None, time.monotonic()
	while time.monotonic() - started < 180:
		doc = call("GET", resource("Geo Dataset", dataset["name"]))["data"]
		status, error = doc.get("import_status"), doc.get("import_error")
		if status in ("Complete", "Failed"):
			break
		time.sleep(2)
	elapsed = round(time.monotonic() - started, 1)
	boundaries = call(
		"GET",
		resource("Geo Boundary"),
		params={
			"filters": json.dumps([["dataset", "=", dataset["name"]]]),
			"fields": json.dumps(
				["name", "boundary_code", "centroid_lat", "centroid_lon", "parent_boundary"]
			),
			"limit_page_length": 10,
		},
	)["data"]
	with_centroid = sum(1 for row in boundaries if row.get("centroid_lat") and row.get("centroid_lon"))
	with_parent = sum(1 for row in boundaries if row.get("parent_boundary"))

	ok = status == "Complete" and len(boundaries) == 2 and with_centroid == 2 and with_parent == 1
	annotate(
		"notice" if ok else "error",
		"Live worker: Geo Dataset import via REST API",
		f"status={status} after {elapsed}s; boundaries={len(boundaries)} with_centroid={with_centroid} "
		f"with_parent={with_parent}; error={error or '-'}",
	)

	# Children first. Frappe attaches the upload to the dataset on save and deletes a document's
	# attachments with it, so the File row is usually gone by the time it is reached.
	for row in sorted(boundaries, key=lambda r: not r.get("parent_boundary")):
		call("DELETE", resource("Geo Boundary", row["name"]))
	call("DELETE", resource("Geo Dataset", dataset["name"]))
	delete_if_exists("File", file_doc["name"])
	return ok


def delete_if_exists(doctype: str, name: str) -> None:
	try:
		call("GET", resource(doctype, name))
	except HTTPStatusError as exc:
		if exc.status == 404:
			return
		raise
	call("DELETE", resource(doctype, name))


def check_scheduled_job() -> bool:
	"""Enqueue the app's daily Scheduled Job Type through RQ, as the scheduler does when it is due."""
	rows = call(
		"GET",
		resource("Scheduled Job Type"),
		params={
			"filters": json.dumps([["method", "=", SCHEDULED_METHOD]]),
			"fields": json.dumps(["name", "frequency", "stopped"]),
		},
	)["data"]
	if not rows:
		annotate("error", "Live scheduler", f"Scheduled Job Type for {SCHEDULED_METHOD} is not registered")
		return False
	job = rows[0]
	log_params = {
		"filters": json.dumps([["scheduled_job_type", "=", job["name"]]]),
		"fields": json.dumps(["name", "status", "details"]),
		"order_by": "creation desc",
		"limit_page_length": 1,
	}
	before = call("GET", resource("Scheduled Job Log"), params=log_params)["data"]
	before_name = before[0]["name"] if before else None
	call(
		"POST",
		"/api/method/frappe.core.doctype.scheduled_job_type.scheduled_job_type.execute_event",
		data={"doc": json.dumps({"name": job["name"]})},
	)
	log, started = None, time.monotonic()
	while time.monotonic() - started < 120:
		latest = call("GET", resource("Scheduled Job Log"), params=log_params)["data"]
		if latest and latest[0]["name"] != before_name:
			log = latest[0]
			if log["status"] in ("Complete", "Failed"):
				break
		time.sleep(2)
	ok = bool(log and log["status"] == "Complete")
	annotate(
		"notice" if ok else "error",
		"Live scheduler: daily job via worker",
		f"{job['name']} frequency={job['frequency']} stopped={job['stopped']} "
		f"log_status={log['status'] if log else 'none'} after {round(time.monotonic() - started, 1)}s"
		+ (f"; details={(log.get('details') or '')[:800]}" if log and not ok else ""),
	)
	return ok


def main() -> int:
	results = []
	for check in (check_import, check_scheduled_job):
		try:
			results.append(check())
		except Exception as exc:
			annotate("error", f"Live check crashed: {check.__name__}", f"{type(exc).__name__}: {exc}")
			results.append(False)
	return 0 if all(results) else 1


if __name__ == "__main__":
	sys.exit(main())
