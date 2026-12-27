"""Display translations for fixed Camera values, never arbitrary record names or evidence."""

from __future__ import annotations

CAMERA_TYPES = frozenset({"Fixed", "PTZ", "Dome", "Bullet", "Thermal", "ANPR", "Multi-sensor"})
VEHICLE_TYPES = frozenset(
	{"Passenger car", "Van", "Truck", "Bus", "Motorcycle", "Bicycle", "Emergency vehicle", "Other / unknown"}
)
PROVENANCE = frozenset(
	{
		"Manual",
		"manual",
		"GPS",
		"Address Lookup",
		"Imported",
		"Siraj",
		"Natural Earth",
		"Geocoder",
		"Unknown",
		"local_boundary",
		"local_gazetteer",
		"no_local_match",
		"external_provider",
	}
)
LOCATION_SOURCE = PROVENANCE | {"Manual map", "GPS entry", "Address lookup"}
STATUS = frozenset({"Active", "Inactive", "Maintenance"})
ACTIVE_STATUS = frozenset({"Active", "Inactive"})
LEVEL = frozenset({"Low", "Medium", "High"})
CONFIDENCE = LEVEL | {"Certain", "Probable", "Uncertain"}
VALUES = {
	"status": STATUS,
	"camera_status": STATUS,
	"vehicle_status": ACTIVE_STATUS,
	"account_status": ACTIVE_STATUS,
	"importance": frozenset({"Low", "Medium", "High", "Critical"}),
	"priority": frozenset({"Low", "Medium", "High", "Critical"}),
	"severity": frozenset({"Low", "Medium", "High", "Critical"}),
	"case_status": frozenset({"Open", "In Review", "Closed"}),
	"target_type": frozenset({"Gate", "Road", "Entrance", "Yard", "Other"}),
	"event_source": frozenset({"Manual log", "Imported"}),
	"compass": frozenset(
		{"N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"}
	),
	"tile_label": frozenset(
		{
			"Local map",
			"Natural Earth Vector — Siraj Research",
			"Standard (OpenStreetMap)",
			"Aerial — Esri World Imagery",
			"Hybrid — Esri Imagery + Labels",
			"Stamen Toner (high-contrast B&W)",
			"Stamen Terrain (hillshade)",
			"Stamen Watercolor (artistic)",
			"USGS Topographic (North America)",
			"NASA MODIS True-Color (satellite, daily)",
		}
	),
	"configuration_type": frozenset({"Registration-based", "IP-based", "Email-based"}),
	"sensor_size": frozenset(
		{
			'1/4"',
			'1/3.2"',
			'1/3"',
			'1/2.9"',
			'1/2.8"',
			'1/2.7"',
			'1/2.5"',
			'1/2"',
			'1/1.8"',
			'1/1.2"',
			'2/3"',
			'1"',
		}
	),
	"motion_type": frozenset({"Entry", "Exit"}),
	"confidence": frozenset({"Certain", "Probable", "Uncertain"}),
	"lookup_source": PROVENANCE,
	"location_source": LOCATION_SOURCE,
	"lookup_confidence": CONFIDENCE,
	"location_confidence": CONFIDENCE,
	"fov_shape": frozenset({"Wedge", "360", "Polygon"}),
	"fov_source": frozenset({"Manual", "Estimated", "Surveyed", "Imported"}),
	"fov_confidence": LEVEL,
	"mount_type": frozenset({"Wall", "Pole", "Ceiling"}),
	"indoor_outdoor": frozenset({"Indoor", "Outdoor"}),
	"chart_name": frozenset(
		{
			"Camera Archive - Camera Status",
			"Camera Archive - Daily Movements",
			"Camera Archive - Movement Direction",
			"Camera Archive - Vehicles by Type",
			"Camera Archive - Cameras by Area",
		}
	),
	"camera_type": CAMERA_TYPES,
	"vehicle_type": VEHICLE_TYPES,
}


def display_value(field: str, value):
	if not isinstance(value, str) or value not in VALUES.get(field, ()):
		return value
	from frappe import _

	return _(value)


def reference_type(doctype: str, value):
	field = {"Camera Type": "camera_type", "Vehicle Type": "vehicle_type"}.get(doctype, "")
	return display_value(field, value)


def reference_name(doctype: str, value):
	"""Resolve an exact translated seeded name to its canonical identifier, not arbitrary names."""
	field = {"Camera Type": "camera_type", "Vehicle Type": "vehicle_type"}.get(doctype)
	if not field or not isinstance(value, str):
		return value
	if value in VALUES[field]:
		return value
	folded = value.casefold()
	return next(
		(name for name in sorted(VALUES[field]) if reference_type(doctype, name).casefold() == folded), value
	)


def provenance(value):
	return display_value("lookup_source", value)


def group_value(field: str, value):
	return display_value(field, value)
