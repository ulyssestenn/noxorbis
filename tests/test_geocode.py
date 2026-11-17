"""Tests for place lookup.  The network is replaced with canned answers."""

import pytest
import requests

from noxorbis import geocode

PORTLANDS = {
    "results": [
        {"name": "Portland", "admin1": "Oregon", "country": "United States",
         "country_code": "US", "latitude": 45.52, "longitude": -122.68,
         "timezone": "America/Los_Angeles"},
        {"name": "Portland", "admin1": "Maine", "country": "United States",
         "country_code": "US", "latitude": 43.66, "longitude": -70.26,
         "timezone": "America/New_York"},
        {"name": "Portland", "admin1": "Victoria", "country": "Australia",
         "country_code": "AU", "latitude": -38.34, "longitude": 141.6,
         "timezone": "Australia/Melbourne"},
    ]
}


@pytest.fixture
def api(monkeypatch):
    """Make geocode._get_json return a canned answer and record the request."""
    calls = []

    def install(answer):
        def fake_get_json(url, params):
            calls.append((url, params))
            return answer

        monkeypatch.setattr(geocode, "_get_json", fake_get_json)
        return calls

    return install


@pytest.mark.parametrize(
    "text, expected",
    [
        ("42.36, -71.06", (42.36, -71.06)),
        ("42.36 -71.06", (42.36, -71.06)),
        ("  -33.87,151.21 ", (-33.87, 151.21)),
        ("+10,20", (10.0, 20.0)),
        ("Boston", None),
        ("Boston, MA", None),
        ("95, 10", None),     # latitude out of range
        ("10, 200", None),    # longitude out of range
        ("42.36", None),
    ],
)
def test_parse_coordinates(text, expected):
    assert geocode.parse_coordinates(text) == expected


def test_search_returns_places_best_first(api):
    api(PORTLANDS)
    places = geocode.search("Portland")
    assert [p.name for p in places] == [
        "Portland, Oregon, United States",
        "Portland, Maine, United States",
        "Portland, Victoria, Australia",
    ]
    assert places[0].latitude == 45.52
    assert places[0].timezone == "America/Los_Angeles"


def test_search_narrows_by_state_or_country(api):
    calls = api(PORTLANDS)
    assert geocode.search("Portland, Maine")[0].timezone == "America/New_York"
    assert geocode.search("Portland, ME")[0].timezone == "America/New_York"
    assert geocode.search("Portland, AU")[0].timezone == "Australia/Melbourne"
    assert geocode.search("Portland, Australia")[0].timezone == "Australia/Melbourne"
    # Only the part before the comma is sent to the API.
    assert all(params["name"] == "Portland" for _, params in calls)


def test_search_ignores_a_qualifier_that_matches_nothing(api):
    api(PORTLANDS)
    assert len(geocode.search("Portland, Narnia")) == 3


def test_search_with_no_matches(api):
    api({})
    assert geocode.search("Xyzzyville") == []
    assert geocode.search("   ") == []


def test_network_failure_becomes_geocoding_error(monkeypatch):
    def broken_get(*args, **kwargs):
        raise requests.ConnectionError("no network")

    monkeypatch.setattr(requests, "get", broken_get)
    with pytest.raises(geocode.GeocodingError):
        geocode.search("Boston")
    assert geocode.timezone_at(42.36, -71.06) is None
