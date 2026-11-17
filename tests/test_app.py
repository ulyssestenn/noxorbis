"""Tests of the web pages, with place lookup stubbed out."""

import pytest

from app import app
from noxorbis import geocode

BOSTON = geocode.Place("Boston, Massachusetts, United States", 42.3601, -71.0589, "America/New_York")
BOSTON_UK = geocode.Place("Boston, England, United Kingdom", 52.9769, -0.0266, "Europe/London")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(geocode, "search", lambda query: [BOSTON, BOSTON_UK])
    monkeypatch.setattr(geocode, "timezone_at", lambda latitude, longitude: "America/New_York")
    return app.test_client()


def test_home_page_has_the_search_form(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b'name="location"' in response.data
    assert b'name="date"' in response.data


def test_search_by_place_name(client):
    response = client.get("/sky?location=Boston&date=2026-01-15")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Boston, Massachusetts, United States" in page
    assert "Thursday, January 15, 2026" in page
    assert "Jupiter" in page
    assert "Great Orion Nebula" in page
    assert "4:37 PM" in page  # sunset
    # The other Boston is offered as an alternative.
    assert "Boston, England, United Kingdom" in page


def test_search_by_coordinates_looks_up_the_timezone(client):
    response = client.get("/sky?location=42.36,-71.06&date=2026-01-15")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "42.360° N" in page and "71.060° W" in page
    assert "America/New York" in page


def test_unknown_timezone_falls_back_to_utc(client, monkeypatch):
    monkeypatch.setattr(geocode, "timezone_at", lambda latitude, longitude: None)
    page = client.get("/sky?location=42.36,-71.06&date=2026-01-15").get_data(as_text=True)
    assert "times are shown in UTC" in page


def test_links_carry_the_place_to_other_nights(client):
    response = client.get(
        "/sky?lat=-33.87&lon=151.21&tz=Australia/Sydney&name=Sydney&date=2026-05-15"
    )
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Omega Centauri" in page
    assert "date=2026-05-14" in page and "date=2026-05-16" in page


def test_missing_location_is_an_error(client):
    response = client.get("/sky?date=2026-01-15")
    assert response.status_code == 400
    assert b"Enter a place name" in response.data


def test_bad_date_is_an_error(client):
    assert client.get("/sky?location=Boston&date=tomorrow").status_code == 400
    assert client.get("/sky?location=Boston&date=1492-10-12").status_code == 400


def test_bad_coordinates_in_link_are_an_error(client):
    assert client.get("/sky?lat=abc&lon=10&date=2026-01-15").status_code == 400
    assert client.get("/sky?lat=95&lon=10&tz=UTC&date=2026-01-15").status_code == 400


def test_unknown_place(client, monkeypatch):
    monkeypatch.setattr(geocode, "search", lambda query: [])
    response = client.get("/sky?location=Xyzzyville&date=2026-01-15")
    assert response.status_code == 404
    assert "Xyzzyville" in response.get_data(as_text=True)


def test_lookup_service_down(client, monkeypatch):
    def broken(query):
        raise geocode.GeocodingError("down")

    monkeypatch.setattr(geocode, "search", broken)
    response = client.get("/sky?location=Boston&date=2026-01-15")
    assert response.status_code == 502
    assert b"enter coordinates directly" in response.data


def test_place_names_are_escaped(client):
    response = client.get(
        "/sky?lat=0&lon=0&tz=UTC&name=<script>alert(1)</script>&date=2026-01-15"
    )
    assert b"<script>alert(1)</script>" not in response.data
