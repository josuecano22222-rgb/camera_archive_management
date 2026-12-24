"""Request limits. They protect the server from a script or a stuck browser, not from normal work."""

from __future__ import annotations

import inspect

from frappe.rate_limiter import rate_limit

# Colleagues often share one IP address. Frappe before 16.54 can only count requests per address.
PER_USER = {"user_based": True} if "user_based" in inspect.signature(rate_limit).parameters else {}


def limit_per_user(requests: int):
	"""Allow this many requests per minute for each user."""
	return rate_limit(limit=requests, seconds=60, **PER_USER)
