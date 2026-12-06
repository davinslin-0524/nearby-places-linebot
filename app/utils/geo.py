"""Geospatial utilities including Haversine distance calculation."""

import math

EARTH_RADIUS_METERS = 6_371_000.0


def haversine_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calculate the great-circle distance in meters between two WGS84 coordinates.

    Uses the Haversine formula with mean Earth radius 6,371,000 meters.
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_METERS * c


def format_distance(meters: float) -> str:
    """Format distance in meters into a concise human-readable string."""
    if meters < 0:
        meters = 0.0
    if meters < 1000:
        return f"{round(meters)} m"
    return f"{meters / 1000:.1f} km"
