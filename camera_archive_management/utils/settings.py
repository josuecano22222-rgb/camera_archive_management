"""Settings that count from the first day, also on a site where nobody saved the form yet."""

from __future__ import annotations

import frappe
from frappe.utils import cint

DEFAULTS = {
	"event_drift_warning_hours": 72,
	"verification_max_age_days": 365,
	"local_tile_min_zoom": 0,
	"local_tile_max_zoom": 18,
}


def int_setting(fieldname: str) -> int:
	"""Frappe reads a number that was never saved as 0, which means "off" for some settings."""
	stored = frappe.db.get_singles_dict("CAM Geo Settings").get(fieldname)
	return DEFAULTS[fieldname] if stored in (None, "") else cint(stored)


def save_missing_defaults() -> None:
	"""The form shows 0 for a new setting and would store that with the next save."""
	stored = frappe.db.get_singles_dict("CAM Geo Settings")
	if not stored:
		return  # A form that was never saved starts with the defaults.
	for fieldname, value in DEFAULTS.items():
		if stored.get(fieldname) in (None, ""):
			frappe.db.set_single_value("CAM Geo Settings", fieldname, value, update_modified=False)
