"""Tests for the search for darker skies, on a made-up landscape."""

import numpy as np
import pytest

from noxorbis import darksites, lightpollution

HOME = (42.5, -72.5)          # the middle of atlas tile (22, 22)
HOME_RATIO = 30.0             # a bright town


@pytest.fixture
def landscape(monkeypatch):
    """A bright region with dark patches that tests can place.

    Returns a function: dark(latitude, longitude, ratio) plants a dark patch
    about 5 km across.  All elevation probes report hills unless a test
    marks a spot as water with water(latitude, longitude).
    """
    tile = np.full((600, 600), HOME_RATIO)
    wet = []

    def index(latitude, longitude):
        _, _, column, row = lightpollution._grid_position(latitude, longitude)
        return row, column

    def dark(latitude, longitude, ratio):
        row, column = index(latitude, longitude)
        tile[row - 3 : row + 4, column - 3 : column + 4] = ratio

    def water(latitude, longitude):
        wet.append((latitude, longitude))

    def fake_elevations(latitudes, longitudes):
        heights = []
        for i, (latitude, longitude) in enumerate(zip(latitudes, longitudes)):
            near_water = any(abs(latitude - a) < 0.1 and abs(longitude - b) < 0.1 for a, b in wet)
            heights.append(0.0 if near_water else 100.0 + i)   # hills: no two the same
        return heights

    monkeypatch.setattr(lightpollution, "_load_tile", lambda x, y: tile)
    monkeypatch.setattr(darksites, "elevations", fake_elevations)
    dark.water = water
    return dark


def find(radius_km=100):
    return darksites.find(HOME[0], HOME[1], radius_km, HOME_RATIO)


def test_distance_and_bearing():
    # One degree of latitude is about 111 km, due north.
    distance, bearing = darksites.distance_and_bearing(42.0, -72.0, 43.0, -72.0)
    assert distance == pytest.approx(111.2, abs=0.2)
    assert bearing == pytest.approx(0.0, abs=0.01)
    # Due east along the equator.
    distance, bearing = darksites.distance_and_bearing(0.0, 0.0, 0.0, 1.0)
    assert distance == pytest.approx(111.2, abs=0.2)
    assert bearing == pytest.approx(90.0)
    # Boston to New York: about 306 km, a little south of west.
    distance, bearing = darksites.distance_and_bearing(42.36, -71.06, 40.71, -74.01)
    assert distance == pytest.approx(306, abs=3)
    assert 230 < bearing < 240
    # It works on arrays too.
    distances, _ = darksites.distance_and_bearing(0.0, 0.0, np.array([0.0, 0.0]), np.array([1.0, 2.0]))
    assert distances[1] == pytest.approx(2 * distances[0])


def test_finds_the_dark_patch(landscape):
    landscape(42.5, -73.3, 0.2)                 # about 66 km due west
    site = find()
    assert site.latitude == pytest.approx(42.5, abs=0.05)
    assert site.longitude == pytest.approx(-73.3, abs=0.05)
    assert site.distance_km == pytest.approx(66, abs=4)
    assert site.direction == "W"
    assert site.brightness.ratio == pytest.approx(0.2)
    assert site.distance_miles == pytest.approx(site.distance_km / 1.609344)


def test_nothing_darker_nearby(landscape):
    assert find() is None


def test_patch_beyond_the_radius_is_ignored(landscape):
    landscape(42.5, -73.3, 0.2)                 # 66 km away
    assert find(radius_km=40) is None
    assert find(radius_km=80) is not None


def test_small_improvements_are_not_worth_the_trip(landscape):
    # 30 -> 25 is only 0.2 mag/arcsec^2 darker.
    landscape(42.5, -73.0, 25.0)
    assert find() is None


def test_prefers_the_darkest_site(landscape):
    landscape(42.7, -72.5, 3.0)                 # close, somewhat darker
    landscape(42.5, -73.3, 0.2)                 # further, much darker
    assert find().brightness.ratio == pytest.approx(0.2)


def test_prefers_the_nearer_of_two_equally_dark_sites(landscape):
    landscape(42.5, -73.4, 0.20)                # 74 km west
    landscape(42.8, -72.5, 0.25)                # 33 km north, a whisker brighter
    site = find()
    assert site.direction == "N"
    assert site.distance_km == pytest.approx(33, abs=4)


def test_dark_water_is_skipped(landscape):
    landscape(42.5, -71.8, 0.05)                # darkest of all, but a lake
    landscape.water(42.5, -71.8)
    landscape(42.5, -73.3, 0.4)                 # darker than home, on land
    site = find()
    assert site.direction == "W"
    assert site.brightness.ratio == pytest.approx(0.4)


def test_only_water_is_darker(landscape):
    landscape(42.5, -71.8, 0.05)
    landscape.water(42.5, -71.8)
    assert find() is None


def test_atlas_failure_becomes_a_dark_site_error(monkeypatch):
    def broken(x, y):
        raise lightpollution.LightPollutionError("down")

    monkeypatch.setattr(lightpollution, "_load_tile", broken)
    with pytest.raises(darksites.DarkSiteError):
        find()


def test_elevation_request_and_errors(monkeypatch):
    import requests

    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"elevation": [12.0, 0.0]}

    def fake_get(url, params=None, **kwargs):
        calls.append(params)
        return Response()

    monkeypatch.setattr(requests, "get", fake_get)
    assert darksites.elevations([42.5, 42.6], [-72.5, -72.6]) == [12.0, 0.0]
    assert calls[0] == {"latitude": "42.5000,42.6000", "longitude": "-72.5000,-72.6000"}
    # The wrong number of answers can't be matched up with the questions.
    with pytest.raises(darksites.DarkSiteError):
        darksites.elevations([42.5], [-72.5])


def test_grid_around_crops_to_the_neighbourhood(monkeypatch):
    requested = []

    def fake_tile(x, y):
        requested.append((x, y))
        return np.zeros((600, 600))

    monkeypatch.setattr(lightpollution, "_load_tile", fake_tile)
    # Mid-tile with a small radius: one tile, cropped to about +-0.45 degrees of latitude.
    pieces = list(lightpollution.grid_around(42.5, -72.5, 50))
    assert requested == [(22, 22)]
    latitudes, longitudes, ratios = pieces[0]
    assert ratios.shape == (len(latitudes), len(longitudes))
    assert latitudes.min() == pytest.approx(42.05, abs=0.01)
    assert latitudes.max() == pytest.approx(42.95, abs=0.01)
    assert longitudes.min() < -72.5 < longitudes.max()

    # Near a corner the neighbourhood spills into the three adjoining tiles.
    requested.clear()
    list(lightpollution.grid_around(44.9, -70.1, 50))
    assert sorted(requested) == [(22, 22), (22, 23), (23, 22), (23, 23)]

    # Across the date line the tiles wrap round.
    requested.clear()
    list(lightpollution.grid_around(0.5, 179.9, 50))
    assert sorted(requested) == [(1, 14), (72, 14)]
