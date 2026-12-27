"""Requests and jobs that meet each other on a running v16 site (CI upgrade jobs).

1. Eight clients record events at the same moment. Each event takes the next number of one series, and
   by default both databases refuse a transaction that finds that number changed.
2. A Camera location job runs while somebody updates another camera through REST.
3. Two people add the same new name in two spellings at the same moment. Only one of the two may be
   saved, as on MariaDB, whose unique keys ignore case and accents.
4. Several clients create incident cases, which share a separate yearly naming series.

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
CLIENTS, EVENTS_EACH = 8, 10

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


def check_resolution_during_changes() -> bool:
	"""The Camera worker and an operator can write unrelated Camera records at the same time."""
	camera = create("Camera", camera_name=f"CI lookup {uuid.uuid4().hex[:8]}", latitude="0", longitude="0")[
		"name"
	]
	other = create("Camera", camera_name=f"CI update {uuid.uuid4().hex[:8]}")["name"]
	status, queued = call(
		"POST",
		"/api/method/camera_archive_management.api.spatial.queue_camera_resolution",
		{"camera_names": json.dumps([camera])},
	)
	if status != 200 or not queued.get("message", {}).get("queued"):
		raise RuntimeError(f"The Camera resolution was not queued: HTTP {status} {str(queued)[:300]}")
	saves = 0
	for number in range(10):
		status, _ = call("PUT", resource("Camera", other), {"status": "Active" if number % 2 else "Inactive"})
		saves += status == 200
		time.sleep(0.1)
	deadline = time.monotonic() + 120
	result = {}
	while time.monotonic() < deadline:
		status, answer = call("GET", resource("Camera", camera))
		result = answer.get("data", {}) if status == 200 else {}
		if result.get("lookup_resolved_at"):
			break
		time.sleep(0.5)
	ok = bool(result.get("lookup_resolved_at") and result.get("lookup_source") and saves == 10)
	call("DELETE", resource("Camera", camera))
	call("DELETE", resource("Camera", other))
	return annotate(
		ok,
		"Camera resolution during changes",
		f"lookup={result.get('lookup_source') or '-'} resolved={bool(result.get('lookup_resolved_at'))} saves={saves}/10",
	)


def check_simultaneous_cases() -> bool:
	"""Incident cases take a yearly naming-series row and must wait for each other too."""
	clients, cases_each = 4, 5
	prefix = f"CI case {uuid.uuid4().hex[:8]}"

	def client(number: int) -> list[tuple[int, dict]]:
		return [
			call("POST", resource("Camera Incident Case"), {"title": f"{prefix} {number}-{index}"})
			for index in range(cases_each)
		]

	started = time.monotonic()
	with ThreadPoolExecutor(clients) as pool:
		answers = [answer for answers in pool.map(client, range(clients)) for answer in answers]
	seconds = time.monotonic() - started
	names = {answer["data"]["name"] for status, answer in answers if status == 200}
	refused = Counter(
		f"{status} {answer.get('exc_type')}: {str(answer.get('exception') or '').splitlines()[0][:250]}"
		if answer.get("exception")
		else f"{status} {answer.get('exc_type')}"
		for status, answer in answers
		if status != 200
	)
	for name in names:
		call("DELETE", resource("Camera Incident Case", name))
	return annotate(
		len(names) == clients * cases_each,
		"Simultaneous incident cases",
		f"{len(names)} of {clients * cases_each} recorded in {seconds:.1f}s; refused={dict(refused)}",
	)


def check_two_spellings_of_a_name() -> bool:
	"""Two spellings of one new name at the same moment: the second one is refused."""
	rounds, accepted_twice = 10, 0
	for _round in range(rounds):
		token = uuid.uuid4().hex[:8]
		with ThreadPoolExecutor(2) as pool:
			answers = list(
				pool.map(
					lambda name: call("POST", resource("Camera"), {"camera_name": name}),
					(f"Gate {token}", f"GATE {token}"),
				)
			)
		created = [answer["data"]["name"] for status, answer in answers if status == 200]
		accepted_twice += len(created) == 2
		for name in created:
			call("DELETE", resource("Camera", name))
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
		check_resolution_during_changes(),
		check_two_spellings_of_a_name(),
		check_simultaneous_cases(),
	]
	return 0 if all(results) else 1


if __name__ == "__main__":
	sys.exit(main())
