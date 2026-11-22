"""Where everything is in the sky on a given night.

Everything here is pure geometry: give `observe_night` a place and a date
and it answers from the bundled ephemeris and catalog, without touching the
network.  Deciding which of the objects are actually worth looking at is the
job of ranking.py.

How it works
------------
The night belonging to a calendar date runs from that date's evening to the
next morning, so the calculation samples 24 elapsed hours starting at local
noon in STEP_MINUTES steps. For each sample it works out the altitude
of the Sun (which says how dark the sky is), the position of the Moon (which
says how much moonlight there is and where), and the altitude and azimuth of
every candidate object.  An object is kept as a target if it is at least a
minimum altitude above the horizon at some moment after the end of civil
twilight (Sun 6 degrees down), the earliest that anything but the Moon and
Venus can be picked out.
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

# How high an object has to climb to be worth trying for.  Planets get a
# lower bar because Mercury and Venus only ever appear low in the twilight.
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
class Target:
    """One object that is above the horizon at some point in the night."""

    id: str                      # "M31", "Jupiter"
    name: str | None             # common name, if it has one: "Andromeda Galaxy"
    kind: str                    # "Planet", "Galaxy", "Open cluster", ...
    constellation: str
    magnitude: float | None
    size_arcmin: tuple | None    # apparent (major, minor) size; None for points
    altitude: np.ndarray         # degrees, one value per time sample
    azimuth: np.ndarray          # degrees east of north, one per time sample
    min_altitude: float          # lowest altitude at which it is worth trying
    details: dict = field(default_factory=dict)


@dataclass
class Night:
    """The geometry of one night at one place."""

    date: Date
    latitude: float
    longitude: float
    timezone: str
    times: list[datetime]        # local time of each sample; 24 elapsed hours
    sun_altitude: np.ndarray     # degrees, one per sample
    moon_altitude: np.ndarray
    moon_azimuth: np.ndarray
    moon_phase: str
    moon_illumination: float     # 0 to 1
    sunset: datetime | None
    sunrise: datetime | None
    dark_from: datetime | None   # start and end of the darkest part of the night
    dark_until: datetime | None
    darkness: str | None         # "astronomical", "nautical", "civil" or None
    targets: list[Target]
    moon_phase_angle: float | None = None   # 0=new, 90=first quarter, 180=full

    @property
    def after_dusk(self):
        """Which samples fall after civil dusk and before civil dawn."""
        return self.sun_altitude < CIVIL


def compass_direction(azimuth_degrees):
    """Convert an azimuth (0 = north, 90 = east) to a 16-point compass name."""
    return COMPASS_POINTS[round(azimuth_degrees / 22.5) % 16]


def observe_night(latitude, longitude, date, tz_name="UTC"):
    """Calculate where everything is on the night that begins on `date`.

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
        # Advance in UTC so the timestamps still match the ephemeris on
        # nights when the local clock moves forward or back.
        return (start_utc + timedelta(minutes=round(float(offset_minutes)))).astimezone(tz)

    earth = _eph["earth"]
    observer = earth + wgs84.latlon(latitude, longitude)
    observed_from_here = observer.at(t)

    sun_altitude = observed_from_here.observe(_eph["sun"]).apparent().altaz()[0].degrees

    sunset = _crossing(minutes, sun_altitude, SUN_HORIZON, going_down=True)
    sunrise = _crossing(minutes, sun_altitude, SUN_HORIZON, going_down=False)

    # Name the darkest kind of night this date has to offer, and when it is.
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

    after_dusk = sun_altitude < CIVIL

    # The Moon's phase barely changes over a night; take it at local midnight.
    midnight = t[len(minutes) // 2]
    phase_angle = almanac.moon_phase(_eph, midnight).degrees
    moon_phase = MOON_PHASES[round(phase_angle / 45) % 8]
    moon_illumination = float(almanac.fraction_illuminated(_eph, "moon", midnight))
    moon_alt, moon_az, _ = observed_from_here.observe(_eph["moon"]).apparent().altaz()

    targets = []
    if after_dusk.any():
        targets += _solar_system_targets(
            observer, t, after_dusk, moon_phase, moon_illumination
        )
        targets += _deep_sky_targets(earth, t, latitude, longitude, after_dusk)

    return Night(
        date=date,
        latitude=latitude,
        longitude=longitude,
        timezone=tz_name,
        times=[local_time(m) for m in minutes],
        sun_altitude=sun_altitude,
        moon_altitude=moon_alt.degrees,
        moon_azimuth=moon_az.degrees,
        moon_phase=moon_phase,
        moon_illumination=moon_illumination,
        sunset=local_time(sunset) if sunset is not None else None,
        sunrise=local_time(sunrise) if sunrise is not None else None,
        dark_from=local_time(dark_from) if dark_from is not None else None,
        dark_until=local_time(dark_until) if dark_until is not None else None,
        darkness=darkness,
        targets=targets,
        moon_phase_angle=float(phase_angle),
    )


def observe_moment(latitude, longitude, moment):
    """One instantaneous sky, using the same targets as the nightly list."""
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Coordinates are out of range.")
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("The time must include a timezone.")
    if not EARLIEST_DATE <= moment.date() <= LATEST_DATE + timedelta(days=1):
        raise ValueError("The time is outside the supported date range.")
    t = _ts.from_datetimes([moment])
    earth = _eph["earth"]
    observer = earth + wgs84.latlon(latitude, longitude)
    here = observer.at(t)
    sun_alt = here.observe(_eph["sun"]).apparent().altaz()[0].degrees
    moon_alt, moon_az, _ = here.observe(_eph["moon"]).apparent().altaz()
    phase_angle = float(almanac.moon_phase(_eph, t[0]).degrees)
    phase = MOON_PHASES[round(phase_angle / 45) % 8]
    illumination = float(almanac.fraction_illuminated(_eph, "moon", t[0]))
    after_dusk = sun_alt < CIVIL
    targets = []
    if after_dusk.any():
        targets = _solar_system_targets(observer, t, after_dusk, phase, illumination)
        targets += _deep_sky_targets(earth, t, latitude, longitude, after_dusk)
    return Night(
        date=moment.date(), latitude=latitude, longitude=longitude, timezone="UTC",
        times=[moment], sun_altitude=sun_alt, moon_altitude=moon_alt.degrees,
        moon_azimuth=moon_az.degrees, moon_phase=phase, moon_illumination=illumination,
        sunset=None, sunrise=None, dark_from=None, dark_until=None,
        darkness="civil" if after_dusk.any() else None, targets=targets,
        moon_phase_angle=phase_angle,
    )


def star_positions(latitude, longitude, moment, ra_hours, dec_degrees):
    """Apparent topocentric positions of a J2000 star catalog at one instant."""
    observer = _eph["earth"] + wgs84.latlon(latitude, longitude)
    stars = Star(ra_hours=np.asarray(ra_hours), dec_degrees=np.asarray(dec_degrees))
    position = observer.at(_ts.from_datetime(moment)).observe(stars).apparent()
    alt, az, _ = position.altaz()
    return alt.degrees, az.degrees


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


def _solar_system_targets(observer, t, after_dusk, moon_phase, moon_illumination):
    targets = []
    for name, key in [("Moon", "moon")] + PLANETS:
        alt, az, _ = observer.at(t).observe(_eph[key]).apparent().altaz()
        up = after_dusk & (alt.degrees >= PLANET_MIN_ALTITUDE)
        if not up.any():
            continue

        # Magnitude and constellation hardly change in a night; take them
        # from the moment the object is highest.
        highest = int(np.argmax(np.where(up, alt.degrees, -np.inf)))
        position = observer.at(t[highest]).observe(_eph[key])
        if name == "Moon":
            kind = "Moon"
            magnitude = _moon_magnitude(moon_illumination)
            details = {"phase": moon_phase, "illumination": moon_illumination}
        else:
            kind = "Planet"
            magnitude = float(planetary_magnitude(position))
            if math.isnan(magnitude):
                magnitude = None
            details = {}

        targets.append(
            Target(
                id=name,
                name=None,
                kind=kind,
                constellation=catalog.constellation_name(_constellation_at(position)),
                magnitude=round(magnitude, 1) if magnitude is not None else None,
                size_arcmin=None,
                altitude=alt.degrees,
                azimuth=az.degrees,
                min_altitude=PLANET_MIN_ALTITUDE,
                details=details,
            )
        )
    return targets


def _moon_magnitude(illumination):
    """Rough apparent magnitude of the Moon from its illuminated fraction.

    Uses the standard empirical fit in the phase angle (0 degrees = full).
    """
    phase_angle = math.degrees(math.acos(max(-1.0, min(1.0, 2 * illumination - 1))))
    return -12.73 + 0.026 * phase_angle + 4e-9 * phase_angle**4


def _deep_sky_targets(earth, t, latitude, longitude, after_dusk):
    """Find the catalog objects that are up at some point in the night.

    Deep-sky objects sit at fixed coordinates, so rather than asking Skyfield
    about each one separately this does the spherical trigonometry for all of
    them at once: one row per object, one column per time sample.
    """
    objects = catalog.deep_sky_objects()

    # The catalog is in J2000 coordinates; shift them to tonight's equator
    # and equinox so they line up with tonight's sidereal time.
    midnight = t[len(t) // 2]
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

    up = after_dusk[None, :] & (altitude >= DEEP_SKY_MIN_ALTITUDE)

    targets = []
    for i, obj in enumerate(objects):
        if not up[i].any():
            continue
        major, minor = obj["size_arcmin"]
        targets.append(
            Target(
                id=obj["id"],
                name=obj["name"],
                kind=obj["type"],
                constellation=catalog.constellation_name(obj["constellation"]),
                magnitude=obj["magnitude"],
                # Where only one dimension is catalogued, treat it as round.
                size_arcmin=(major, minor or major) if major else None,
                altitude=altitude[i],
                azimuth=azimuth[i],
                min_altitude=DEEP_SKY_MIN_ALTITUDE,
                details={k: obj[k] for k in (
                    "magnitude_estimate", "observing_source", "observing_source_label", "observing_note"
                ) if k in obj},
            )
        )
    return targets
