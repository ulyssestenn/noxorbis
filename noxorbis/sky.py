"""Work out what is up in the sky on a given night.

Everything here is pure calculation: give `night_report` a place and a date
and it answers from the bundled ephemeris and catalog, without touching the
network.

How it works
------------
The night belonging to a calendar date runs from that date's evening to the
next morning, so the calculation samples the 24 hours from local noon to
local noon in STEP_MINUTES steps.  For each sample it knows the altitude of
the Sun, which tells it when the sky is dark, and the altitude of every
candidate object.  An object makes the list if it is at least a minimum
altitude above the horizon at some moment while the sky is dark enough for
it.

Two kinds of "dark enough" are used.  The Moon and planets are bright, so
they count as soon as civil twilight ends (Sun 6 degrees down); Mercury and
Venus are never seen any other way.  Deep-sky objects need real darkness, so
they wait for astronomical twilight to end (Sun 18 degrees down), or the
darkest twilight the date offers at high latitudes in summer.
"""

import math
import warnings
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
from skyfield import almanac
from skyfield.api import Loader, Star, load_constellation_map, wgs84
from skyfield.magnitudelib import planetary_magnitude
from skyfield_data import get_skyfield_data_path

from . import catalog

STEP_MINUTES = 5

# Sun altitudes, in degrees, that mark the events of a night.
SUN_HORIZON = -0.833  # sunrise/sunset: allows for refraction and the Sun's radius
CIVIL = -6.0
NAUTICAL = -12.0
ASTRONOMICAL = -18.0

# How high an object has to climb to be worth listing.  Planets get a lower
# bar because Mercury and Venus only ever appear low in the twilight.
PLANET_MIN_ALTITUDE = 5.0
DEEP_SKY_MIN_ALTITUDE = 10.0

# The bundled ephemeris (DE421) covers mid-1899 to late 2053.
EARLIEST_DATE = Date(1900, 1, 1)
LATEST_DATE = Date(2050, 12, 31)

PLANETS = [
    ("Mercury", "mercury"),
    ("Venus", "venus"),
    ("Mars", "mars"),
    ("Jupiter", "jupiter barycenter"),
    ("Saturn", "saturn barycenter"),
    ("Uranus", "uranus barycenter"),
    ("Neptune", "neptune barycenter"),
]

MOON_PHASES = [
    "New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous",
    "Full Moon", "Waning Gibbous", "Last Quarter", "Waning Crescent",
]

COMPASS_POINTS = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
]

# skyfield-data ships the ephemeris inside the package, so nothing is
# downloaded at runtime.  It warns when its Earth-orientation file is stale,
# but that file is not used here (the timescale below is Skyfield's built-in
# one), so the warning would only be noise.
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    _load = Loader(get_skyfield_data_path())
_ts = _load.timescale(builtin=True)
_eph = _load("de421.bsp")
_constellation_at = load_constellation_map()


@dataclass
class Sighting:
    """One object that can be seen on the night in question."""

    id: str                # "M31", "Jupiter"
    name: str | None       # common name, if it has one: "Andromeda Galaxy"
    kind: str              # "Planet", "Galaxy", "Open cluster", ...
    constellation: str
    magnitude: float | None
    best_time: datetime    # when it is highest while the sky is dark
    best_altitude: float   # degrees above the horizon at best_time
    best_direction: str    # compass point to face at best_time
    visible_from: datetime
    visible_until: datetime
    details: dict = field(default_factory=dict)


@dataclass
class NightReport:
    """Everything the app knows about one night at one place."""

    date: Date
    latitude: float
    longitude: float
    timezone: str
    sunset: datetime | None
    sunrise: datetime | None
    dark_from: datetime | None   # start of the window used for deep-sky objects
    dark_until: datetime | None
    darkness: str | None         # "astronomical", "nautical", "civil" or None
    moon_phase: str
    moon_illumination: float     # 0 to 1
    solar_system: list[Sighting]
    deep_sky: list[Sighting]


def compass_direction(azimuth_degrees):
    """Convert an azimuth (0 = north, 90 = east) to a 16-point compass name."""
    return COMPASS_POINTS[round(azimuth_degrees / 22.5) % 16]


