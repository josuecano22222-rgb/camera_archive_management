"""Concurrency-safe wrapper for Frappe's form_tour.update_user_status endpoint.

On MariaDB, concurrent requests updating ``tabUser.onboarding_status`` for the
same user (e.g. when multiple onboarding tours initialize on Desk load) raise
error 1020 ("Record has changed since last read in table 'tabUser'"), which
Frappe wraps as ``QueryDeadlockError`` and returns as HTTP 500.

This override retries the update with a fresh snapshot (``frappe.db.rollback()``)
and short jittered backoff so concurrent updates succeed cleanly.
"""

from __future__ import annotations

import random
import time

import frappe
from frappe.desk.doctype.form_tour import form_tour as _form_tour

MAX_ATTEMPTS = 5
BASE_DELAY_SECONDS = 0.03


@frappe.whitelist(methods=["POST", "PUT"])
def update_user_status(value: str, step: str | None = None) -> None:
	"""Update ``User.onboarding_status`` while retrying on deadlock errors."""
	last_error: Exception | None = None
	for attempt in range(MAX_ATTEMPTS):
		try:
			_form_tour.update_user_status(value=value, step=step)
			return
		except frappe.QueryDeadlockError as exc:
			last_error = exc
			frappe.db.rollback()
			if attempt == MAX_ATTEMPTS - 1:
				break
			delay = BASE_DELAY_SECONDS * (attempt + 1) + random.uniform(0.01, 0.04)
			time.sleep(delay)
	if last_error is not None:
		raise last_error
