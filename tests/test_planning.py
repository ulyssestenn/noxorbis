"""Session recommendations must work as continuous, real observing windows."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from noxorbis import planning, ranking, sky


def night(start=None, magnitude=-2.0, kind="Planet"):
    start = start or datetime(2026, 1, 15, 18, tzinfo=timezone.utc)
    times = [(start.astimezone(timezone.utc) + timedelta(minutes=5 * i)).astimezone(start.tzinfo) for i in range(61)]
    target = sky.Target("Jupiter", None, kind, "", magnitude, None,
                        np.full(61, 60.0), np.full(61, 180.0), 5.0)
    return sky.Night(
        date=start.date(), latitude=42.36, longitude=-71.06, timezone="UTC", times=times,
        sun_altitude=np.full(61, -25.0), moon_altitude=np.full(61, -20.0),
        moon_azimuth=np.zeros(61), moon_phase="New Moon", moon_illumination=0,
        sunset=None, sunrise=None, dark_from=None, dark_until=None,
        darkness="astronomical", targets=[target],
    )


def recommend(n, clouds=None):
    return planning.recommend(n, ranking.EQUIPMENT["eye"], 0, clouds)


def test_clear_night_offers_a_real_hour_and_states_the_no_forecast_assumption():
    n = night()
    p = recommend(n)
    assert p["available"] and p["duration_minutes"] == 60
    start, end = datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"])
    assert (end.timestamp() - start.timestamp()) == 3600
    assert start <= datetime.fromisoformat(p["at"]) <= end
    assert "forecast unavailable" in p["weather_note"]
    assert p["targets"][0]["id"] == "Jupiter"


def test_waits_for_a_sustained_clearer_spell():
    n = night()
    clouds = np.full(61, 0.8)
    clouds[24:49] = 0.1
    clouds[1] = 0  # a single clear sample is not a useful session
    p = recommend(n, clouds)
    assert n.times[24] <= datetime.fromisoformat(p["start"]) < n.times[49]
    assert datetime.fromisoformat(p["end"]) <= n.times[48]
    assert p["has_forecast"]


def test_overcast_does_not_produce_a_recommendation():
    p = recommend(night(), np.ones(61))
    assert not p["available"] and p["at"] is None
    assert "overcast" in p["summary"]


def test_a_short_gap_is_not_stretched_across_clouds():
    n = night()
    clouds = np.ones(61)
    clouds[12:17] = 0.1  # four intervals: 20 minutes
    clouds[30:34] = 0.1
    p = recommend(n, clouds)
    assert p["available"] and p["duration_minutes"] == 20
    assert p["start"] == n.times[12].isoformat()
    assert p["end"] == n.times[16].isoformat()
    assert "shorter" in p["summary"]


def test_moonlight_can_move_the_window_later_without_rewarding_the_moon():
    n = night(magnitude=4.5, kind="Open cluster")
    n.targets[0].id = "Test cluster"
    n.moon_illumination = 1
    n.moon_altitude[:36] = 60
    n.moon_azimuth[:] = 180
    n.targets.append(sky.Target("Moon", None, "Moon", "", -12, None,
                               n.moon_altitude, n.moon_azimuth, 5))
    p = recommend(n)
    assert datetime.fromisoformat(p["start"]) >= n.times[36]
    assert "Moon" not in {t["id"] for t in p["targets"]}
    assert "below the horizon" in p["moon_note"]


def test_the_moon_is_a_useful_fallback_when_nothing_else_is_within_reach():
    n = night()
    n.targets[0].id, n.targets[0].kind = "Moon", "Moon"
    assert recommend(n)["targets"][0]["id"] == "Moon"


def test_a_missing_measurement_can_use_a_sourced_estimate_in_ranking_and_planning():
    n = night(magnitude=None, kind="Open cluster")
    target = n.targets[0]
    target.id = "Documented cluster"
    # Being present in the catalog does not by itself mean it is visible.
    assert not recommend(n)["available"]
    assert not ranking.rank(n, ranking.EQUIPMENT["eye"], 0).sightings
    target.details = {"magnitude_estimate": 4.2, "observing_source": "https://example.org/guide"}
    assert recommend(n)["available"]
    sighting = ranking.rank(n, ranking.EQUIPMENT["eye"], 0).sightings[0]
    assert sighting.magnitude is None and sighting.details["magnitude_estimate"] == 4.2
    target.magnitude = 20  # the adopted estimate is intentional, not just a null fallback
    assert recommend(n)["available"]
    assert ranking.rank(n, ranking.EQUIPMENT["eye"], 0).sightings
    # The same estimate still has to pass the actual sky/equipment model.
    assert not planning.recommend(n, ranking.EQUIPMENT["eye"], 1e5)["available"]
    assert not ranking.rank(n, ranking.EQUIPMENT["eye"], 1e5).sightings


@pytest.mark.parametrize("problem", ["daylight", "below horizon", "too faint"])
def test_no_window_when_there_are_no_observable_targets(problem):
    n = night()
    if problem == "daylight":
        n.sun_altitude[:] = 10
    elif problem == "below horizon":
        n.targets[0].altitude[:] = -20
    else:
        n.targets[0].magnitude = 30
    assert not recommend(n)["available"]


def test_repeated_hour_keeps_a_sixty_minute_session_and_labels_both_offsets():
    n = night(start=datetime(2026, 11, 1, 0, 30, tzinfo=ZoneInfo("America/New_York")))
    clouds = np.ones(61)
    clouds[12:25] = 0
    p = recommend(n, clouds)
    assert p["duration_minutes"] == 60
    assert p["start"].endswith("-04:00") and p["end"].endswith("-05:00")
    assert "EDT" in p["time_label"] and "EST" in p["time_label"]


def test_real_night_recommendations_obey_darkness_horizon_and_equipment():
    n = sky.observe_night(42.36, -71.06, date(2026, 1, 15), "America/New_York")
    p = planning.recommend(n, ranking.EQUIPMENT["eye"], 9)
    best = next(i for i, t in enumerate(n.times) if t.isoformat() == p["at"])
    targets = {t.id: t for t in n.targets}
    assert n.after_dusk[best]
    for shown in p["targets"]:
        t = targets[shown["id"]]
        margin, _ = ranking.detection_margin(n, t, ranking.EQUIPMENT["eye"], 9)
        assert t.altitude[best] >= t.min_altitude
        assert margin[best] >= ranking.CHALLENGING
