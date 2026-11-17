"""Checks of the sky calculation against things that are known to be true."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from noxorbis import sky

BOSTON = (42.3601, -71.0589, "America/New_York")
SYDNEY = (-33.8688, 151.2093, "Australia/Sydney")
TROMSO = (69.6492, 18.9553, "Europe/Oslo")
EDINBURGH = (55.9533, -3.1883, "Europe/London")


def report(place, day):
    latitude, longitude, tz = place
    return sky.night_report(latitude, longitude, day, tz)


def ids(sightings):
    return {s.id for s in sightings}


def minutes_apart(moment, year, month, day, hour, minute):
    expected = datetime(year, month, day, hour, minute, tzinfo=moment.tzinfo)
    return abs((moment - expected).total_seconds()) / 60


def test_boston_winter_sunset_and_sunrise():
    # Published times for Boston: sunset 4:36 PM on Jan 15, sunrise 7:10 AM on Jan 16.
    r = report(BOSTON, date(2026, 1, 15))
    assert minutes_apart(r.sunset, 2026, 1, 15, 16, 36) <= 2
    assert minutes_apart(r.sunrise, 2026, 1, 16, 7, 10) <= 2
    assert r.darkness == "astronomical"
    assert r.sunset < r.dark_from < r.dark_until < r.sunrise


def test_times_are_in_the_requested_timezone():
    r = report(BOSTON, date(2026, 1, 15))
    assert r.sunset.tzinfo == ZoneInfo("America/New_York")


def test_jupiter_near_opposition_is_up_all_night():
    # Jupiter reached opposition on 10 January 2026, in Gemini.
    r = report(BOSTON, date(2026, 1, 15))
    jupiter = next(s for s in r.solar_system if s.id == "Jupiter")
    assert jupiter.constellation == "Gemini"
    assert jupiter.magnitude == pytest.approx(-2.7, abs=0.2)
    assert jupiter.best_altitude > 60
    assert jupiter.best_direction == "S"
    assert (jupiter.visible_until - jupiter.visible_from).total_seconds() > 10 * 3600


def test_winter_sky_has_winter_objects_only():
    r = report(BOSTON, date(2026, 1, 15))
    seen = ids(r.deep_sky)
    assert {"M42", "M45", "M31", "M44"} <= seen
    # Scorpius and Sagittarius are summer constellations.
    assert not {"M7", "M8", "M22"} & seen


def test_summer_sky_has_summer_objects():
    r = report(BOSTON, date(2026, 7, 15))
    seen = ids(r.deep_sky)
    assert {"M8", "M13", "M22", "M57"} <= seen
    assert "M42" not in seen


def test_orion_nebula_crosses_the_meridian_at_the_right_height():
    # On the meridian, altitude = 90 - latitude + declination = 90 - 42.4 - 5.4.
    r = report(BOSTON, date(2026, 1, 15))
    m42 = next(s for s in r.deep_sky if s.id == "M42")
    assert m42.best_altitude == pytest.approx(42.3, abs=0.5)
    assert m42.best_direction == "S"


def test_far_southern_objects_need_a_southern_observer():
    southern = {"NGC 5139", "NGC 3372", "NGC 292"}  # Omega Centauri, Carina Nebula, SMC
    assert not southern & ids(report(BOSTON, date(2026, 5, 15)).deep_sky)
    assert southern <= ids(report(SYDNEY, date(2026, 5, 15)).deep_sky)


def test_far_northern_objects_never_rise_for_sydney():
    # M81 sits at declination +69, which never clears Sydney's horizon.
    for month in (1, 4, 7, 10):
        assert "M81" not in ids(report(SYDNEY, date(2026, month, 15)).deep_sky)


def test_midnight_sun_means_nothing_to_see():
    r = report(TROMSO, date(2026, 6, 21))
    assert r.darkness is None
    assert r.sunset is None and r.sunrise is None
    assert r.solar_system == [] and r.deep_sky == []


def test_polar_night_is_dark_without_a_sunset():
    r = report(TROMSO, date(2026, 12, 21))
    assert r.sunset is None and r.sunrise is None
    assert r.darkness == "astronomical"
    assert len(r.deep_sky) > 50


def test_bright_summer_night_hides_deep_sky_but_not_planets():
    # Edinburgh at the June solstice only reaches civil twilight.
    r = report(EDINBURGH, date(2026, 6, 21))
    assert r.darkness == "civil"
    assert r.deep_sky == []
    assert r.solar_system


def test_moon_phases():
    # Full Moon on 3 January 2026, new Moon on 18 January 2026.
    full = report(BOSTON, date(2026, 1, 3))
    assert full.moon_phase == "Full Moon"
    assert full.moon_illumination > 0.97
    assert "Moon" in ids(full.solar_system)

    new = report(BOSTON, date(2026, 1, 18))
    assert new.moon_phase == "New Moon"
    assert new.moon_illumination < 0.03
    assert "Moon" not in ids(new.solar_system)


def test_objects_are_listed_brightest_first():
    r = report(BOSTON, date(2026, 1, 15))
    for sightings in (r.solar_system, r.deep_sky):
        magnitudes = [s.magnitude for s in sightings if s.magnitude is not None]
        assert magnitudes == sorted(magnitudes)


def test_every_sighting_is_above_the_minimum_altitude_in_the_dark():
    r = report(BOSTON, date(2026, 1, 15))
    for s in r.deep_sky:
        assert s.best_altitude >= sky.DEEP_SKY_MIN_ALTITUDE
        assert r.dark_from <= s.visible_from <= s.best_time <= s.visible_until <= r.dark_until


@pytest.mark.parametrize(
    "latitude, longitude, day",
    [
        (91, 0, date(2026, 1, 1)),
        (0, 181, date(2026, 1, 1)),
        (0, 0, date(1800, 1, 1)),
        (0, 0, date(2100, 1, 1)),
    ],
)
def test_bad_input_is_rejected(latitude, longitude, day):
    with pytest.raises(ValueError):
        sky.night_report(latitude, longitude, day)


@pytest.mark.parametrize(
    "azimuth, expected",
    [(0, "N"), (90, "E"), (180, "S"), (270, "W"), (359, "N"), (45, "NE"), (200, "SSW")],
)
def test_compass_direction(azimuth, expected):
    assert sky.compass_direction(azimuth) == expected
