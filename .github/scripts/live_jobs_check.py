"""Live background-job and REST API check for a running v16 site (CI `upgrade` job).

Everything goes through the HTTP API with token authentication, exactly as an integration
client would, while a real ``bench worker`` and ``bench schedule`` are running:

1. create a Camera (``/api/resource``) and queue a location resolution that delegates to Siraj,
2. verify the Camera worker completed and wrote its lookup metadata,
3. verify Camera's legacy geographic import endpoint refuses new imports and directs users to Siraj,
4. enqueue Siraj's daily tile-cache cleanup through the scheduler and wait for its log.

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
LEGACY_IMPORT = "/api/method/camera_archive_management.api.spatial.queue_geo_dataset_import"
SCHEDULED_METHOD = "siraj_research.tile_cache.prune_cache"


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
		raise HTTPStatusError(exc.code, f"{method} {path} -> HTTP {exc.code}: {exc.read()[:5000]!r}") from exc
	return json.loads(raw) if raw else {}


def resource(doctype: str, name: str | None = None) -> str:
	path = f"/api/resource/{urllib.parse.quote(doctype)}"
	return f"{path}/{urllib.parse.quote(name)}" if name else path


def check_resolution() -> bool:
	camera = call(
		"POST",
		resource("Camera"),
		body=json.dumps(
			{"camera_name": f"CI lookup {uuid.uuid4().hex[:8]}", "latitude": "0", "longitude": "0"}
		).encode(),
		content_type="application/json",
	)["data"]
	queued = call(
		"POST",
		"/api/method/camera_archive_management.api.spatial.queue_camera_resolution",
		data={"camera_names": json.dumps([camera["name"]])},
	)["message"]
	result, started = {}, time.monotonic()
	while time.monotonic() - started < 120:
		result = call("GET", resource("Camera", camera["name"]))["data"]
		if result.get("lookup_resolved_at"):
			break
		time.sleep(2)
	ok = bool(queued.get("queued") and result.get("lookup_resolved_at") and result.get("lookup_source"))
	annotate(
		"notice" if ok else "error",
		"Live worker: Camera location via Siraj",
		f"queued={queued.get('queued')} resolved={bool(result.get('lookup_resolved_at'))} "
		f"source={result.get('lookup_source') or '-'} after {round(time.monotonic() - started, 1)}s",
	)
	call("DELETE", resource("Camera", camera["name"]))
	return ok


def check_legacy_import_rejected() -> bool:
	"""New geographic imports must go through Siraj, never through Camera's legacy endpoint."""
	try:
		call("POST", LEGACY_IMPORT, data={"dataset_name": "legacy-dataset"})
	except HTTPStatusError as exc:
		ok = exc.status == 417 and "Siraj Research" in str(exc)
		annotate("notice" if ok else "error", "Legacy geographic import", str(exc))
		return ok
	annotate("error", "Legacy geographic import", "Camera unexpectedly accepted the request")
	return False


def check_scheduled_job() -> bool:
	"""Camera has no scheduled jobs; Siraj owns the periodic tile cache cleanup."""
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
		"Live scheduler: Siraj tile-cache cleanup via worker",
		f"{job['name']} frequency={job['frequency']} stopped={job['stopped']} "
		f"log_status={log['status'] if log else 'none'} after {round(time.monotonic() - started, 1)}s"
		+ (f"; details={(log.get('details') or '')[:800]}" if log and not ok else ""),
	)
	return ok


def main() -> int:
	results = []
	for check in (check_resolution, check_legacy_import_rejected, check_scheduled_job):
		try:
			results.append(check())
		except Exception as exc:
			annotate("error", f"Live check crashed: {check.__name__}", f"{type(exc).__name__}: {exc}")
			results.append(False)
	return 0 if all(results) else 1


if __name__ == "__main__":
	sys.exit(main())