def night_report(latitude, longitude, date, tz_name="UTC"):
    """Calculate what is visible on the night that begins on `date`.

    Times in the result are in the `tz_name` timezone.
    """
    if not -90 <= latitude <= 90:
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not -180 <= longitude <= 180:
        raise ValueError("Longitude must be between -180 and 180 degrees.")
    if not EARLIEST_DATE <= date <= LATEST_DATE:
        raise ValueError(
            f"Date must be between {EARLIEST_DATE.year} and {LATEST_DATE.year}."
        )

    tz = ZoneInfo(tz_name)
    start = datetime.combine(date, time(12), tzinfo=tz)
    start_utc = start.astimezone(timezone.utc)
    minutes = np.arange(0, 24 * 60 + 1, STEP_MINUTES)
    t = _ts.utc(
        start_utc.year, start_utc.month, start_utc.day,
        start_utc.hour, start_utc.minute + minutes,
    )

    def local_time(offset_minutes):
        """Minutes after the start of the window -> local datetime."""
        return start + timedelta(minutes=round(float(offset_minutes)))

    earth = _eph["earth"]
    observer = earth + wgs84.latlon(latitude, longitude)
    observed_from_here = observer.at(t)

    sun_altitude = observed_from_here.observe(_eph["sun"]).apparent().altaz()[0].degrees

    sunset = _crossing(minutes, sun_altitude, SUN_HORIZON, going_down=True)
    sunrise = _crossing(minutes, sun_altitude, SUN_HORIZON, going_down=False)

    # Deep-sky objects use the darkest kind of night this date has to offer.
    darkness, dark_limit = None, None
    for label, limit in (
        ("astronomical", ASTRONOMICAL), ("nautical", NAUTICAL), ("civil", CIVIL),
    ):
        if (sun_altitude < limit).any():
            darkness, dark_limit = label, limit
            break

    dark_from = dark_until = None
    if darkness:
        dark_from = _crossing(minutes, sun_altitude, dark_limit, going_down=True)
        dark_until = _crossing(minutes, sun_altitude, dark_limit, going_down=False)

    bright_object_sky = sun_altitude < CIVIL
    # Nautical twilight is the brightest sky in which deep-sky objects are
    # worth attempting at all.
    deep_sky_sky = (
        sun_altitude < dark_limit
        if darkness in ("astronomical", "nautical")
        else np.zeros(len(minutes), dtype=bool)
    )

    # The Moon's phase barely changes over a night; take it at local midnight.
    midnight = t[len(minutes) // 2]
    phase_angle = almanac.moon_phase(_eph, midnight).degrees
    moon_phase = MOON_PHASES[round(phase_angle / 45) % 8]
    moon_illumination = float(almanac.fraction_illuminated(_eph, "moon", midnight))

    solar_system = _solar_system_sightings(
        observer, t, minutes, bright_object_sky, local_time,
        moon_phase, moon_illumination,
    )
    deep_sky = _deep_sky_sightings(
        earth, t, minutes, latitude, longitude, deep_sky_sky, local_time,
    )

    return NightReport(
        date=date,
        latitude=latitude,
        longitude=longitude,
        timezone=tz_name,
        sunset=local_time(sunset) if sunset is not None else None,
        sunrise=local_time(sunrise) if sunrise is not None else None,
        dark_from=local_time(dark_from) if dark_from is not None else None,
        dark_until=local_time(dark_until) if dark_until is not None else None,
        darkness=darkness,
        moon_phase=moon_phase,
        moon_illumination=moon_illumination,
        solar_system=_brightest_first(solar_system),
        deep_sky=_brightest_first(deep_sky),
    )


def _brightest_first(sightings):
    """Sort by magnitude (smaller is brighter), unknown magnitudes last."""
    return sorted(
        sightings,
        key=lambda s: (s.magnitude is None, s.magnitude if s.magnitude is not None else 0),
    )


def _crossing(minutes, altitude, threshold, going_down):
    """When the altitude curve crosses `threshold`, in minutes from the start.

    Returns the first downward crossing (an evening event), or the first
    upward crossing after it (a morning event).  The crossing is linearly
    interpolated between the two samples that straddle it.  Returns None if
    it never happens, which is normal near the poles.
    """
    below = altitude < threshold
    downs = np.flatnonzero(~below[:-1] & below[1:])
    ups = np.flatnonzero(below[:-1] & ~below[1:])
    if going_down:
        candidates = downs
    else:
        candidates = ups[ups > downs[0]] if len(downs) else ups
    if len(candidates) == 0:
        return None
    i = candidates[0]
    fraction = (altitude[i] - threshold) / (altitude[i] - altitude[i + 1])
    return minutes[i] + fraction * (minutes[i + 1] - minutes[i])


def _best_viewing(altitude, usable):
    """Pick out the best moment and the stretch of visibility around it.

    `usable` marks the samples where the object is both high enough and in a
    dark enough sky.  Returns (index of the highest usable sample, first
    index, last index) of the unbroken usable stretch around that moment, or
    None if the object is never usable.
    """
    if not usable.any():
        return None
    best = int(np.argmax(np.where(usable, altitude, -np.inf)))
    first = last = best
    while first > 0 and usable[first - 1]:
        first -= 1
    while last < len(usable) - 1 and usable[last + 1]:
        last += 1
    return best, first, last


def _solar_system_sightings(
    observer, t, minutes, dark_sky, local_time, moon_phase, moon_illumination
):
    sightings = []
    bodies = [("Moon", "moon")] + PLANETS
    for name, key in bodies:
        apparent = observer.at(t).observe(_eph[key]).apparent()
        alt, az, _ = apparent.altaz()
        min_altitude = PLANET_MIN_ALTITUDE
        viewing = _best_viewing(alt.degrees, dark_sky & (alt.degrees >= min_altitude))
        if viewing is None:
            continue
        best, first, last = viewing

        at_best = observer.at(t[best]).observe(_eph[key])
        if name == "Moon":
            kind = "Moon"
            magnitude = _moon_magnitude(moon_illumination)
            details = {"phase": moon_phase, "illumination": moon_illumination}
        else:
            kind = "Planet"
            magnitude = float(planetary_magnitude(at_best))
            if math.isnan(magnitude):
                magnitude = None
            details = {}

        sightings.append(
            Sighting(
                id=name,
                name=None,
                kind=kind,
                constellation=catalog.constellation_name(_constellation_at(at_best)),
                magnitude=round(magnitude, 1) if magnitude is not None else None,
                best_time=local_time(minutes[best]),
                best_altitude=float(alt.degrees[best]),
                best_direction=compass_direction(az.degrees[best]),
                visible_from=local_time(minutes[first]),
                visible_until=local_time(minutes[last]),
                details=details,
            )
        )
    return sightings


def _moon_magnitude(illumination):
    """Rough apparent magnitude of the Moon from its illuminated fraction.

    Uses the standard empirical fit in the phase angle (0 degrees = full).
    """
    phase_angle = math.degrees(math.acos(max(-1.0, min(1.0, 2 * illumination - 1))))
    return -12.73 + 0.026 * phase_angle + 4e-9 * phase_angle**4


def _deep_sky_sightings(earth, t, minutes, latitude, longitude, dark_sky, local_time):
    """Check every catalog object against the dark part of the night.

    Deep-sky objects sit at fixed coordinates, so rather than asking Skyfield
    about each one separately this does the spherical trigonometry for all of
    them at once: one row per object, one column per time sample.
    """
    if not dark_sky.any():
        return []

    objects = catalog.deep_sky_objects()

    # The catalog is in J2000 coordinates; shift them to tonight's equator
    # and equinox so they line up with tonight's sidereal time.
    midnight = t[len(minutes) // 2]
    stars = Star(
        ra_hours=np.array([o["ra_hours"] for o in objects]),
        dec_degrees=np.array([o["dec_degrees"] for o in objects]),
    )
    ra, dec, _ = earth.at(midnight).observe(stars).radec(epoch=midnight)

    # Hour angle: how far west of the meridian each object is at each sample.
    local_sidereal_hours = t.gast + longitude / 15.0
    hour_angle = np.radians((local_sidereal_hours[None, :] - ra.hours[:, None]) * 15.0)
    declination = dec.radians[:, None]
    phi = math.radians(latitude)

    sin_altitude = (
        math.sin(phi) * np.sin(declination)
        + math.cos(phi) * np.cos(declination) * np.cos(hour_angle)
    )
    altitude = np.degrees(np.arcsin(np.clip(sin_altitude, -1.0, 1.0)))
    azimuth = np.degrees(
        np.arctan2(
            -np.cos(declination) * np.sin(hour_angle),
            np.sin(declination) * math.cos(phi)
            - np.cos(declination) * math.sin(phi) * np.cos(hour_angle),
        )
    ) % 360.0

    usable = dark_sky[None, :] & (altitude >= DEEP_SKY_MIN_ALTITUDE)

    sightings = []
    for i, obj in enumerate(objects):
        viewing = _best_viewing(altitude[i], usable[i])
        if viewing is None:
            continue
        best, first, last = viewing
        sightings.append(
            Sighting(
                id=obj["id"],
                name=obj["name"],
                kind=obj["type"],
                constellation=catalog.constellation_name(obj["constellation"]),
                magnitude=obj["magnitude"],
                best_time=local_time(minutes[best]),
                best_altitude=float(altitude[i, best]),
                best_direction=compass_direction(azimuth[i, best]),
                visible_from=local_time(minutes[first]),
                visible_until=local_time(minutes[last]),
                details={
                    "size_arcmin": obj["size_arcmin"],
                    "surface_brightness": obj["surface_brightness"],
                },
            )
        )
    return sightings
