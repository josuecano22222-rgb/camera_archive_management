"""Which camera could have seen a moving person or vehicle next. Plain Python, without Frappe.

The answer is a list of suggestions with their reasons. It is no proof, and nothing is saved from it.
"""

from __future__ import annotations

from camera_archive_management.geo.fov import angle_between, distance_and_bearing

# Slowest and fastest plausible average speed in m/s, over streets.
SPEEDS = {"vehicle": (2.0, 28.0), "person": (0.5, 3.0)}
# Roads are longer than the straight line between two cameras.
DETOUR = 1.3
# Two cameras whose views touch can record the same moment.
CLOSE_M = 60.0


def heading(points: list[tuple[float, float]]) -> float | None:
	"""Direction of travel from the last two different places, or None."""
	for (lat1, lon1), (lat2, lon2) in zip(points[-2::-1], points[:0:-1], strict=False):
		distance, bearing = distance_and_bearing(lat1, lon1, lat2, lon2)
		if distance > 5:
			return bearing
	return None


def travel_window(distance: float, kind: str) -> tuple[float, float]:
	"""Earliest and latest seconds in which something can cover the distance without a stop."""
	slow, fast = SPEEDS[kind]
	return (0.0 if distance <= CLOSE_M else distance / fast, distance * DETOUR / slow + 60)


def score_candidate(
	origin: tuple[float, float],
	camera: dict,
	*,
	kind: str,
	radius: float,
	direction: float | None = None,
	gap_seconds: float | None = None,
) -> dict | None:
	"""Score one camera from 0 to 100, or return None when it lies outside the radius.

	``camera`` needs ``lat`` and ``lon``, and can have ``shape``, ``bearing``, ``linked`` and
	``same_track``. ``gap_seconds`` is the time until a movement that this camera did record.
	"""
	distance, bearing = distance_and_bearing(*origin, camera["lat"], camera["lon"])
	if distance > radius:
		return None
	reasons = [
		{"factor": "distance", "points": round(35 * (1 - distance / radius), 1), "value": round(distance)}
	]
	if direction is not None and distance > 5:
		off = angle_between(bearing, direction)
		reasons.append(
			{"factor": "direction", "points": round(25 * (1 - off / 180) ** 2, 1), "value": round(off)}
		)
	if camera.get("shape") == "Wedge" and camera.get("bearing") is not None and distance > 5:
		# A camera that looks back along the route sees the front of what comes towards it.
		off = angle_between((bearing + 180) % 360, camera["bearing"])
		reasons.append({"factor": "facing", "points": round(15 * (1 - off / 180), 1), "value": round(off)})
	elif camera.get("shape"):
		reasons.append({"factor": "facing", "points": 10.0, "value": None})
	if camera.get("linked"):
		reasons.append({"factor": "linked", "points": 10.0, "value": None})
	earliest, latest = travel_window(distance, kind)
	if gap_seconds is not None:
		fits = earliest <= gap_seconds <= latest
		reasons.append({"factor": "time_gap", "points": 15.0 if fits else 0.0, "value": round(gap_seconds)})
	return {
		"distance_m": round(distance, 1),
		"bearing_deg": round(bearing, 1),
		"earliest_seconds": round(earliest),
		"latest_seconds": round(latest),
		"score": round(sum(reason["points"] for reason in reasons), 1),
		"reasons": reasons,
	}
