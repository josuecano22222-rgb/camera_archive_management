"""Data for Dashboard Charts, in the order that a chart needs.

Frappe v16 leaves out the order of grouped lists on PostgreSQL (frappe/database/query.py). Its
charts rely on that order. Siraj also overrides the global chart endpoint, so the before-request
hook cooperates with its dispatch: it patches Frappe's time-series helper and localizes Camera
fixed groups after native caching. The Camera override is a fallback when it is selected instead.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from functools import wraps
from typing import Any

import frappe

# Frappe v16 has no hook for these helpers. The before-request patches are limited to Camera
# time series and fixed group labels; Siraj's global endpoint and other charts keep their behavior.
from frappe.desk.doctype.dashboard_chart import (  # nosemgrep: frappe-monkey-patching-not-allowed
	dashboard_chart,
)
from frappe.query_builder.functions import Date
from frappe.utils import get_datetime, now_datetime
from frappe.utils.dashboard import cache_source
from frappe.utils.data import format_date
from frappe.utils.dateutils import get_from_date_from_timespan, get_period, get_period_beginning

from camera_archive_management.utils.database import is_postgres
from camera_archive_management.utils.localization import VALUES, display_value, group_value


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
	"""Answer Camera charts on PostgreSQL and preserve Siraj's group sorting for other charts."""
	request = dict(locals())
	if _needs_order(chart_name, chart):
		data = _get_in_order(**request)
		source = _load(chart_name, chart)
		return _localized_groups(source, data) if _camera_chart(source) else data
	data = dashboard_chart.get(**request)
	if data and data.get("datasets"):
		source = _load(chart_name, chart)
		if _camera_chart(source):
			data = _localized_groups(source, data)
		if source.chart_type == "Group By":
			return _largest_first(data)
	return data


def _camera_chart(source) -> bool:
	return bool(
		source.document_type
		and source.chart_type in ("Count", "Sum", "Average", "Group By")
		and source.type != "Heatmap"
		and frappe.get_meta(source.document_type).module == "Camera Archive Management"
	)


def _needs_order(chart_name: str | None, chart: str | dict | None) -> bool:
	return bool(is_postgres() and _camera_chart(_load(chart_name, chart)))


def install() -> None:
	"""Keep Camera time series ordered and translate fixed groups even when Siraj owns dispatch."""
	original = dashboard_chart.get_chart_config
	if getattr(original, "_camera_chart_order", False) is not True:

		@wraps(original)
		def get_chart_config(chart, filters, timespan, timegrain, from_date, to_date):
			if is_postgres() and _camera_chart(chart) and chart.chart_type != "Group By":
				return _time_series(chart, filters, timespan, timegrain, from_date, to_date)
			return original(chart, filters, timespan, timegrain, from_date, to_date)

		get_chart_config._camera_chart_order = True
		dashboard_chart.get_chart_config = get_chart_config

	original_group = dashboard_chart.get_group_by_chart_config
	if getattr(original_group, "_camera_raw_groups", False) is not True:

		@wraps(original_group)
		def get_group_by_chart_config(chart, filters):
			if _camera_select_group(chart):
				return _raw_groups(chart, filters)
			return original_group(chart, filters)

		get_group_by_chart_config._camera_raw_groups = True
		dashboard_chart.get_group_by_chart_config = get_group_by_chart_config

	original_get = dashboard_chart.get
	if getattr(original_get, "_camera_chart_localization", False) is not True:

		@wraps(original_get)
		def get(*args, **kwargs):
			data = original_get(*args, **kwargs)
			if data and data.get("datasets"):
				chart_name = kwargs.get("chart_name") or (args[0] if args else None)
				chart = kwargs.get("chart") or (args[1] if len(args) > 1 else None)
				source = _load(chart_name, chart)
				if _camera_chart(source):
					return _localized_groups(source, data)
			return data

		get._camera_chart_localization = True
		dashboard_chart.get = get


