"""Cloud forecast for a night, from Open-Meteo's free forecast API."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
import requests

from . import net

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 8

# Forecasts further out than this are too unreliable to rank by.
FORECAST_DAYS = 7


class WeatherError(Exception):
    """The forecast service could not be reached or gave an unusable answer."""


@dataclass
class Forecast:
    """Hourly cloud cover around one night."""

    times: list[datetime]        # UTC, one per hour
    cloud_cover: list[float]     # percent of the sky covered, 0 to 100

    def cloud_cover_at(self, moments):
        """Cloud cover (0 to 1) at each of `moments`, interpolated between hours."""
        hours = [t.timestamp() for t in self.times]
        wanted = [m.timestamp() for m in moments]
        return np.interp(wanted, hours, self.cloud_cover) / 100.0


def is_forecastable(night_date, today):
    """Is `night_date` close enough to `today` to have a useful forecast?"""
    return timedelta(0) <= night_date - today <= timedelta(days=FORECAST_DAYS)


def forecast(latitude, longitude, start, end):
    """Hourly cloud cover covering the period from `start` to `end`.

    Both are timezone-aware datetimes.  Times are requested as Unix
    timestamps so that there is nothing to get wrong about timezones or
    daylight saving.
    """
    start_utc, end_utc = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "cloud_cover",
        "start_date": start_utc.date().isoformat(),
        # Data is hourly, so ask one hour past the end to be sure of covering it.
        "end_date": (end_utc + timedelta(hours=1)).date().isoformat(),
        "timeformat": "unixtime",
        "timezone": "GMT",
    }
    try:
        hourly = net.get(FORECAST_URL, params, timeout=TIMEOUT_SECONDS).json()["hourly"]
        times = [datetime.fromtimestamp(t, tz=timezone.utc) for t in hourly["time"]]
        cloud_cover = hourly["cloud_cover"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        raise WeatherError(str(error)) from error

    # Hours beyond the model's reach come back as nulls; drop them.
    known = [(t, c) for t, c in zip(times, cloud_cover) if c is not None]
    if not known or known[0][0] > start_utc or known[-1][0] < end_utc:
        raise WeatherError("The forecast does not cover the whole night.")
    return Forecast(times=[t for t, _ in known], cloud_cover=[float(c) for _, c in known])
