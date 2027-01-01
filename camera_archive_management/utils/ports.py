"""The Camera Port field accepts several ports at once.

One field keeps connection details on the Camera record. The user enters ports separated by
commas, spaces, or new lines; the value is validated as a list of ports on save and stored in a
canonical ascending form so that reading it back (map payloads, CSV export, reports) is stable.

Messages are plain strings: the controller wraps them in frappe.throw, which translates them.
"""

from __future__ import annotations

import re

PORT_MIN = 1
PORT_MAX = 65535
MAX_PORTS = 32

_SEPARATORS = re.compile(r"[\s,;]+")


def parse_ports(value) -> list[int]:
	"""Split a port field value into a validated, de-duplicated, ascending list of ports.

	Raises ValueError with a message that names the offending entry.
	"""
	if value is None:
		return []
	if isinstance(value, bool):
		raise ValueError(f"{value} is not a whole port number.")

	if isinstance(value, int):
		tokens = [str(value)]
	else:
		tokens = [token for token in _SEPARATORS.split(str(value)) if token]

	ports: list[int] = []
	seen: set[int] = set()
	for token in tokens:
		if not token.isdigit():
			raise ValueError(f"Port {token} is not a whole port number.")
		port = int(token)
		if not PORT_MIN <= port <= PORT_MAX:
			raise ValueError(f"Port {token} must be between {PORT_MIN} and {PORT_MAX}.")
		if port in seen:
			raise ValueError(f"Port {port} is listed more than once.")
		seen.add(port)
		ports.append(port)

	if len(ports) > MAX_PORTS:
		raise ValueError(f"At most {MAX_PORTS} ports can be listed.")
	return sorted(ports)


def normalize_ports(value) -> str:
	"""The canonical stored form: ascending ports joined with ", "."""
	return ", ".join(str(port) for port in parse_ports(value))


def port_text(value) -> str:
	"""The stored display form for payloads and exports; empty when there is no value."""
	if value is None:
		return ""
	text = str(value).strip()
	return text or ""


def port_list(value) -> list[int]:
	"""Lenient read for payloads and reports: never raises; invalid entries are skipped."""
	try:
		return parse_ports(value)
	except ValueError:
		ports: list[int] = []
		seen: set[int] = set()
		for token in _SEPARATORS.split(str(value)):
			if not token.isdigit():
				continue
			port = int(token)
			if PORT_MIN <= port <= PORT_MAX and port not in seen:
				seen.add(port)
				ports.append(port)
		return sorted(ports)