def _load(chart_name: str | None, chart: str | dict | None):
	if chart_name:
		return frappe.get_doc("Dashboard Chart", chart_name)
	if chart is not None and not isinstance(chart, (str, dict)):
		# Frappe's cache decorator passes the loaded Document when no_cache is set.
		return chart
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
	refresh=None,
) -> dict | None:
	source = _load(chart_name, chart)
	filters = frappe.parse_json(filters) or frappe.parse_json(source.filters_json) or []
	filters = [*filters, [source.document_type, "docstatus", "<", 2]]
	if source.chart_type == "Group By":
		data = (
			_raw_groups(source, filters)
			if _camera_select_group(source)
			else dashboard_chart.get_group_by_chart_config(source, filters)
		)
		return _largest_first(data)

	timespan = timespan or source.timespan
	if timespan == "Select Date Range":
		from_date = get_datetime(from_date or source.from_date) if from_date or source.from_date else None
		to_date = get_datetime(to_date or source.to_date) if to_date or source.to_date else None
	return _time_series(source, filters, timespan, time_interval or source.time_interval, from_date, to_date)


def _group_field(chart):
	field = str(getattr(chart, "group_by_based_on", "") or "").split(".")[-1].strip("`")
	if field == "status":
		field = {
			"Camera Incident Case": "case_status",
			"CAM Vehicle": "vehicle_status",
			"Camera Account": "account_status",
		}.get(getattr(chart, "document_type", None), field)
	return field


def _camera_select_group(chart) -> bool:
	if not _camera_chart(chart) or getattr(chart, "chart_type", None) != "Group By":
		return False
	field = _group_field(chart)
	if field not in VALUES:
		return False
	meta = frappe.get_meta(chart.document_type).get_field(chart.group_by_based_on)
	return bool(meta and meta.fieldtype == "Select")


def _raw_groups(chart, filters):
	"""Keep canonical Select values in native caches; translate only at the response boundary."""
	doctype = chart.document_type
	field = chart.group_by_based_on
	aggregate = dashboard_chart.get_aggregate_function(chart.group_by_type)
	value = chart.aggregate_function_based_on or "1"
	rows = frappe.get_list(
		doctype,
		fields=[f"{field} as name", {aggregate: value, "as": "count"}],
		filters=filters,
		parent_doctype=chart.parent_document_type,
		group_by=field if "." in field else f"`tab{doctype}`.`{field}`",
		order_by="count desc",
		ignore_ifnull=True,
	)
	if not rows:
		return None
	return {
		"labels": [row.name for row in rows],
		"datasets": [{"name": chart.name, "values": [row["count"] for row in rows]}],
	}


def _localized_groups(chart, data: dict | None) -> dict | None:
	if not data:
		return data
	field = _group_field(chart)
	name = getattr(chart, "name", None) or getattr(chart, "chart_name", None)
	datasets = data.get("datasets")
	translate_groups = (
		getattr(chart, "chart_type", None) == "Group By"
		and field in VALUES
		and isinstance(data.get("labels"), list)
	)
	translate_name = (
		name
		and isinstance(datasets, list)
		and len(datasets) == 1
		and isinstance(datasets[0], dict)
		and "name" in datasets[0]
	)
	if translate_groups or translate_name:
		data = deepcopy(data)
		if translate_groups:
			data["labels"] = [group_value(field, label) for label in data["labels"]]
		if translate_name:
			data["datasets"][0]["name"] = display_value("chart_name", name)
	return data


def _largest_first(data: dict | None) -> dict | None:
	if data and data.get("datasets") and isinstance(data.get("labels"), list):
		data = deepcopy(data)
		values = data["datasets"][0]["values"]
		groups = sorted(
			zip(data["labels"], values, strict=True),
			key=lambda group: (-(group[1] or 0), str(group[0] or "")),
		)
		data["labels"] = [label for label, _value in groups]
		data["datasets"][0]["values"] = [value for _label, value in groups]
	return data


def _time_series(chart, filters: list, timespan: str, interval: str, from_date, to_date) -> dict:
	"""Do what Frappe's ``get_chart_config`` does, with one row per day and in the order of time."""
	to_date = get_datetime(to_date) if to_date else now_datetime()
	from_date = (
		get_datetime(from_date)
		if from_date
		else get_period_beginning(get_from_date_from_timespan(to_date, timespan), interval)
	)
	from_date = from_date.strftime("%Y-%m-%d")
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
		"datasets": [
			{"name": display_value("chart_name", chart.name), "values": [value for _end, value in periods]}
		],
	}
