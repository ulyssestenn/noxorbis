"""Checks of the sky geometry against things that are known to be true."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from noxorbis import sky

BOSTON = (42.3601, -71.0589, "America/New_York")
SYDNEY = (-33.8688, 151.2093, "Australia/Sydney")
TROMSO = (69.6492, 18.9553, "Europe/Oslo")
EDINBURGH = (55.9533, -3.1883, "Europe/London")


def observe(place, day):
    latitude, longitude, tz = place
    return sky.observe_night(latitude, longitude, day, tz)


def ids(night):
    return {t.id for t in night.targets}


def target(night, target_id):
    return next(t for t in night.targets if t.id == target_id)


def minutes_apart(moment, year, month, day, hour, minute):
    expected = datetime(year, month, day, hour, minute, tzinfo=moment.tzinfo)
    return abs((moment - expected).total_seconds()) / 60


def test_boston_winter_sunset_and_sunrise():
    # Published times for Boston: sunset 4:36 PM on Jan 15, sunrise 7:10 AM on Jan 16.
    night = observe(BOSTON, date(2026, 1, 15))
    assert minutes_apart(night.sunset, 2026, 1, 15, 16, 36) <= 2
    assert minutes_apart(night.sunrise, 2026, 1, 16, 7, 10) <= 2
    assert night.darkness == "astronomical"
    assert night.sunset < night.dark_from < night.dark_until < night.sunrise


def test_the_night_runs_from_noon_to_noon_in_local_time():
    night = observe(BOSTON, date(2026, 1, 15))
    assert night.times[0] == datetime(2026, 1, 15, 12, tzinfo=ZoneInfo("America/New_York"))
    assert night.times[-1] == datetime(2026, 1, 16, 12, tzinfo=ZoneInfo("America/New_York"))
    assert len(night.times) == len(night.sun_altitude) == len(night.moon_altitude)
    assert all(len(t.altitude) == len(night.times) for t in night.targets)


def test_jupiter_near_opposition():
    # Jupiter reached opposition on 10 January 2026, in Gemini.
    night = observe(BOSTON, date(2026, 1, 15))
    jupiter = target(night, "Jupiter")
    assert jupiter.kind == "Planet"
    assert jupiter.constellation == "Gemini"
    assert jupiter.magnitude == pytest.approx(-2.7, abs=0.2)
    highest = int(np.argmax(jupiter.altitude))
    assert jupiter.altitude[highest] > 60
    assert sky.compass_direction(jupiter.azimuth[highest]) == "S"
    # At opposition it crosses the meridian around midnight.
    assert night.times[highest].hour in (23, 0)


def test_winter_sky_has_winter_objects_only():
    seen = ids(observe(BOSTON, date(2026, 1, 15)))
    assert {"M42", "M45", "M31", "M44"} <= seen
    # Scorpius and Sagittarius are summer constellations.
    assert not {"M7", "M8", "M22"} & seen


def test_summer_sky_has_summer_objects():
    seen = ids(observe(BOSTON, date(2026, 7, 15)))
    assert {"M8", "M13", "M22", "M57"} <= seen
    assert "M42" not in seen


def test_orion_nebula_crosses_the_meridian_at_the_right_height():
    # On the meridian, altitude = 90 - latitude + declination = 90 - 42.4 - 5.4.
    m42 = target(observe(BOSTON, date(2026, 1, 15)), "M42")
    highest = int(np.argmax(m42.altitude))
    assert m42.altitude[highest] == pytest.approx(42.3, abs=0.5)
    assert sky.compass_direction(m42.azimuth[highest]) == "S"


def test_far_southern_objects_need_a_southern_observer():
    southern = {"NGC 5139", "NGC 3372", "NGC 292"}  # Omega Centauri, Carina Nebula, SMC
    assert not southern & ids(observe(BOSTON, date(2026, 5, 15)))
    assert southern <= ids(observe(SYDNEY, date(2026, 5, 15)))


def test_far_northern_objects_never_rise_for_sydney():
    # M81 sits at declination +69, which never clears Sydney's horizon.
    for month in (1, 4, 7, 10):
        assert "M81" not in ids(observe(SYDNEY, date(2026, month, 15)))


def test_midnight_sun_means_no_targets():
    night = observe(TROMSO, date(2026, 6, 21))
    assert night.darkness is None
    assert night.sunset is None and night.sunrise is None
    assert night.targets == []
    assert not night.after_dusk.any()


def test_polar_night_is_dark_without_a_sunset():
    night = observe(TROMSO, date(2026, 12, 21))
    assert night.sunset is None and night.sunrise is None
    assert night.darkness == "astronomical"
    assert len(night.targets) > 50


def test_bright_summer_night_only_reaches_civil_twilight():
    night = observe(EDINBURGH, date(2026, 6, 21))
    assert night.darkness == "civil"
    assert night.sun_altitude.min() > sky.NAUTICAL


def test_moon_phases():
    # Full Moon on 3 January 2026, new Moon on 18 January 2026.
    full = observe(BOSTON, date(2026, 1, 3))
    assert full.moon_phase == "Full Moon"
    assert full.moon_illumination > 0.97
    assert target(full, "Moon").details["phase"] == "Full Moon"

    new = observe(BOSTON, date(2026, 1, 18))
    assert new.moon_phase == "New Moon"
    assert new.moon_illumination < 0.03
    assert "Moon" not in ids(new)


def test_deep_sky_sizes_are_filled_in():
    night = observe(BOSTON, date(2026, 1, 15))
    assert target(night, "M31").size_arcmin == pytest.approx((177.83, 69.66))
    # Only one dimension is catalogued for the Beehive, so it counts as round.
    major, minor = target(night, "M44").size_arcmin
    assert major == minor
    assert target(night, "Jupiter").size_arcmin is None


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
        sky.observe_night(latitude, longitude, day)


@pytest.mark.parametrize(
    "azimuth, expected",
    [(0, "N"), (90, "E"), (180, "S"), (270, "W"), (359, "N"), (45, "NE"), (200, "SSW")],
)
def test_compass_direction(azimuth, expected):
    assert sky.compass_direction(azimuth) == expected
