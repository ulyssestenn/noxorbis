"""Tests of the web pages, with every outside service stubbed out."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import re

import pytest

import app as app_module
from app import app
from noxorbis import darksites, geocode, lightpollution, ranking, weather

BOSTON = geocode.Place("Boston, Massachusetts, United States", 42.3601, -71.0589, "America/New_York")
BOSTON_UK = geocode.Place("Boston, England, United Kingdom", 52.9769, -0.0266, "Europe/London")


class FixedDateTime(datetime):
    """A datetime whose "now" is noon UTC on 10 January 2026."""

    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 10, 12, tzinfo=timezone.utc).astimezone(tz)


def clear_forecast(latitude, longitude, start, end):
    hours = [start + timedelta(hours=h) for h in range(25)]
    return weather.Forecast(times=hours, cloud_cover=[20.0] * 25)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(geocode, "search", lambda query: [BOSTON, BOSTON_UK])
    monkeypatch.setattr(geocode, "timezone_at", lambda latitude, longitude: "America/New_York")
    monkeypatch.setattr(
        lightpollution, "lookup",
        lambda latitude, longitude: lightpollution.SkyBrightness(ratio=9.0, source="Light Pollution Atlas 2025"),
    )
    monkeypatch.setattr(weather, "forecast", clear_forecast)
    monkeypatch.setattr(app_module, "datetime", FixedDateTime)
    return app.test_client()


def page(client, url):
    response = client.get(url)
    return response.status_code, response.get_data(as_text=True)


def test_home_page_has_the_search_form(client):
    status, html = page(client, "/")
    assert status == 200
    for field in ('name="location"', 'name="date"', 'name="equipment"', 'name="sky"', 'name="travel"'):
        assert field in html
    for option in ("Naked eye", "Binoculars", "Telescope", "Automatic—from location", "City centre"):
        assert option in html


def test_search_by_place_name(client):
    status, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert status == 200
    assert "Boston, Massachusetts, United States" in html
    assert "Thursday, January 15, 2026" in html
    assert "Jupiter" in html
    assert "4:37 PM" in html  # sunset
    # The other Boston is offered as an alternative.
    assert "Boston, England, United Kingdom" in html


def test_each_object_links_to_a_description_and_a_sky_chart(client):
    _, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert 'href="https://en.wikipedia.org/wiki/Jupiter"' in html
    assert 'href="https://en.wikipedia.org/wiki/Messier_45"' in html
    # The chart is for Boston, at Jupiter's best time that night.
    assert (
        'href="https://stellarium-web.org/skysource/Jupiter?fov=60&amp;date=2026-01-16T04%3A25%3A00Z'
        "&amp;lat=42.3601&amp;lng=-71.0589"
    ) in html


@pytest.mark.parametrize("day", ["2026-01-03", "2026-01-10", "2026-01-18", "2026-01-26"])
def test_the_nightly_moon_picture_has_an_accessible_phase_and_explains_moonlight(client, day):
    from xml.etree import ElementTree as ET
    from noxorbis import sky

    status, html = page(client, f"/sky?location=Boston&date={day}")
    assert status == 200
    night = sky.observe_night(BOSTON.latitude, BOSTON.longitude, datetime.fromisoformat(day).date(), BOSTON.timezone)
    svg = ET.fromstring(re.search(r'<svg class="moon-phase-picture".*?</svg>', html, re.S).group())
    assert svg.attrib["role"] == "img"
    assert svg.find("title").text == f"{night.moon_phase}, {round(night.moon_illumination * 100)}% illuminated"
    assert svg.find("desc").text.startswith("Phase illustration for this night at local midnight")
    assert len(svg.findall(".//clipPath/path")) == 1
    assert "A fuller Moon brightens the sky" in html
    assert "while it is above the horizon" in html
    assert "Moonlight is included in your visibility estimates" in html


def test_object_without_a_wikipedia_page_still_gets_a_sky_chart(client):
    # NGC 2343 is an open cluster in Monoceros with no article of its own.
    _, html = page(client, "/sky?location=Boston&date=2026-01-15&equipment=telescope&sky=dark")
    assert "/skysource/NGC%202343?" in html
    assert "wikipedia.org/wiki/NGC_2343" not in html


def test_darker_site_charts_are_drawn_for_that_site(client, monkeypatch):
    monkeypatch.setattr(darksites, "find", lambda *args: dark_site())
    _, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=100")
    home, there = html.split("With a darker sky")
    assert "lat=42.3601&amp;lng=-71.0589" in home
    assert "lat=42.7700&amp;lng=-72.7600" in there
    assert "lat=42.3601" not in there.split("How the ranking works")[0]


def test_sky_brightness_comes_from_the_atlas(client):
    _, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert "19.5" in html                       # 22 - 2.5 log10(1 + 9)
    assert "Light Pollution Atlas 2025" in html
    assert "Bortle" not in html                 # the atlas is not the Bortle scale


def test_sky_can_be_chosen_by_hand(client, monkeypatch):
    def must_not_be_called(latitude, longitude):
        raise AssertionError("the atlas should not be consulted")

    monkeypatch.setattr(lightpollution, "lookup", must_not_be_called)
    _, html = page(client, "/sky?location=Boston&date=2026-01-15&sky=dark")
    assert "21.8" in html
    assert "Remote dark site (your choice)" in html
    assert 'value="dark" selected' in html


def test_atlas_failure_falls_back_to_an_assumed_sky(client, monkeypatch):
    def broken(latitude, longitude):
        raise lightpollution.LightPollutionError("down")

    monkeypatch.setattr(lightpollution, "lookup", broken)
    status, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert status == 200
    assert "atlas couldn&#39;t be reached" in html
    assert "Suburb (assumed)" in html


def test_place_outside_the_atlas(client, monkeypatch):
    monkeypatch.setattr(lightpollution, "lookup", lambda latitude, longitude: None)
    _, html = page(client, "/sky?location=78.2,15.6&date=2026-01-15")
    assert "doesn&#39;t cover this latitude" in html


def test_equipment_changes_what_is_listed(client):
    def listed(equipment):
        _, html = page(client, f"/sky?location=Boston&date=2026-01-15&equipment={equipment}")
        return html

    eye, telescope = listed("eye"), listed("telescope")
    assert "Neptune" not in eye and "Neptune" in telescope
    assert "Ring Nebula" not in eye and "Ring Nebula" in telescope
    assert "dark-adapted eyes" in eye
    assert "150 mm" in telescope
    assert 'value="telescope" selected' in telescope


def test_unknown_menu_values_fall_back_to_defaults(client):
    status, html = page(client, "/sky?location=Boston&date=2026-01-15&equipment=radio&sky=purple")
    assert status == 200
    assert 'value="eye" selected' in html
    assert 'value="auto" selected' in html


def test_forecast_is_used_for_nights_in_the_coming_week(client):
    _, html = page(client, "/sky?location=Boston&date=2026-01-15")     # 5 days ahead
    assert "Mostly clear" in html
    assert "20% cover on average" in html
    assert "cloud-timeline" in html
    assert "Cloud cover by hour" in html


def test_no_forecast_for_nights_further_away(client, monkeypatch):
    def must_not_be_called(*args):
        raise AssertionError("no forecast should be requested")

    monkeypatch.setattr(weather, "forecast", must_not_be_called)
    for night_date in ("2026-01-09", "2026-01-18", "2026-07-04"):    # yesterday, +8 days, summer
        status, html = page(client, f"/sky?location=Boston&date={night_date}")
        assert status == 200
        assert "No forecast" in html
        assert "cloud-timeline" not in html
        assert "Cloud cover by hour" not in html


def test_forecast_failure_is_reported_but_not_fatal(client, monkeypatch):
    def broken(*args):
        raise weather.WeatherError("down")

    monkeypatch.setattr(weather, "forecast", broken)
    status, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert status == 200
    assert "forecast couldn&#39;t be loaded" in html
    assert "Jupiter" in html


def test_overcast_forecast_zeroes_the_scores(client, monkeypatch):
    def overcast(latitude, longitude, start, end):
        hours = [start + timedelta(hours=h) for h in range(25)]
        return weather.Forecast(times=hours, cloud_cover=[100.0] * 25)

    monkeypatch.setattr(weather, "forecast", overcast)
    _, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert "Overcast" in html
    assert '<td data-label="Score" class="number">0</td>' in html
    assert '<td data-label="Score" class="number">100</td>' not in html


def test_search_by_coordinates_looks_up_the_timezone(client):
    status, html = page(client, "/sky?location=42.36,-71.06&date=2026-01-15")
    assert status == 200
    assert "42.360° N" in html and "71.060° W" in html
    assert "America/New York" in html


def test_unknown_timezone_falls_back_to_utc(client, monkeypatch):
    monkeypatch.setattr(geocode, "timezone_at", lambda latitude, longitude: None)
    _, html = page(client, "/sky?location=42.36,-71.06&date=2026-01-15")
    assert "times are shown in UTC" in html


def test_links_carry_the_settings_to_other_nights(client):
    status, html = page(
        client,
        "/sky?lat=-33.87&lon=151.21&tz=Australia/Sydney&name=Sydney&date=2026-05-15"
        "&equipment=binoculars&sky=rural",
    )
    assert status == 200
    assert "Omega Centauri" in html
    for night_date in ("2026-05-14", "2026-05-16"):
        assert f"date={night_date}&amp;equipment=binoculars&amp;sky=rural&amp;travel=0" in html


# --- Darker skies nearby ---------------------------------------------------------


def dark_site(latitude=42.77, longitude=-72.76, ratio=0.45):
    return darksites.DarkSite(
        latitude=latitude,
        longitude=longitude,
        brightness=lightpollution.SkyBrightness(ratio=ratio, source="Light Pollution Atlas 2025"),
        distance_km=146.0,
        direction="WNW",
    )


def test_staying_put_does_not_search_for_darker_skies(client, monkeypatch):
    def must_not_be_called(*args):
        raise AssertionError("no search should be made")

    monkeypatch.setattr(darksites, "find", must_not_be_called)
    _, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert 'id="list-dark"' in html
    assert "find a darker sky within 50 miles" in html
    assert 'data-map-site="dark"' not in html
    assert 'id="map-google-link"' not in html
    assert 'class="darker-badge"' not in html


def test_darker_site_lists_what_it_would_add(client, monkeypatch):
    searches = []

    def find(latitude, longitude, radius_km, home_ratio):
        searches.append((radius_km, home_ratio))
        return dark_site()

    monkeypatch.setattr(darksites, "find", find)
    status, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=100")
    assert status == 200
    assert searches == [(pytest.approx(160.9, abs=0.1), 9.0)]

    home, there = html.split("With a darker sky")
    assert "91 miles WNW" in there
    assert "21.6 mag/arcsec²" in there
    assert 'href="https://www.google.com/maps/search/?api=1&amp;query=42.7700%2C-72.7600"' in there
    assert "Explore in Google Maps" in there
    assert "Get directions" not in there and "openstreetmap.org" not in there
    assert "in a straight line" in there
    # The Orion Nebula is beyond the naked eye from the suburbs, but not from there.
    assert "Great Orion Nebula" not in home
    assert "Great Orion Nebula" in there
    # Nothing is listed twice.
    assert "Jupiter" in home and "Jupiter" not in there.split("How the ranking works")[0]
    assert 'value="100" selected' in html


def test_no_darker_site_in_range(client, monkeypatch):
    monkeypatch.setattr(darksites, "find", lambda *args: None)
    _, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=25")
    assert "no meaningfully darker sky on land within 25 miles" in html
    assert 'id="map-google-link"' not in html
    assert 'class="darker-badge"' not in html


@pytest.mark.parametrize("home_rating, dark_rating, improves", [
    ("Challenging", "Challenging", False),
    ("Challenging", "Visible", True),
    ("Challenging", "Easy", True),
    ("Visible", "Challenging", False),
    ("Visible", "Visible", False),
    ("Visible", "Easy", True),
    ("Easy", "Challenging", False),
    ("Easy", "Visible", False),
    ("Easy", "Easy", False),
])
def test_darker_site_badge_identifies_rating_improvements_only(client, monkeypatch, home_rating, dark_rating, improves):
    monkeypatch.setattr(darksites, "find", lambda *args: dark_site())
    original_rank = ranking.rank

    def controlled_ratings(night, equipment, sky_ratio, cloud_cover=None):
        result = original_rank(night, equipment, sky_ratio, cloud_cover)
        jupiter = next(s for s in result.sightings if s.id == "Jupiter")
        home = night.longitude == BOSTON.longitude
        sightings = [replace(jupiter, rating=home_rating if home else dark_rating, score=20 if home else 95)]
        if not home:
            sightings.append(next(s for s in result.sightings if s.id == "M42"))
        return ranking.Ranking(sightings, result.too_faint)

    monkeypatch.setattr(ranking, "rank", controlled_ratings)
    status, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=100")
    assert status == 200
    home = html.split('id="list-home">')[1].split('</section>')[0]
    there = html.split('id="list-dark"')[1].split('</section>')[0]
    transitions = re.findall(r'<span class="rating-change">([^<]+)</span>', home)
    assert transitions == ([f"{home_rating} → {dark_rating}"] if improves else [])
    assert home.count('class="darker-badge"') == int(improves)
    assert ("Easier at darker site:" in home) == improves
    assert ("1 from your list would be easier" in there) == improves
    assert '<span class="object-id">M42</span>' in there
    assert '<span class="object-id">Jupiter</span>' not in there
    assert 'class="darker-badge"' not in there


def test_darker_list_stays_empty_if_no_new_targets_are_visible(client, monkeypatch):
    monkeypatch.setattr(darksites, "find", lambda *args: dark_site(BOSTON.latitude, BOSTON.longitude, 9))
    status, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=25")
    assert status == 200
    darker_panel = html.split('id="list-dark"')[1].split('</section>')[0]
    assert "Nothing new comes within reach" in darker_panel
    assert '<table' not in darker_panel
    assert "Explore in Google Maps" in darker_panel


def test_darker_site_search_failure_is_not_fatal(client, monkeypatch):
    def broken(*args):
        raise darksites.DarkSiteError("down")

    monkeypatch.setattr(darksites, "find", broken)
    status, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=50")
    assert status == 200
    assert "darker skies nearby couldn&#39;t be completed" in html
    assert "Jupiter" in html
    assert 'class="darker-badge"' not in html


def test_made_up_travel_distance_is_ignored(client, monkeypatch):
    monkeypatch.setattr(darksites, "find", lambda *args: dark_site())
    _, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=99999")
    assert 'value="0" selected' in html
    assert "to compare the observing lists" in html
    assert 'data-map-site="dark"' not in html


def test_use_my_location_link_works(client):
    # What static/app.js navigates to after the browser reports a position.
    status, html = page(
        client,
        "/sky?date=2026-01-15&equipment=binoculars&sky=auto&travel=0"
        "&lat=42.3601&lon=-71.0589&name=My+location&tz=America/New_York",
    )
    assert status == 200
    assert "<h1>My location</h1>" in html
    assert "America/New York" in html
    assert 'id="locate"' in html


def test_missing_location_is_an_error(client):
    status, html = page(client, "/sky?date=2026-01-15&equipment=telescope")
    assert status == 400
    assert "Enter a place name" in html
    assert 'value="telescope" selected' in html     # the form keeps its settings


def test_bad_date_is_an_error(client):
    assert client.get("/sky?location=Boston&date=tomorrow").status_code == 400
    assert client.get("/sky?location=Boston&date=1492-10-12").status_code == 400


def test_bad_coordinates_in_link_are_an_error(client):
    assert client.get("/sky?lat=abc&lon=10&date=2026-01-15").status_code == 400
    assert client.get("/sky?lat=95&lon=10&tz=UTC&date=2026-01-15").status_code == 400


def test_unknown_place(client, monkeypatch):
    monkeypatch.setattr(geocode, "search", lambda query: [])
    status, html = page(client, "/sky?location=Xyzzyville&date=2026-01-15")
    assert status == 404
    assert "Xyzzyville" in html


def test_lookup_service_down(client, monkeypatch):
    def broken(query):
        raise geocode.GeocodingError("down")

    monkeypatch.setattr(geocode, "search", broken)
    status, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert status == 502
    assert "enter coordinates directly" in html


def test_night_with_no_darkness(client):
    status, html = page(client, "/sky?lat=69.65&lon=18.96&tz=Europe/Oslo&name=Tromso&date=2026-06-21")
    assert status == 200
    assert "There is no night here" in html
    assert "Sun stays up" in html
    assert "Nothing is within reach" in html


def test_place_names_are_escaped(client):
    response = client.get(
        "/sky?lat=0&lon=0&tz=UTC&name=<script>alert(1)</script>&date=2026-01-15"
    )
    assert b"<script>alert(1)</script>" not in response.data


def map_data(html):
    return json.loads(re.search(r'<script id="sky-map-data" type="application/json">(.*?)</script>', html, re.S)[1])


def test_map_shares_explicit_instants_and_has_a_clear_no_forecast_state(client):
    _, html = page(client, "/sky?location=Boston&date=2026-01-18")
    data = map_data(html)
    assert data["sites"]["home"]["clouds"] is None
    assert data["sites"]["home"]["timezone"] == "America/New_York"
    assert datetime.fromisoformat(data["times"][data["initial_index"]]).hour == 20
    assert 'id="map-time"' in html
    assert 'data-frame-url="/api/sky-map"' in html
    assert 'Show on map' in html


def test_darker_map_gets_its_own_weather_at_the_same_instant(client, monkeypatch):
    monkeypatch.setattr(darksites, "find", lambda *args: dark_site())
    def different_weather(latitude, longitude, start, end):
        forecast = clear_forecast(latitude, longitude, start, end)
        forecast.cloud_cover = [100 if longitude > -72 else 0] * len(forecast.times)
        return forecast
    monkeypatch.setattr(weather, "forecast", different_weather)
    _, html = page(client, "/sky?location=Boston&date=2026-01-15&travel=100")
    data = map_data(html)
    assert set(data["sites"]) == {"home", "dark"}
    assert set(data["sites"]["home"]["clouds"]) == {1}
    assert set(data["sites"]["dark"]["clouds"]) == {0}
    at = data["times"][data["initial_index"]]
    for key, cloudy in (("home", True), ("dark", False)):
        site = data["sites"][key]
        response = client.get("/api/sky-map", query_string={
            "lat": site["latitude"], "lon": site["longitude"], "sky_ratio": site["sky_ratio"],
            "at": at, "cloud": 1 if cloudy else 0,
        })
        assert response.json["overcast"] is cloudy
        assert bool(response.json["stars"]) is not cloudy


def test_map_json_cannot_inject_a_script(client):
    _, html = page(client, '/sky?lat=0&lon=0&tz=UTC&name=</script><script>alert(1)</script>&date=2026-01-15')
    assert "</script><script>alert(1)</script>" not in html
    assert map_data(html)["sites"]["home"]["label"] == "</script><script>alert(1)</script>"


def test_observing_window_and_equipment_expectations_are_available_without_javascript(client):
    _, html = page(client, "/sky?location=Boston&date=2026-01-15&equipment=binoculars")
    data = map_data(html)
    assert "Best observing window" in html and "What to expect" in html
    assert "do not resolve the rings" in html
    assert data["sites"]["home"]["window"]["available"]
    assert data["sites"]["home"]["window"]["has_forecast"]
    assert "110 Messier entries" in html


def test_missing_catalog_magnitudes_have_honest_estimate_labels_and_sources(client, monkeypatch):
    monkeypatch.setattr(geocode, "timezone_at", lambda *args: "Australia/Sydney")
    status, html = page(client, "/sky?lat=-33.87&lon=151.21&date=2026-05-15&sky=dark")
    assert status == 200
    assert "Jewel Box Cluster" in html and "Southern Pleiades" in html
    assert "≈4.2</abbr>" in html and "≈1.9</abbr>" in html
    assert "The OpenNGC magnitude is unavailable." in html
    assert 'href="https://science.nasa.gov/mission/hubble/science/explore-the-night-sky/hubble-caldwell-catalog/caldwell-94/"' in html
    assert "missing measurements are not filled in as facts" in html


def test_overcast_page_does_not_recommend_an_observing_window(client, monkeypatch):
    def overcast(lat, lon, start, end):
        f = clear_forecast(lat, lon, start, end)
        f.cloud_cover = [100] * len(f.times)
        return f
    monkeypatch.setattr(weather, "forecast", overcast)
    _, html = page(client, "/sky?location=Boston&date=2026-01-15")
    assert not map_data(html)["sites"]["home"]["window"]["available"]
    assert "No observing window expected" in html
