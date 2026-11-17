"""Turn what the user typed into a place on Earth.

Place names are looked up with Open-Meteo's free geocoding API, which needs
no key and also reports each place's timezone.  Raw coordinates such as
"42.36, -71.06" are accepted too and skip the name search.
"""

import re
from dataclasses import dataclass

import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 8

# Postal abbreviations, so that "Portland, ME" finds Maine.
US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}

COORDINATES = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*[, ]\s*([+-]?\d+(?:\.\d+)?)\s*$")


class GeocodingError(Exception):
    """The lookup service could not be reached or gave an unusable answer."""


@dataclass
class Place:
    name: str
    latitude: float
    longitude: float
    timezone: str | None


def parse_coordinates(text):
    """Return (latitude, longitude) if `text` is a coordinate pair, else None."""
    match = COORDINATES.match(text)
    if not match:
        return None
    latitude, longitude = float(match.group(1)), float(match.group(2))
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return latitude, longitude


def search(query, limit=5):
    """Find places matching `query`, best match first.

    The API only searches on the place's own name, so "Portland, Oregon" is
    split at the comma: "Portland" is searched and the results are narrowed
    to those whose state or country fits "Oregon".
    """
    name, _, qualifier = (part.strip() for part in query.partition(","))
    if not name:
        return []

    data = _get_json(
        GEOCODING_URL,
        {"name": name, "count": 20 if qualifier else limit, "language": "en", "format": "json"},
    )
    results = data.get("results") or []

    if qualifier:
        narrowed = [r for r in results if _matches_qualifier(r, qualifier)]
        results = narrowed or results

    return [
        Place(
            name=", ".join(
                part for part in (r.get("name"), r.get("admin1"), r.get("country")) if part
            ),
            latitude=r["latitude"],
            longitude=r["longitude"],
            timezone=r.get("timezone"),
        )
        for r in results[:limit]
    ]


def timezone_at(latitude, longitude):
    """The IANA timezone name at a point, or None if it cannot be found."""
    try:
        data = _get_json(
            FORECAST_URL,
            {"latitude": latitude, "longitude": longitude, "timezone": "auto", "forecast_days": 1},
        )
    except GeocodingError:
        return None
    return data.get("timezone")


def _matches_qualifier(result, qualifier):
    """Does the text after the comma fit this result's state or country?

    A two-letter qualifier can be a country code ("AU") or a US state ("ME");
    some, like "CA", are both, and then either reading is accepted.
    """
    country_code = (result.get("country_code") or "").upper()
    admin1 = result.get("admin1") or ""
    if len(qualifier) == 2:
        if qualifier.upper() == country_code:
            return True
        state = US_STATES.get(qualifier.upper())
        return state is not None and country_code == "US" and admin1 == state
    qualifier = qualifier.lower()
    return any(
        (result.get(key) or "").lower().startswith(qualifier)
        for key in ("admin1", "country")
    )


def _get_json(url, params):
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        raise GeocodingError(str(error)) from error
