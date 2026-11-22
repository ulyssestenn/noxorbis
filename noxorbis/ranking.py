"""Decide which of the night's targets are worth looking at, and when.

sky.py says where everything is; this module says what you can actually see.
For every target and every moment of the night it estimates a *margin*: how
many magnitudes brighter the target is than the faintest thing the observer
could detect at that spot in the sky at that moment.  A positive margin means
visible, and the bigger the easier.

    margin = faintest detectable magnitude  -  how faint the target appears

The faintest detectable magnitude depends on

* the sky background where the target is, which adds up natural darkness,
  light pollution, twilight and moonlight (the Moon's contribution depends on
  its phase, its height, and how far it is from the target);
* the equipment, through how much more light it gathers than the eye.

How faint the target appears depends on

* its catalogued magnitude;
* how low it is, because light near the horizon passes through more air;
* how spread out it is.  A galaxy's magnitude is its total light, but that
  light is smeared over an area, so it is much harder to see than a star of
  the same magnitude.  The "spread penalty" accounts for this.

The margin becomes a 0-100 score through an S-shaped curve (so that a margin
of 0 scores 50), multiplied by the fraction of sky forecast to be clear.
Targets are ranked by the highest score they reach during the night.  The
recommended time is when the score peaks or, since it often stays near its
peak for hours, the moment in that spell when the target is highest.

The formulas are standard approximations from the visual-astronomy
literature.  They are meant to rank targets sensibly, not to predict exactly
what any one observer will see.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from .lightpollution import NATURAL_SKY
from .sky import compass_direction

# --- Equipment ---------------------------------------------------------------

EYE_PUPIL_MM = 7.0  # diameter of a fully dark-adapted pupil


@dataclass(frozen=True)
class Equipment:
    key: str
    label: str
    aperture_mm: float   # diameter of the light-collecting lens or mirror
    assumed: str         # the specific instrument the numbers assume


EQUIPMENT = {
    "eye": Equipment("eye", "Naked eye", EYE_PUPIL_MM, "dark-adapted eyes"),
    "binoculars": Equipment("binoculars", "Binoculars", 50.0, "10×50 binoculars"),
    "telescope": Equipment("telescope", "Telescope", 150.0, "a 150 mm (6-inch) telescope"),
}

# --- Model constants -----------------------------------------------------------

# Dimming per airmass, in magnitudes: a typical value for a clear night near
# sea level.
EXTINCTION = 0.25

# Margins (in magnitudes) that separate the ratings.
EASY = 2.0
VISIBLE = 0.5
CHALLENGING = -0.5   # anything below this is left off the list

# How many magnitudes of margin take the score from 50 to about 73.
SCORE_SCALE = 1.0

# Moments scoring at least this fraction of the night's peak count as equally
# good when choosing the time to recommend.
NEARLY_BEST = 0.98

# Cloud cover up to this fraction is treated as a clear sky: forecasts aren't
# precise enough for a few percent to mean anything.
NEGLIGIBLE_CLOUD = 0.10

# Zenith sky brightness (mag/arcsec^2) through twilight, by Sun altitude.
# Derived from standard illuminance values for sunset and the ends of civil,
# nautical and astronomical twilight.
TWILIGHT_SUN_ALTITUDE = [-18.0, -12.0, -6.0, 0.0]
TWILIGHT_BRIGHTNESS = [NATURAL_SKY, 19.2, 12.6, 7.4]

# The spread penalty: how many magnitudes harder an object is to detect than
# a star of the same total brightness, by how big it looks (in arcminutes,
# after magnification).  Tiny objects behave like stars (the eye adds up all
# their light); big ones are judged by their surface brightness alone.  The
# shape follows Blackwell's (1946) contrast-threshold measurements for a dark
# background; beyond the last point the penalty grows 5 magnitudes for every
# tenfold increase in size.
SPREAD_SIZE = [0.6, 3.6, 9.7, 18.0, 55.0, 121.0, 360.0]
SPREAD_PENALTY = [0.0, 0.25, 0.54, 0.86, 1.56, 2.40, 4.26]

# Galaxies and globular clusters are much brighter in the middle than their
# catalogued size suggests.  Model them by their core: this fraction of the
# diameter, holding half the light (0.75 mag fainter).
CONCENTRATED_KINDS = {"Galaxy", "Galaxy pair", "Galaxy triplet", "Galaxy group", "Globular cluster"}
CORE_SIZE_FRACTION = 0.35
CORE_MAGNITUDE_LOSS = 0.75

# Star clusters are seen as individual stars rather than as a glow, so past
# a point spreading them out further costs nothing: the cap is roughly how
# much fainter a cluster's bright stars are than the cluster as a whole.
RESOLVED_KINDS = {"Open cluster", "Star group", "Cluster with nebula", "Double star"}
RESOLVED_PENALTY_CAP = 2.5

# Used when the ephemeris can't give a planet's magnitude (which happens for
# Mercury and Venus at extreme phases).
TYPICAL_MAGNITUDE = {
    "Mercury": 0.0, "Venus": -4.2, "Mars": 0.7, "Jupiter": -2.2,
    "Saturn": 0.7, "Uranus": 5.7, "Neptune": 7.8,
}


@dataclass
class Sighting:
    """One target, with a verdict on how well it can be seen."""

    id: str
    name: str | None
    kind: str
    constellation: str
    magnitude: float | None
    score: int               # 0 to 100 at its peak, clouds included
    rating: str              # "Easy", "Visible" or "Challenging" in a clear sky
    margin: float            # magnitudes to spare at its peak
    best_time: datetime      # the recommended moment to look
    best_altitude: float     # degrees above the horizon at best_time
    best_azimuth: float      # degrees east of north at best_time
    best_direction: str      # the azimuth as a compass point
    visible_from: datetime
    visible_until: datetime
    sky_brightness: float    # mag/arcsec^2 around the target at the best time
    cloud_cover: float | None   # 0 to 1 at the best time, if there is a forecast
    details: dict = field(default_factory=dict)


@dataclass
class Ranking:
    sightings: list[Sighting]    # best first
    too_faint: int               # targets that are up but beyond the equipment


def observing_magnitude(target):
    """Adopt a documented estimate when present, preserving raw photometry.

    May also return an array for the map's background stars. An unknown
    brightness stays unknown; catalog membership alone never implies visibility.
    """
    estimate = target.details.get("magnitude_estimate")
    if estimate is not None:
        return estimate
    if target.magnitude is not None:
        return target.magnitude
    return TYPICAL_MAGNITUDE.get(target.id)


def rank(night, equipment, sky_ratio, cloud_cover=None):
    """Score every target of `night` and return them best first.

    `sky_ratio` is the light pollution at the site: artificial sky brightness
    divided by natural sky brightness (0 for a pristine sky).  `cloud_cover`
    is the forecast fraction of sky covered (0 to 1) at each of the night's
    time samples, or None if there is no forecast.
    """
    if cloud_cover is None:
        clear = np.ones(len(night.times))
    else:
        # A forecast of a few percent of cloud is as good as a clear sky.
        cloud_cover = np.asarray(cloud_cover, dtype=float)
        clear = np.minimum(1.0, (1.0 - cloud_cover) / (1.0 - NEGLIGIBLE_CLOUD))

    sightings, too_faint = [], 0
    for target in night.targets:
        up = night.after_dusk & (target.altitude >= target.min_altitude)
        if observing_magnitude(target) is None or not up.any():
            continue
        margin, sky_magnitude = detection_margin(night, target, equipment, sky_ratio)

        ease = 1.0 / (1.0 + np.exp(-margin / SCORE_SCALE))
        # The tiny constant keeps the choice of time meaningful under total cloud.
        quality = np.where(up, ease * (clear + 0.001), -np.inf)
        peak = int(np.argmax(quality))

        if margin[peak] < CHALLENGING:
            too_faint += 1
            continue

        # The score often stays close to its peak for hours.  Recommend the
        # moment in that spell when the target is highest.
        near_peak = quality >= NEARLY_BEST * quality[peak]
        best = int(np.argmax(np.where(near_peak, target.altitude, -np.inf)))

        first, last = _stretch_around(best, up & (margin >= CHALLENGING))
        sightings.append(
            Sighting(
                id=target.id,
                name=target.name,
                kind=target.kind,
                constellation=target.constellation,
                magnitude=target.magnitude,
                score=round(100 * ease[peak] * clear[peak]),
                rating=_rating(margin[peak]),
                margin=float(margin[peak]),
                best_time=night.times[best],
                best_altitude=float(target.altitude[best]),
                best_azimuth=float(target.azimuth[best]),
                best_direction=compass_direction(target.azimuth[best]),
                visible_from=night.times[first],
                visible_until=night.times[last],
                sky_brightness=float(sky_magnitude[best]),
                cloud_cover=None if cloud_cover is None else float(cloud_cover[best]),
                details=target.details,
            )
        )

    sightings.sort(key=lambda s: (-s.score, -s.margin))
    return Ranking(sightings=sightings, too_faint=too_faint)


def detection_margin(night, target, equipment, sky_ratio):
    """Detectability at every sample, shared by the list and the sky map.

    Also accepts arrays of point stars at a single moment. Clouds describe
    the chance of a gap, rather than a change in an object's brightness.
    """
    gain = 5 * math.log10(equipment.aperture_mm / EYE_PUPIL_MM)
    magnification = equipment.aperture_mm / EYE_PUPIL_MM
    background = 1.0 + sky_ratio + twilight_glow(night.sun_altitude)
    if target.kind != "Moon":
        separation = angular_separation(
            target.altitude, target.azimuth, night.moon_altitude, night.moon_azimuth
        )
        background = background + moonlight(
            night.moon_illumination, night.moon_altitude, target.altitude, separation
        )
    sky_magnitude = NATURAL_SKY - 2.5 * np.log10(background)
    magnitude = observing_magnitude(target)
    if magnitude is None:
        raise ValueError(f"No observing brightness available for {target.id}")
    margin = naked_eye_limit(sky_magnitude) + gain - (
        magnitude + extinction(target.altitude) + _spread(target, magnification)
    )
    return margin, sky_magnitude


def _rating(margin):
    if margin >= EASY:
        return "Easy"
    if margin >= VISIBLE:
        return "Visible"
    return "Challenging"


def _stretch_around(index, mask):
    """First and last index of the unbroken run of True values around `index`."""
    first = last = index
    while first > 0 and mask[first - 1]:
        first -= 1
    while last < len(mask) - 1 and mask[last + 1]:
        last += 1
    return first, last


def _spread(target, magnification):
    """Magnitudes of difficulty added by the target's size (see module notes)."""
    if not target.size_arcmin:
        return 0.0
    major, minor = target.size_arcmin
    size = math.sqrt(major * minor)
    core_loss = 0.0
    if target.kind in CONCENTRATED_KINDS:
        size *= CORE_SIZE_FRACTION
        core_loss = CORE_MAGNITUDE_LOSS
    penalty = spread_penalty(size * magnification)
    if target.kind in RESOLVED_KINDS:
        penalty = min(penalty, RESOLVED_PENALTY_CAP)
    return core_loss + penalty


