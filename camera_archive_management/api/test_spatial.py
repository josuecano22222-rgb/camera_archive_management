"""Camera geographic search and resolution delegate to Siraj, never to archive data."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase

from camera_archive_management.api import spatial
from camera_archive_management.geo import online, resolver, siraj
from camera_archive_management.tests.factory import make_camera


class TestLocationSearch(IntegrationTestCase):
	def setUp(self):
		super().setUp()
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

	def test_siraj_gazetteer_and_admin_references_are_adapted_without_research_records(self):
		place = {"name_en": "Dronten", "point": ["52.525", "5.718"]}
		region = {"name_en": "Flevoland", "centroid": ["52.526", "5.719"]}
		search = Mock(side_effect=[{"places": [place, {"name_en": "No point"}]}, {"regions": [region]}])
		with (
			patch.object(
				spatial.siraj,
				"module",
				return_value=SimpleNamespace(parse_coordinate_query=lambda value: None),
			),
			patch.object(spatial.siraj, "read", search),
			patch.object(spatial.natural_earth, "search_countries", return_value=[]),
		):
			results = spatial.search_locations("Dronten")
		self.assertEqual(
			results,
			[
				{
					"label": "Dronten",
					"latitude": "52.525",
					"longitude": "5.718",
					"address": {},
					"provider": "Siraj Gazetteer",
				},
				{
					"label": "Flevoland",
					"latitude": "52.526",
					"longitude": "5.719",
					"address": {},
					"provider": "Siraj Administrative Area",
				},
			],
		)
		self.assertEqual([call.kwargs["scope"] for call in search.call_args_list], ["places", "regions"])
		self.assertTrue(all(call.kwargs["limit"] == 8 for call in search.call_args_list))

	def test_coordinate_search_keeps_exact_values_and_does_not_search_research_records(self):
		with (
			patch.object(
				spatial.siraj,
				"module",
				return_value=SimpleNamespace(
					parse_coordinate_query=lambda value: {"lat": "52.5250000", "lon": "5.7180000"}
				),
			),
			patch.object(
				spatial,
				"resolve_point",
				return_value={"admin_chain": {"country": {"name_en": "Netherlands"}}},
			) as resolve,
			patch.object(spatial.siraj, "read") as read,
		):
			result = spatial.search_locations("52.5250000, 5.7180000")
		self.assertEqual(
			result,
			[
				{
					"label": "Netherlands",
					"latitude": "52.5250000",
					"longitude": "5.7180000",
					"address": {},
					"provider": "Siraj Coordinate",
				}
			],
		)
		resolve.assert_called_once_with("52.5250000", "5.7180000")
		read.assert_not_called()

	def test_natural_earth_country_results_supplement_siraj(self):
		country = {
			"label": "Netherlands",
			"latitude": "52.3",
			"longitude": "4.9",
			"address": {},
			"provider": "Siraj Natural Earth",
		}
		with (
			patch.object(
				spatial.siraj,
				"module",
				return_value=SimpleNamespace(parse_coordinate_query=lambda value: None),
			),
			patch.object(spatial.siraj, "read", return_value={}),
			patch.object(spatial.natural_earth, "search_countries", return_value=[country]),
		):
			self.assertEqual(spatial.search_locations("Netherlands"), [country])

	def test_reverse_lookup_requires_explicit_post_for_external_access(self):
		with (
			patch.object(spatial.frappe, "request", SimpleNamespace(method="GET")),
			patch.object(spatial, "resolve_point") as resolve,
		):
			with self.assertRaises(frappe.PermissionError):
				spatial.resolve_coordinates("52.3", "4.9", allow_external=1)
		resolve.assert_not_called()
		with (
			patch.object(spatial.frappe, "request", SimpleNamespace(method="POST")),
			patch.object(spatial, "resolve_point", return_value={}) as resolve,
		):
			spatial.resolve_coordinates("52.3", "4.9", allow_external="1")
		resolve.assert_called_once_with("52.3", "4.9", dataset=None, radius_m=None, allow_external=True)

	def test_explicit_country_filter_reaches_siraj(self):
		with patch.object(spatial, "resolve_point", return_value={}) as resolve:
			spatial.resolve_coordinates("52.3", "4.9", country_code="NL")
		resolve.assert_called_once_with(
			"52.3", "4.9", dataset=None, radius_m=None, allow_external=False, country_code="NL"
		)

	def test_invalid_external_flag_is_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			spatial.resolve_coordinates("52.3", "4.9", allow_external="yes")

	def test_bulk_resolution_requires_camera_read_and_geo_permission(self):
		camera = make_camera()
		with patch.object(frappe, "has_permission", return_value=False):
			with self.assertRaises(frappe.PermissionError):
				spatial.queue_camera_resolution(json.dumps([camera.name]))
		with (
			patch.object(
				frappe,
				"has_permission",
				side_effect=lambda doctype, action, *args: doctype == "CAM Geo Settings",
			),
			patch.object(spatial, "get_dataset"),
		):
			with self.assertRaises(frappe.PermissionError):
				spatial.queue_camera_resolution(json.dumps([camera.name]))

	def test_legacy_dataset_import_is_rejected(self):
		with patch.object(frappe, "has_permission", return_value=True):
			with self.assertRaisesRegex(frappe.ValidationError, "Siraj Research"):
				spatial.queue_geo_dataset_import("legacy")


class TestSirajResolutionAdapter(IntegrationTestCase):
	def test_reverse_delegates_to_siraj_without_archive_network_or_data(self):
		local = {"admin_chain": {}, "candidates": [], "provenance": []}
		with (
			patch.object(resolver.frappe.db, "get_single_value", return_value=None),
			patch.object(resolver.siraj, "read", return_value=local) as read,
		):
			result = resolver.resolve_point("52.3", "4.9", allow_external=False)
		read.assert_called_once_with("resolve", "resolve_point", latitude=52.3, longitude=4.9, use_online=0)
		self.assertEqual(result["coordinates"], {"latitude": "52.3", "longitude": "4.9"})
		self.assertEqual(result["provenance"], "no_local_match")

	def test_configured_country_filter_uses_latest_siraj_resolution_contract(self):
		local = {"admin_chain": {}, "provenance": [], "depth": {"reached": 1}}
		with (
			patch.object(resolver.frappe.db, "get_single_value", return_value=None),
			patch.object(
				resolver.siraj,
				"module",
				return_value=SimpleNamespace(
					configured_country_code=lambda code: "NL" if code == "Netherlands" else None
				),
			),
			patch.object(resolver.siraj, "read", return_value=local) as read,
		):
			result = resolver.resolve_point("52.3", "4.9", country_code="Netherlands")
			read.assert_called_once_with(
				"resolve", "resolve_point", latitude=52.3, longitude=4.9, use_online=0, country_code="NL"
			)
			self.assertEqual(result["depth"], {"reached": 1})
			read.reset_mock()
			resolver.resolve_point("52.3", "4.9", country_code="unconfigured")
			read.assert_called_once_with(
				"resolve", "resolve_point", latitude=52.3, longitude=4.9, use_online=0
			)
			with self.assertRaises(frappe.ValidationError):
				resolver.resolve_point("52.3", "4.9", country_code=123)

	def test_external_reverse_only_when_siraj_allows_fallback(self):
		local = {"admin_chain": {}, "provenance": []}
		external = {
			"provider": "configured",
			"admin_chain": {},
			"raw": {"display_name": "Dronten", "address": {"town": "Dronten"}},
		}
		with (
			patch.object(resolver.frappe.db, "get_single_value", return_value=None),
			patch.object(resolver.siraj, "read", side_effect=[local, True, external]) as read,
		):
			result = resolver.resolve_point("52.3", "4.9", allow_external=True)
		self.assertEqual(result["external_result"]["display_name"], "Dronten")
		self.assertEqual(read.call_args_list[1].args, ("online", "should_fallback"))
		self.assertEqual(read.call_args_list[2].args, ("online", "lookup"))
		with (
			patch.object(resolver.frappe.db, "get_single_value", return_value=None),
			patch.object(resolver.siraj, "read", side_effect=[local, False]) as read,
		):
			result = resolver.resolve_point("52.3", "4.9", allow_external=True)
		self.assertNotIn("external_result", result)
		self.assertEqual(read.call_count, 2)

	def test_dataset_cannot_silently_change_siraj_configuration(self):
		with patch.object(resolver.frappe.db, "get_single_value", return_value="active"):
			self.assertEqual(resolver.get_dataset(), "active")
			self.assertEqual(resolver.get_dataset("active"), "active")
			with self.assertRaises(frappe.ValidationError):
				resolver.get_dataset("other")
			for invalid in (123, "x" * 141):
				with self.subTest(invalid=invalid), self.assertRaises(frappe.ValidationError):
					resolver.get_dataset(invalid)

	def test_online_compatibility_adapter_delegates(self):
		with patch.object(siraj, "read", return_value={"provider": "Siraj"}) as read:
			self.assertEqual(online.reverse_lookup("52.3", "4.9"), {"provider": "Siraj"})
		read.assert_called_once_with("online", "lookup", lat=52.3, lon=4.9)


if __name__ == "__main__":
	import unittest

	unittest.main()
