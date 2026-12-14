"""Explicitly opt-in Nominatim fallback; no caller-controlled host or URL."""

from __future__ import annotations

import hashlib
import json
import time

import frappe
from frappe import _

NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"


def _cache_ttl_seconds(settings) -> int:
	"""Use the administrator setting while bounding cache retention to one year."""
	try:
		days = int(settings.online_cache_days or 30)
	except (TypeError, ValueError):
		days = 30
	return max(1, min(days, 365)) * 86400


def reverse_lookup(latitude: float, longitude: float) -> dict | None:
	settings = frappe.get_single("CAM Geo Settings")
	if not settings.enable_online_geocoder or settings.online_provider != "Nominatim (OpenStreetMap)":
		return None
	user_agent = (settings.online_user_agent or "").strip()
	if not user_agent:
		frappe.throw(
			_("External geocoding is enabled without a contact-bearing User-Agent."), frappe.ValidationError
		)

	cache_key = f"cam:geo:nominatim:{latitude:.5f}:{longitude:.5f}"
	cached = frappe.cache.get_value(cache_key)
	if cached:
		try:
			return json.loads(cached)
		except (TypeError, json.JSONDecodeError):
			pass

	# Enforce both the administrator's per-minute cap and Nominatim's
	# one-request-per-second policy across all workers with Redis primitives.
	redis = frappe.cache
	minute = int(time.time() // 60)
	minute_key = redis.make_key(f"cam:geo:nominatim:minute:{minute}")
	request_count = redis.incr(minute_key)
	if request_count == 1:
		redis.expire(minute_key, 61)
	if request_count > int(settings.online_rate_limit_per_min or 30):
		frappe.throw(_("External geocoder per-minute limit reached."), frappe.TooManyRequestsError)
	gap_key = redis.make_key("cam:geo:nominatim:last-request")
	if not redis.set(gap_key, str(time.time()), nx=True, ex=1):
		frappe.throw(_("External geocoder is rate limited; retry shortly."), frappe.TooManyRequestsError)

	try:
		import requests

		response = requests.get(
			NOMINATIM_REVERSE_URL,
			params={
				"format": "jsonv2",
				"lat": latitude,
				"lon": longitude,
				"zoom": 18,
				"addressdetails": 1,
			},
			headers={"User-Agent": user_agent, "Accept-Language": "en"},
			timeout=(3.05, 8),
			allow_redirects=False,
		)
		response.raise_for_status()
		payload = response.json()
		result = {
			"provider": "Nominatim (OpenStreetMap)",
			"display_name": str(payload.get("display_name") or "")[:1000],
			"address": payload.get("address") if isinstance(payload.get("address"), dict) else {},
			"provenance": "external_provider",
			"confidence": 0.5,
			"ambiguous": not bool(payload.get("display_name")) or not bool(payload.get("address")),
		}
		frappe.cache.set_value(cache_key, json.dumps(result), expires_in_sec=_cache_ttl_seconds(settings))
		return result
	except Exception as exc:
		frappe.logger("camera_archive_management.geo").warning(
			"External reverse-geocoding failed: %s", str(exc)[:250]
		)
		return None


def search_lookup(query: str) -> list[dict]:
	"""Search Nominatim only when the site administrator enabled the online geocoder."""
	settings = frappe.get_single("CAM Geo Settings")
	if not settings.enable_online_geocoder or settings.online_provider != "Nominatim (OpenStreetMap)":
		return []
	user_agent = (settings.online_user_agent or "").strip()
	if not user_agent:
		frappe.throw(
			_("External geocoding is enabled without a contact-bearing User-Agent."), frappe.ValidationError
		)
	query = (query or "").strip()
	if not query:
		return []
	cache_key = f"cam:geo:nominatim:search:{hashlib.sha256(query.casefold().encode('utf-8')).hexdigest()}"
	cached = frappe.cache.get_value(cache_key)
	if cached:
		try:
			payload = json.loads(cached)
			return payload if isinstance(payload, list) else []
		except (TypeError, json.JSONDecodeError):
			pass

	redis = frappe.cache
	minute = int(time.time() // 60)
	minute_key = redis.make_key(f"cam:geo:nominatim:minute:{minute}")
	request_count = redis.incr(minute_key)
	if request_count == 1:
		redis.expire(minute_key, 61)
	if request_count > int(settings.online_rate_limit_per_min or 30):
		frappe.throw(_("External geocoder per-minute limit reached."), frappe.TooManyRequestsError)
	gap_key = redis.make_key("cam:geo:nominatim:last-request")
	if not redis.set(gap_key, str(time.time()), nx=True, ex=1):
		frappe.throw(_("External geocoder is rate limited; retry shortly."), frappe.TooManyRequestsError)

	try:
		import requests

		response = requests.get(
			NOMINATIM_SEARCH_URL,
			params={"format": "jsonv2", "q": query, "limit": 8, "addressdetails": 1},
			headers={"User-Agent": user_agent, "Accept-Language": "en"},
			timeout=(3.05, 8),
			allow_redirects=False,
		)
		response.raise_for_status()
		payload = response.json()
		results = []
		for item in payload if isinstance(payload, list) else []:
			try:
				latitude, longitude = float(item["lat"]), float(item["lon"])
			except (KeyError, TypeError, ValueError):
				continue
			if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
				continue
			results.append(
				{
					"label": str(item.get("display_name") or "")[:500],
					"latitude": str(item["lat"]),
					"longitude": str(item["lon"]),
					"address": item.get("address") if isinstance(item.get("address"), dict) else {},
					"provider": "Nominatim (OpenStreetMap)",
				}
			)
		frappe.cache.set_value(
			cache_key, json.dumps(results, ensure_ascii=False), expires_in_sec=_cache_ttl_seconds(settings)
		)
		return results
	except Exception as exc:
		frappe.logger("camera_archive_management.geo").warning(
			"External location search failed: %s", type(exc).__name__
		)
		return []
