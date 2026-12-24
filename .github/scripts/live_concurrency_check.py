"""Requests and jobs that meet each other on a running v16 site (CI upgrade jobs).

1. Eight clients record events at the same moment. Each event takes the next number of one series, and
   by default both databases refuse a transaction that finds that number changed.
2. A worker imports a dataset while somebody saves one of its boundaries. The database undoes the job,
   and Frappe has to repeat it.
3. Two people add the same new name in two spellings at the same moment. Only one of the two may be
   saved, as on MariaDB, whose unique keys ignore case and accents.

Created records are deleted afterwards. Results are printed as GitHub annotations.
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

BASE = os.environ.get("LIVE_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
SITE = os.environ.get("LIVE_SITE")
CLIENTS, EVENTS_EACH, BOUNDARIES = 8, 10, 400

cookies = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))


def call(method: str, path: str, data: dict | None = None) -> tuple[int, dict]:
	headers = {"Content-Type": "application/json", "Accept": "application/json"}
	if SITE:
		headers["X-Frappe-Site-Name"] = SITE
	body = json.dumps(data).encode() if data is not None else None
	request = urllib.request.Request(f"{BASE}{path}", data=body, headers=headers, method=method)
	try:
		with opener.open(request, timeout=120) as response:
			return response.status, json.loads(response.read() or b"{}")
	except urllib.error.HTTPError as error:
		raw = error.read()
		try:
			return error.code, json.loads(raw)
		except ValueError:
			return error.code, {"exc_type": "no JSON"}


def resource(doctype: str, name: str = "") -> str:
	return f"/api/resource/{urllib.parse.quote(doctype)}" + (f"/{urllib.parse.quote(name)}" if name else "")


def create(doctype: str, **values) -> dict:
	status, answer = call("POST", resource(doctype), values)
	if status != 200:
		raise RuntimeError(f"{doctype} was not created: HTTP {status} {str(answer)[:300]}")
	return answer["data"]


def annotate(ok: bool, title: str, message: str) -> bool:
	print(f"::{'notice' if ok else 'error'} title={title}::{message}", flush=True)
	return ok


def check_simultaneous_events() -> bool:
	camera = create("Camera", camera_name=f"CI {uuid.uuid4().hex[:8]}", latitude="52.1", longitude="4.3")[
		"name"
	]
	event = {"camera": camera, "motion_type": "Entry", "detected_at": "2026-01-01 12:00:00"}

	def client(_number: int) -> list[tuple[int, dict]]:
		return [call("POST", resource("Motion Event"), event) for _event in range(EVENTS_EACH)]

	started = time.monotonic()
	with ThreadPoolExecutor(CLIENTS) as pool:
		answers = [answer for answers in pool.map(client, range(CLIENTS)) for answer in answers]
	seconds = time.monotonic() - started
	names = {answer["data"]["name"] for status, answer in answers if status == 200}
	refused = Counter(f"{status} {answer.get('exc_type')}" for status, answer in answers if status != 200)
	for name in names:
		call("DELETE", resource("Motion Event", name))
	call("DELETE", resource("Camera", camera))
	return annotate(
		len(names) == CLIENTS * EVENTS_EACH,
		"Simultaneous events",
		f"{len(names)} of {CLIENTS * EVENTS_EACH} recorded in {seconds:.1f}s; refused={dict(refused)}",
	)


def import_file(dataset: str, label: str) -> None:
	"""Attach a file with another label for every boundary, and queue its import."""
	features = []
	for number in range(BOUNDARIES):
		west, south = -170 + number % 60, -60 + number // 60
		ring = [[west, south], [west + 1, south], [west + 1, south + 1], [west, south + 1], [west, south]]
		features.append(
			{
				"type": "Feature",
				"properties": {"code": f"CI-{number:04}", "name": f"{label} {number}", "level": 1},
				"geometry": {"type": "Polygon", "coordinates": [ring]},
			}
		)
	file = create(
		"File",
		file_name=f"ci-{uuid.uuid4().hex[:8]}.geojson",
		content=json.dumps({"type": "FeatureCollection", "features": features}),
		is_private=1,
		attached_to_doctype="Geo Dataset",
		attached_to_name=dataset,
	)
	status, answer = call("PUT", resource("Geo Dataset", dataset), {"source_file": file["file_url"]})
	if status == 200:
		path = "/api/method/camera_archive_management.api.spatial.queue_geo_dataset_import"
		status, answer = call("POST", path, {"dataset_name": dataset})
	if status != 200:
		raise RuntimeError(f"The import was not queued: HTTP {status} {str(answer)[:300]}")


def wait_for_import(dataset: str) -> dict:
	deadline = time.monotonic() + 180
	while time.monotonic() < deadline:
		record = call("GET", resource("Geo Dataset", dataset))[1]["data"]
		if record["import_status"] in ("Complete", "Failed"):
			break
		time.sleep(0.5)
	# The worker still has to finish the job itself, which takes no second one for the same dataset.
	time.sleep(3)
	return record


def boundaries(dataset: str, *fields: str) -> list[dict]:
	query = urllib.parse.urlencode(
		{
			"filters": json.dumps([["dataset", "=", dataset]]),
			"fields": json.dumps(fields),
			"limit": BOUNDARIES,
		}
	)
	return call("GET", f"{resource('Geo Boundary')}?{query}")[1]["data"]


def check_import_that_is_disturbed() -> bool:
	about = {"label": "CI", "version": "1", "source": "CI", "license_id": "CC0-1.0", "attribution": "CI"}
	dataset = create("Geo Dataset", dataset_id=f"ci-{uuid.uuid4().hex[:8]}", **about)["name"]
	import_file(dataset, "first")
	first = wait_for_import(dataset)
	last = max(boundaries(dataset, "boundary_code", "name"), key=lambda row: row["boundary_code"])["name"]
	import_file(dataset, "second")
	saves = 0
	while (
		call("GET", resource("Geo Dataset", dataset))[1]["data"]["import_status"] == "Queued" and saves < 40
	):
		# The job reads all boundaries at its start and changes this one at its end. It is repeated five
		# times at most, so the saves have to come to an end.
		saves += call("PUT", resource("Geo Boundary", last), {"label": f"person {saves}"})[0] == 200
		time.sleep(0.1)
	second = wait_for_import(dataset)
	labels = Counter(row["label"].split()[0] for row in boundaries(dataset, "label"))
	ok = second["import_status"] == "Complete" and labels == {"second": BOUNDARIES} and saves > 0
	for row in boundaries(dataset, "name"):
		call("DELETE", resource("Geo Boundary", row["name"]))
	call("DELETE", resource("Geo Dataset", dataset))
	return annotate(
		ok,
		"Import during changes",
		f"first={first['import_status']} second={second['import_status']} saves in between={saves} "
		f"labels={dict(labels)} error={second.get('import_error') or '-'}",
	)


def check_two_spellings_of_a_name() -> bool:
	"""Two spellings of one new name at the same moment: the second one is refused."""
	rounds, accepted_twice = 10, 0
	for _round in range(rounds):
		token = uuid.uuid4().hex[:8]
		with ThreadPoolExecutor(2) as pool:
			answers = list(
				pool.map(
					lambda name: call("POST", resource("Camera Area"), {"area_name": name}),
					(f"Gate {token}", f"GATE {token}"),
				)
			)
		created = [answer["data"]["name"] for status, answer in answers if status == 200]
		accepted_twice += len(created) == 2
		for name in created:
			call("DELETE", resource("Camera Area", name))
	return annotate(
		accepted_twice == 0,
		"Two spellings at the same moment",
		f"{rounds - accepted_twice} of {rounds} pairs had one refused; accepted twice={accepted_twice}",
	)


def main() -> int:
	# The administrator of the throwaway site, as in the other checks of this workflow.
	status, answer = call("POST", "/api/method/login", {"usr": "Administrator", "pwd": "admin"})
	if status != 200:
		annotate(False, "Live concurrency", f"login answered HTTP {status}: {str(answer)[-1500:]}")
		return 1
	results = [
		check_simultaneous_events(),
		check_import_that_is_disturbed(),
		check_two_spellings_of_a_name(),
	]
	return 0 if all(results) else 1


if __name__ == "__main__":
	sys.exit(main())
