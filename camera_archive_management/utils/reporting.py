from __future__ import annotations

from frappe import _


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
