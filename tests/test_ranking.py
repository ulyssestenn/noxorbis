"""Checks that the ranking agrees with what observers actually experience."""

from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import pytest

from noxorbis import ranking, sky
from noxorbis.lightpollution import magnitude_to_ratio

BOSTON = (42.3601, -71.0589, "America/New_York")

# Zenith brightness in mag/arcsec^2.
CITY, SUBURB, DARK = 17.5, 19.5, 21.8

NEW_MOON = date(2026, 1, 15)    # thin crescent, out of the way all evening
FULL_MOON = date(2026, 1, 3)


@lru_cache
def night_of(day):
    return sky.observe_night(BOSTON[0], BOSTON[1], day, BOSTON[2])


def rank(equipment, sky_magnitude, day=NEW_MOON, cloud_cover=None):
    return ranking.rank(
        night_of(day), ranking.EQUIPMENT[equipment], magnitude_to_ratio(sky_magnitude), cloud_cover
    )


def by_id(result):
    return {s.id: s for s in result.sightings}


# --- The physical pieces ------------------------------------------------------


def test_naked_eye_limit_matches_experience():
    assert ranking.naked_eye_limit(22.0) == pytest.approx(6.6, abs=0.2)   # pristine
    assert ranking.naked_eye_limit(18.0) == pytest.approx(4.0, abs=0.3)   # city
    assert ranking.naked_eye_limit(21.0) > ranking.naked_eye_limit(19.0)


def test_spread_penalty_grows_with_size():
    sizes = [0.1, 1, 5, 20, 60, 200, 400, 4000]
    penalties = [ranking.spread_penalty(s) for s in sizes]
    assert penalties[0] == pytest.approx(0.0)       # star-like
    assert penalties == sorted(penalties)
    # Beyond the table: 5 magnitudes per tenfold increase in size.
    assert ranking.spread_penalty(3600) - ranking.spread_penalty(360) == pytest.approx(5.0)


def test_extinction_is_zero_overhead_and_grows_towards_the_horizon():
    assert ranking.extinction(90.0) == pytest.approx(0.0)
    assert ranking.extinction(30.0) == pytest.approx(ranking.EXTINCTION)   # 2 airmasses
    assert ranking.extinction(10.0) > ranking.extinction(30.0)


def test_twilight_glow_fades_to_nothing():
    glow = ranking.twilight_glow(np.array([-30.0, -18.0, -12.0, -6.0]))
    assert glow[0] == glow[1] == pytest.approx(0.0)
    assert 0 < glow[2] < glow[3]


def test_angular_separation():
    assert ranking.angular_separation(0, 0, 0, 90) == pytest.approx(90)
    assert ranking.angular_separation(90, 0, 0, 123) == pytest.approx(90)
    assert ranking.angular_separation(30, 40, 30, 40) == pytest.approx(0, abs=1e-4)


def test_moonlight_brightens_the_sky_by_a_realistic_amount():
    def sky_with_moon(illumination, moon_altitude=45.0, separation=90.0):
        added = float(ranking.moonlight(illumination, moon_altitude, 45.0, separation))
        return 22.0 - 2.5 * np.log10(1.0 + added)

    # A full Moon takes a pristine sky to roughly 18-19 mag/arcsec^2.
    assert 17.5 < sky_with_moon(1.0) < 19.5
    assert sky_with_moon(0.5) > sky_with_moon(1.0)          # quarter Moon: darker
    assert sky_with_moon(1.0, separation=20) < sky_with_moon(1.0, separation=90)
    assert float(ranking.moonlight(1.0, -5.0, 45.0, 90.0)) == 0.0   # Moon below horizon


# --- Whole rankings -----------------------------------------------------------


def test_city_naked_eye_shows_planets_and_little_else():
    result = rank("eye", CITY)
    seen = by_id(result)
    assert seen["Jupiter"].rating == "Easy"
    assert seen["Saturn"].rating == "Easy"
    assert not {"M31", "M44", "M33", "M1", "Uranus", "Neptune"} & set(seen)
    assert len(result.sightings) < 10
    assert result.too_faint > 100


def test_dark_sky_naked_eye_shows_the_classic_naked_eye_objects():
    seen = by_id(rank("eye", DARK))
    assert {"M45", "M31", "M44", "NGC 869"} <= set(seen)
    assert seen["M45"].rating == "Easy"
    # Things that need optics even under a perfect sky.
    assert not {"Neptune", "M1", "M57", "M51"} & set(seen)


def test_andromeda_galaxy_gets_easier_with_darker_skies_and_more_aperture():
    assert "M31" not in by_id(rank("eye", CITY))
    assert by_id(rank("eye", DARK))["M31"].margin > 0.5
    binoculars = [by_id(rank("binoculars", s))["M31"].margin for s in (CITY, SUBURB, DARK)]
    assert binoculars == sorted(binoculars)
    assert by_id(rank("binoculars", SUBURB))["M31"].margin > by_id(rank("eye", DARK))["M31"].margin


