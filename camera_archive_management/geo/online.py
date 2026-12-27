"""Compatibility adapter for Siraj's reverse geocoder; no archive network requests."""

from camera_archive_management.geo import siraj


def reverse_lookup(latitude, longitude):
	return siraj.read("online", "lookup", lat=float(latitude), lon=float(longitude))
