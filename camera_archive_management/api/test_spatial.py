from __future__ import annotations

from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import spatial
from camera_archive_management.geo import online


class TestLocationSearch(IntegrationTestCase):
	def setUp(self):
		self.original_user = frappe.session.user
		self.addCleanup(frappe.set_user, self.original_user)
		frappe.set_user("Administrator")

	def test_guest_and_users_without_camera_read_are_rejected(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			spatial.search_locations("Dronten")

		frappe.set_user("Administrator")
		with patch.object(frappe, "has_permission", return_value=False):
			with self.assertRaises(frappe.PermissionError):
				spatial.search_locations("Dronten")

	def test_search_requires_a_bounded_query(self):
		with patch.object(frappe, "has_permission", return_value=True):
			for query in (" ", "x", "x" * 181, None, 123):
				with self.subTest(query=query), self.assertRaises(frappe.ValidationError):
					spatial.search_locations(query)

	def test_local_gazetteer_matches_precede_online_fallback(self):
		place = frappe._dict(
			place_name="Dronten", latitude="52.525", longitude="5.718", admin_area="ADMIN-1"
		)
		area = frappe._dict(label="Dronten municipality", latitude="52.526", longitude="5.719")
		with (
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(frappe.db, "get_single_value", return_value="DATASET-1"),
			patch.object(frappe, "get_all", side_effect=[[place], [area]]) as get_all,
			patch.object(frappe.db, "get_value", return_value="Flevoland"),
			patch.object(spatial, "search_lookup") as external,
		):
			results = spatial.search_locations("Dronten")

		self.assertEqual(len(results), 2)
		self.assertEqual(results[0]["label"], "Dronten, Flevoland")
		self.assertEqual(results[0]["provider"], "Local Geo Gazetteer")
		self.assertEqual(results[1]["provider"], "Local Geo Administrative Area")
		self.assertEqual(get_all.call_args_list[0].kwargs["filters"]["dataset"], "DATASET-1")
		external.assert_not_called()

	def test_online_fallback_is_consulted_only_when_local_search_has_no_matches(self):
		external_result = {"label": "Dronten, Netherlands", "latitude": "52.525", "longitude": "5.718"}
		with (
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(frappe.db, "get_single_value", return_value=None),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(spatial, "search_lookup", return_value=[external_result]) as external,
		):
			self.assertEqual(spatial.search_locations("Dronten"), [external_result])
		external.assert_called_once_with("Dronten")


class TestOnlineLocationSearch(IntegrationTestCase):
	def test_cache_ttl_honors_setting_and_stays_within_safe_bounds(self):
		self.assertEqual(online._cache_ttl_seconds(frappe._dict(online_cache_days=7)), 7 * 86400)
		self.assertEqual(online._cache_ttl_seconds(frappe._dict(online_cache_days=0)), 30 * 86400)
		self.assertEqual(online._cache_ttl_seconds(frappe._dict(online_cache_days=9999)), 365 * 86400)

	def test_provider_is_not_contacted_when_online_geocoding_is_disabled(self):
		settings = frappe._dict(enable_online_geocoder=0, online_provider="Disabled")
		with patch.object(frappe, "get_single", return_value=settings):
			self.assertEqual(online.search_lookup("Dronten"), [])

	def test_enabled_provider_results_are_validated_and_cached(self):
		settings = frappe._dict(
			enable_online_geocoder=1,
			online_provider="Nominatim (OpenStreetMap)",
			online_user_agent="camera-archive-test (ops@example.invalid)",
			online_rate_limit_per_min=30,
			online_cache_days=30,
		)
		redis = Mock()
		redis.get_value.return_value = None
		redis.make_key.side_effect = lambda key: key
		redis.incr.return_value = 1
		redis.set.return_value = True
		response = Mock()
		response.json.return_value = [
			{
				"display_name": "Dronten, Netherlands",
				"lat": "52.525",
				"lon": "5.718",
				"address": {"town": "Dronten"},
			},
			{"display_name": "Invalid result", "lat": "999", "lon": "5"},
		]
		with (
			patch.object(frappe, "get_single", return_value=settings),
			patch.object(frappe, "cache", redis),
			patch("requests.get", return_value=response) as request,
		):
			results = online.search_lookup("Dronten")

		self.assertEqual(len(results), 1)
		self.assertEqual(results[0]["label"], "Dronten, Netherlands")
		self.assertEqual(results[0]["provider"], "Nominatim (OpenStreetMap)")
		request.assert_called_once()
		self.assertEqual(request.call_args.kwargs["timeout"], (3.05, 8))
		self.assertFalse(request.call_args.kwargs["allow_redirects"])
		redis.set_value.assert_called_once()
		self.assertEqual(redis.set_value.call_args.kwargs["expires_in_sec"], 30 * 86400)


if __name__ == "__main__":
	import unittest

	unittest.main()