def test_faint_planets_need_optics():
    assert "Neptune" not in by_id(rank("eye", DARK))
    assert by_id(rank("binoculars", SUBURB))["Neptune"].rating in ("Visible", "Easy")
    assert by_id(rank("telescope", CITY))["Neptune"].rating == "Easy"


def test_telescope_reaches_the_ring_nebula_from_the_suburbs():
    assert "M57" not in by_id(rank("eye", DARK))
    assert by_id(rank("telescope", SUBURB))["M57"].rating in ("Visible", "Easy")


def test_more_aperture_never_shows_less():
    for sky_magnitude in (CITY, SUBURB, DARK):
        eye, binoculars, telescope = (
            by_id(rank(e, sky_magnitude)) for e in ("eye", "binoculars", "telescope")
        )
        assert set(eye) <= set(binoculars) <= set(telescope)
        for target_id, sighting in eye.items():
            assert binoculars[target_id].margin > sighting.margin


def test_full_moon_washes_out_faint_objects():
    dark, moonlit = rank("binoculars", DARK), rank("binoculars", DARK, day=FULL_MOON)
    assert len(moonlit.sightings) < len(dark.sightings)
    assert by_id(moonlit)["M31"].margin < by_id(dark)["M31"].margin
    assert by_id(moonlit)["M31"].sky_brightness < 20.5
    # The Moon itself is the easiest thing in the sky.
    assert moonlit.sightings[0].id == "Moon"
    assert moonlit.sightings[0].score == 100


def test_planets_are_best_after_twilight_fades():
    night = night_of(NEW_MOON)
    saturn = by_id(rank("eye", SUBURB))["Saturn"]
    # Saturn is sinking all evening, so it is highest at civil dusk, but the
    # sky is still too bright then.  The best time is a compromise: once the
    # twilight has mostly gone, before Saturn has sunk much further.
    civil_dusk = next(t for t, dark in zip(night.times, night.after_dusk) if dark)
    assert timedelta(minutes=30) <= saturn.best_time - civil_dusk <= timedelta(minutes=90)


def test_ranking_is_best_first():
    result = rank("binoculars", SUBURB)
    keys = [(-s.score, -s.margin) for s in result.sightings]
    assert keys == sorted(keys)
    assert result.sightings[0].id == "Jupiter"


def test_every_sighting_is_consistent():
    night = night_of(NEW_MOON)
    for s in rank("telescope", SUBURB).sightings:
        assert 0 <= s.score <= 100
        assert s.margin >= ranking.CHALLENGING
        assert s.rating in ("Easy", "Visible", "Challenging")
        assert night.times[0] <= s.visible_from <= s.best_time <= s.visible_until <= night.times[-1]
        assert s.best_altitude >= 5
        assert s.cloud_cover is None


# --- Clouds ---------------------------------------------------------------------


def test_overcast_sky_scores_zero_but_keeps_ratings():
    night = night_of(NEW_MOON)
    clear = rank("eye", DARK)
    overcast = rank("eye", DARK, cloud_cover=np.ones(len(night.times)))
    assert all(s.score == 0 for s in overcast.sightings)
    assert by_id(overcast)["Jupiter"].rating == by_id(clear)["Jupiter"].rating
    assert by_id(overcast)["Jupiter"].cloud_cover == pytest.approx(1.0)
    # With nothing to choose between, the best time is still the clear-sky one.
    assert by_id(overcast)["Jupiter"].best_time == by_id(clear)["Jupiter"].best_time


def test_cloud_scales_the_score():
    night = night_of(NEW_MOON)

    def jupiter(cover):
        return by_id(rank("eye", DARK, cloud_cover=np.full(len(night.times), cover)))["Jupiter"]

    clear = by_id(rank("eye", DARK))["Jupiter"]
    # A few percent of cloud is within the noise of any forecast.
    assert jupiter(0.05).score == clear.score
    assert jupiter(0.55).score == pytest.approx(clear.score / 2, abs=1)
    assert jupiter(0.55).cloud_cover == pytest.approx(0.55)


def test_recommended_time_is_when_the_target_is_highest():
    # Jupiter is unmissable all night, so the time to recommend is simply
    # when it stands highest: on the meridian, due south.
    jupiter = by_id(rank("eye", DARK))["Jupiter"]
    assert jupiter.best_direction == "S"
    assert jupiter.best_altitude > 65


def test_best_time_moves_to_the_clear_part_of_the_night():
    night = night_of(NEW_MOON)
    jupiter_clear = by_id(rank("eye", DARK))["Jupiter"]     # best near midnight
    # Cloud rolls in at 9 PM and stays.
    cloud = np.array([1.0 if (t.hour >= 21 or t.hour < 12) else 0.0 for t in night.times])
    jupiter = by_id(rank("eye", DARK, cloud_cover=cloud))["Jupiter"]
    assert jupiter.best_time < jupiter_clear.best_time
    assert jupiter.best_time.hour < 21
    assert jupiter.cloud_cover == 0.0
    assert jupiter.score > 90
