"""Compatibility adapter for Siraj's reverse geocoder; no archive network requests."""

from camera_archive_management.geo import siraj


def reverse_lookup(latitude, longitude):
	return siraj.read("online", "lookup", lat=float(latitude), lon=float(longitude))


def search_lookup(query):
	# Siraj v2.14.0 provides textual search for its local reference data, not an
	# external text geocoder. The public Camera search endpoint delegates to it.
	from camera_archive_management.api.spatial import search_locations

	return search_locations(query)
