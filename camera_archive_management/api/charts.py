"""Data for Dashboard Charts, in the order that a chart needs.

Frappe v16 leaves out the order of every grouped list on PostgreSQL (frappe/database/query.py). Its
charts rely on that order: a time series then puts nearly all records on one day, and a chart of
groups does not show the largest ones. The next major version corrects it (frappe/frappe#35940). Until
then ``hooks.py`` directs the request for chart data to this module.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import frappe
from frappe import _
from frappe.desk.doctype.dashboard_chart import dashboard_chart
from frappe.query_builder.functions import Date
from frappe.utils import get_datetime, now_datetime
from frappe.utils.dashboard import cache_source
from frappe.utils.data import format_date
from frappe.utils.dateutils import get_from_date_from_timespan, get_period, get_period_beginning

from camera_archive_management.utils.database import is_postgres


@frappe.whitelist(methods=["GET", "POST"])
def get(
	chart_name: str | None = None,
	chart: str | dict[str, Any] | None = None,
	no_cache: bool | int | None = None,
	filters: str | list | dict[str, Any] | None = None,
	from_date: str | datetime | None = None,
	to_date: str | datetime | None = None,
	timespan: str | None = None,
	time_interval: str | None = None,
	heatmap_year: str | int | None = None,
	refresh: bool | int | None = None,
) -> dict | None:
	"""Answer for charts of this app on PostgreSQL, and leave every other chart to Frappe."""
	request = dict(locals())
	return (_get_in_order if _needs_order(chart_name, chart) else dashboard_chart.get)(**request)


def _needs_order(chart_name: str | None, chart: str | dict | None) -> bool:
	if not is_postgres():
		return False
	source = _load(chart_name, chart)
	return bool(
		source.document_type
		and source.chart_type in ("Count", "Sum", "Average", "Group By")
		and source.type != "Heatmap"
		and frappe.get_meta(source.document_type).module == "Camera Archive Management"
	)


def _load(chart_name: str | None, chart: str | dict | None):
	if chart_name:
		return frappe.get_doc("Dashboard Chart", chart_name)
	return frappe._dict(frappe.parse_json(chart) or {})


@cache_source
def _get_in_order(
	chart_name=None,
	chart=None,
	no_cache=None,
	filters=None,
	from_date=None,
	to_date=None,
	timespan=None,
	time_interval=None,
	heatmap_year=None,
) -> dict | None:
	source = _load(chart_name, chart)
	filters = frappe.parse_json(filters) or frappe.parse_json(source.filters_json) or []
	filters = [*filters, [source.document_type, "docstatus", "<", 2]]
	if source.chart_type == "Group By":
		return _largest_first(dashboard_chart.get_group_by_chart_config(source, filters))

	timespan = timespan or source.timespan
	if timespan == "Select Date Range":
		from_date = get_datetime(from_date) if from_date else source.from_date
		to_date = get_datetime(to_date or source.to_date)
	return _time_series(source, filters, timespan, time_interval or source.time_interval, from_date, to_date)


def _largest_first(data: dict | None) -> dict | None:
	if data:
		values = data["datasets"][0]["values"]
		groups = sorted(zip(data["labels"], values, strict=True), key=lambda group: -(group[1] or 0))
		data["labels"] = [label for label, _value in groups]
		data["datasets"][0]["values"] = [value for _label, value in groups]
	return data


def _time_series(chart, filters: list, timespan: str, interval: str, from_date, to_date) -> dict:
	"""Do what Frappe's ``get_chart_config`` does, with one row per day and in the order of time."""
	from_date = from_date or get_period_beginning(get_from_date_from_timespan(to_date, timespan), interval)
	from_date = from_date.strftime("%Y-%m-%d")
	to_date = to_date or now_datetime()
	doctype, field = chart.document_type, chart.based_on
	day = Date(frappe.qb.DocType(doctype)[field])
	query = frappe.qb.get_query(
		doctype,
		fields=[day, {"SUM": chart.value_based_on or "1"}, {"COUNT": "*"}],
		filters=[*filters, [doctype, field, ">=", from_date], [doctype, field, "<=", to_date]],
		ignore_permissions=False,
		parent_doctype=chart.parent_document_type,
	)
	rows = query.groupby(day).orderby(day).run()
	periods = dashboard_chart.get_result(rows, interval, from_date, to_date, chart.chart_type)
	return {
		"labels": [
			format_date(get_period(end, interval), parse_day_first=True)
			if interval in ("Daily", "Weekly")
			else get_period(end, interval)
			for end, _value in periods
		],
		"dates": [str(get_period_beginning(end, interval)) for end, _value in periods],
		"datasets": [{"name": _(chart.name), "values": [value for _end, value in periods]}],
	}
