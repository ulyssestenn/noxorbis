"""Observable behavior of the chart, including its faint background stars."""

from dataclasses import replace
from datetime import date, datetime, timezone

import numpy as np
import pytest

from app import app
from noxorbis import ranking, sky, skymap

AT = datetime(2026, 1, 16, 1, tzinfo=timezone.utc)


def chart(ratio=0, equipment="eye", cloud=None, moment=AT, latitude=42.36, longitude=-71.06):
    return skymap.frame(latitude, longitude, moment, ranking.EQUIPMENT[equipment], ratio, cloud)


def ids(items):
    return {o["id"] for o in items}


def test_light_pollution_filters_background_stars_as_well_as_targets():
    dark, city = chart(), chart(ratio=100)
    assert len(dark["stars"]) > 1500
    assert 10 < len(city["stars"]) < 150
    assert ids(city["stars"]) < ids(dark["stars"])
    assert ids(city["targets"]) < ids(dark["targets"])
    assert all(s["altitude"] > 0 and s["margin"] >= 0 for s in dark["stars"])


def test_moonlight_filters_the_same_sky_at_the_same_instant(monkeypatch):
    moment = sky.observe_moment(42.36, -71.06, AT)
    for fraction, label in ((0.0, "new"), (1.0, "full")):
        moon = replace(moment, moon_illumination=fraction, moon_altitude=np.array([50.0]))
        monkeypatch.setattr(sky, "observe_moment", lambda *args, value=moon: value)
        if label == "new":
            new = chart()
        else:
            full = chart()
    assert ids(full["stars"]) < ids(new["stars"])


def test_constellation_guides_never_connect_to_hidden_stars():
    frame = chart(ratio=100)
    visible = ids(frame["stars"])
    assert frame["lines"]
    assert all(a in visible and b in visible for a, b, _ in frame["lines"])


def test_partial_cloud_means_gaps_and_overcast_suppresses_everything():
    clear, partial, overcast = chart(cloud=0), chart(cloud=0.6), chart(cloud=0.95)
    assert ids(clear["stars"]) == ids(partial["stars"])
    assert not partial["overcast"]
    assert partial["cloud"] == 0.6
    assert partial["targets"][0]["score"] < clear["targets"][0]["score"]
    assert overcast["overcast"]
    assert overcast["stars"] == overcast["targets"] == overcast["lines"] == []


def test_optics_add_targets_without_turning_the_whole_sky_into_a_telescope():
    eye, telescope = chart(ratio=9), chart(ratio=9, equipment="telescope")
    assert ids(eye["stars"]) == ids(telescope["stars"])
    assert ids(eye["targets"]) < ids(telescope["targets"])


def test_map_targets_use_the_existing_ranking_model_at_one_instant():
    frame = chart(ratio=9)
    night = sky.observe_moment(42.36, -71.06, AT)
    expected = ranking.rank(night, ranking.EQUIPMENT["eye"], 9).sightings
    assert ids(frame["targets"]) == {s.id for s in expected}
    jupiter = next(t for t in frame["targets"] if t["id"] == "Jupiter")
    expected_jupiter = next(s for s in expected if s.id == "Jupiter")
    assert jupiter["altitude"] == pytest.approx(expected_jupiter.best_altitude, abs=0.001)


def test_location_changes_the_actual_sky_and_hides_polaris_in_the_south():
    north = chart()
    polaris = next(s for s in north["stars"] if s["id"] == "HIP11767")
    assert polaris["altitude"] == pytest.approx(42.36, abs=1)
    south = chart(latitude=-33.87, longitude=151.21, moment=datetime(2026, 1, 16, 12, tzinfo=timezone.utc))
    assert south["stars"]
    assert "HIP11767" not in ids(south["stars"])


def test_unmeasured_southern_showpieces_reach_the_map_with_estimate_provenance():
    moment = datetime(2026, 5, 15, 10, tzinfo=timezone.utc)
    south = chart(latitude=-33.87, longitude=151.21, moment=moment)
    for identifier, estimate in (("NGC 4755", 4.2), ("IC 2602", 1.9)):
        target = next(t for t in south["targets"] if t["id"] == identifier)
        assert target["magnitude"] is None
        assert target["magnitude_estimate"] == estimate
        assert target["observing_source"].startswith("https://")
        assert target["observing_note"]
    # Catalog additions cannot make southern objects rise over Boston.
    north = chart(moment=moment)
    assert not {"NGC 4755", "IC 2602"} & ids(north["targets"])
    city = chart(latitude=-33.87, longitude=151.21, moment=moment, ratio=1e5)
    assert not {"NGC 4755", "IC 2602"} & ids(city["targets"])
    overcast = chart(latitude=-33.87, longitude=151.21, moment=moment, cloud=1)
    assert not overcast["targets"]


def test_daylight_and_polar_day_show_no_night_sky():
    day = chart(moment=datetime(2026, 1, 16, 17, tzinfo=timezone.utc))
    polar = chart(latitude=69.65, longitude=18.96, moment=datetime(2026, 6, 21, 22, tzinfo=timezone.utc))
    for frame in (day, polar):
        assert frame["daylight"]
        assert not frame["stars"] and not frame["targets"]


@pytest.mark.parametrize("day", [date(2026, 3, 7), date(2026, 10, 31)])
def test_five_minute_samples_are_true_instants_across_clock_changes(day):
    night = sky.observe_night(42.36, -71.06, day, "America/New_York")
    stamps = np.array([t.timestamp() for t in night.times])
    assert np.all(np.diff(stamps) == 300)
    # The map's instant and the nightly table's sample describe the same sky.
    index = next(i for i, t in enumerate(night.times) if t.hour == 4)
    instant = sky.observe_moment(42.36, -71.06, night.times[index])
    assert instant.sun_altitude[0] == pytest.approx(night.sun_altitude[index], abs=1e-6)
    assert instant.moon_altitude[0] == pytest.approx(night.moon_altitude[index], abs=1e-6)


def test_frame_api_requires_explicit_valid_coordinates_and_time():
    client = app.test_client()
    query = {"lat": 42.36, "lon": -71.06, "at": AT.isoformat(), "sky_ratio": 9}
    response = client.get("/api/sky-map", query_string=query)
    assert response.status_code == 200
    assert response.json["stars"]
    assert response.json["cloud"] is None
    assert "private" in response.headers["Cache-Control"]
    for bad in ({"lat": "nan"}, {"lat": 91}, {"lon": "inf"}, {"sky_ratio": -1},
                {"sky_ratio": "nan"}, {"cloud": 2}, {"cloud": "nan"},
                {"equipment": "radio"}, {"at": "2026-01-16T01:00:00"},
                {"at": "1800-01-16T01:00:00Z"}, {"at": "nonsense"}):
        assert client.get("/api/sky-map", query_string={**query, **bad}).status_code == 400
    assert client.get("/api/sky-map").status_code == 400


def test_equivalent_timezones_produce_the_same_map():
    client = app.test_client()
    query = {"lat": 42.36, "lon": -71.06, "sky_ratio": 9}
    utc = client.get("/api/sky-map", query_string={**query, "at": "2026-01-16T01:00:00Z"})
    local = client.get("/api/sky-map", query_string={**query, "at": "2026-01-15T20:00:00-05:00"})
    assert utc.json == local.json
