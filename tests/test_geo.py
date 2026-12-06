"""Tests for Haversine distance calculation and formatting."""

import pytest

from app.utils.geo import format_distance, haversine_distance_meters


def test_haversine_same_point_is_zero() -> None:
    assert haversine_distance_meters(25.033964, 121.564468, 25.033964, 121.564468) == 0.0


def test_haversine_taipei_101_to_main_station() -> None:
    # Taipei 101 (25.033964, 121.564468) to Taipei Main Station (25.047760, 121.517056)
    # Known great-circle distance is ~5.02 km
    dist = haversine_distance_meters(25.033964, 121.564468, 25.047760, 121.517056)
    assert dist == pytest.approx(5020, rel=0.02)


def test_format_distance_meters_and_kilometers() -> None:
    assert format_distance(0) == "0 m"
    assert format_distance(349.6) == "350 m"
    assert format_distance(999.4) == "999 m"
    assert format_distance(1000) == "1.0 km"
    assert format_distance(1560) == "1.6 km"