# --- The physical pieces -------------------------------------------------------


def naked_eye_limit(sky_magnitude):
    """Faintest star visible to the naked eye under a sky of given brightness.

    `sky_magnitude` is in mag/arcsec^2.  This is the usual conversion between
    sky brightness and naked-eye limiting magnitude: about 6.6 under a
    pristine sky (22.0) and about 4 in a city (18.0).
    """
    return 7.93 - 5.0 * np.log10(10.0 ** (4.316 - sky_magnitude / 5.0) + 1.0)


def spread_penalty(apparent_size_arcmin):
    """Extra magnitudes needed to detect an object of this apparent size."""
    log_size = math.log10(max(apparent_size_arcmin, SPREAD_SIZE[0]))
    largest = math.log10(SPREAD_SIZE[-1])
    if log_size > largest:
        return SPREAD_PENALTY[-1] + 5.0 * (log_size - largest)
    return float(np.interp(log_size, np.log10(SPREAD_SIZE), SPREAD_PENALTY))


def extinction(altitude_degrees):
    """Magnitudes lost to the atmosphere, relative to straight overhead."""
    return EXTINCTION * (_airmass(altitude_degrees) - 1.0)


def _airmass(altitude_degrees):
    """How many atmospheres' worth of air the line of sight passes through."""
    return 1.0 / np.sin(np.radians(np.clip(altitude_degrees, 3.0, 90.0)))


