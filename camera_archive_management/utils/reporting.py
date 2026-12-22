from __future__ import annotations

from datetime import date

from frappe import _

# A corrected Motion Event is cancelled and amended, so both copies stay in the table. Every map,
# statistic and report counts drafts and submitted events, never the cancelled original.
NOT_CANCELLED = {"docstatus": ["<", 2]}


def take_limited_rows(rows: list, limit: int) -> tuple[list, bool]:
	"""Return at most ``limit`` rows and whether the query contained more."""
	return rows[:limit], len(rows) > limit


def add_limit_warning(summary: list[dict], limit: int, truncated: bool) -> None:
	"""Make report truncation visible instead of presenting a partial aggregate as complete."""
	if truncated:
		summary.append(
			{
				"label": _("Partial Results (limit {0})").format(limit),
				"value": limit,
				"indicator": "orange",
			}
		)


def movement_filters(start: date | None, end: date | None) -> dict:
	"""Motion Event filters for whole days of site time, without cancelled originals."""
	filters = dict(NOT_CANCELLED)
	if start and end:
		filters["detected_at"] = ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]]
	elif start:
		filters["detected_at"] = [">=", f"{start} 00:00:00"]
	elif end:
		filters["detected_at"] = ["<=", f"{end} 23:59:59"]
	return filters