def twilight_glow(sun_altitude):
    """Brightness added to the sky by twilight, in natural-dark-sky units."""
    brightness = np.interp(sun_altitude, TWILIGHT_SUN_ALTITUDE, TWILIGHT_BRIGHTNESS)
    return 10.0 ** (0.4 * (NATURAL_SKY - brightness)) - 1.0


def angular_separation(altitude1, azimuth1, altitude2, azimuth2):
    """Angle in degrees between two directions given as altitude and azimuth."""
    a1, a2 = np.radians(altitude1), np.radians(altitude2)
    cosine = np.sin(a1) * np.sin(a2) + np.cos(a1) * np.cos(a2) * np.cos(
        np.radians(azimuth1 - azimuth2)
    )
    return np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))


def moonlight(illumination, moon_altitude, target_altitude, separation):
    """Brightness the Moon adds to the sky at a target, in natural-sky units.

    This is the model of Krisciunas & Schaefer (1991), which is built from
    three things: how bright the Moon is at its current phase, how much of
    its light the atmosphere scatters through the angle between the Moon and
    the target, and how much air lies along each of the two lines of sight.
    """
    # Phase angle: 0 degrees at full Moon, 180 at new.
    phase = math.degrees(math.acos(max(-1.0, min(1.0, 2.0 * illumination - 1.0))))
    moon_brightness = 10.0 ** (-0.4 * (3.84 + 0.026 * phase + 4e-9 * phase**4))

    scattering = (
        10.0**5.36 * (1.06 + np.cos(np.radians(separation)) ** 2)
        + 10.0 ** (6.15 - separation / 40.0)
    )

    def air(altitude):
        zenith_distance = np.radians(90.0 - np.clip(altitude, 0.0, 90.0))
        return (1.0 - 0.96 * np.sin(zenith_distance) ** 2) ** -0.5

    nanolamberts = (
        scattering
        * moon_brightness
        * 10.0 ** (-0.4 * EXTINCTION * air(moon_altitude))
        * (1.0 - 10.0 ** (-0.4 * EXTINCTION * air(target_altitude)))
    )
    # The model works in nanolamberts; this is the natural sky in those units.
    natural_sky = 34.08 * math.exp(20.7233 - 0.92104 * NATURAL_SKY)
    return np.where(moon_altitude > 0, nanolamberts / natural_sky, 0.0)
