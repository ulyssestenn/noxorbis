"""Find a darker sky within a chosen straight-line radius.

The light pollution atlas covers the whole neighbourhood, so finding dark
sky nearby is a search: look at every atlas point within the chosen distance
and pick out the darkest.  Two things make it less simple than that.

* The darkest places near a coast or a big lake are out on the water.  The
  atlas has no idea what is land, so candidates are checked against
  elevation data: the sea and lakes are perfectly flat, so a candidate at
  exactly the same height as points 3 km to its north and east is taken to
  be water and dropped.  (This also drops the odd salt flat or marsh, which
  is no great loss.)

* Checking every point's elevation would mean thousands of requests.  So the
  circle is cut into sectors (16 compass directions, each split into a near
  and a far half) and only the darkest point of each sector becomes a
  candidate.  That needs one elevation request, and still offers a spread of
  directions in case the darkest sky of all is out to sea.

Among the candidates on land, the site suggested is the nearest one that is
close to the darkest available, so nobody is sent an extra hour down the
road for an improvement too small to notice.
"""

import math
from dataclasses import dataclass

import numpy as np
import requests

from . import lightpollution, net
from .sky import compass_direction

ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
TIMEOUT_SECONDS = 8

EARTH_RADIUS_KM = 6371.0
KM_PER_MILE = 1.609344

SECTORS = 16
RINGS = 2

# A site has to beat home by this much (mag/arcsec^2) to be worth the trip.
MIN_IMPROVEMENT = 0.3
# Sites within this much of the darkest count as equally dark; the nearest wins.
AS_GOOD_AS_DARKEST = 0.15
# How far away the two extra points of the land-or-water check are.
FLATNESS_PROBE_KM = 3.0


class DarkSiteError(Exception):
    """The search could not be completed (atlas or elevation data missing)."""


@dataclass
class DarkSite:
    latitude: float
    longitude: float
    brightness: lightpollution.SkyBrightness
    distance_km: float
    direction: str          # compass point from home

    @property
    def distance_miles(self):
        return self.distance_km / KM_PER_MILE


def find(latitude, longitude, radius_km, home_ratio):
    """The best darker site within `radius_km`, or None if there isn't one.

    `home_ratio` is the light pollution (artificial/natural ratio) at the
    starting point, which a site has to beat.
    """
    try:
        candidates = _sector_candidates(latitude, longitude, radius_km)
    except lightpollution.LightPollutionError as error:
        raise DarkSiteError(str(error)) from error

    home_magnitude = lightpollution.ratio_to_magnitude(home_ratio)
    candidates = [
        c for c in candidates
        if lightpollution.ratio_to_magnitude(c["ratio"]) - home_magnitude >= MIN_IMPROVEMENT
    ]
    if not candidates:
        return None

    on_land = [c for c, land in zip(candidates, _on_land(candidates)) if land]
    if not on_land:
        return None

    darkest = min(c["ratio"] for c in on_land)
    darkest_magnitude = lightpollution.ratio_to_magnitude(darkest)
    nearly_darkest = [
        c for c in on_land
        if darkest_magnitude - lightpollution.ratio_to_magnitude(c["ratio"]) <= AS_GOOD_AS_DARKEST
    ]
    best = min(nearly_darkest, key=lambda c: c["distance"])
    return DarkSite(
        latitude=best["latitude"],
        longitude=best["longitude"],
        brightness=lightpollution.SkyBrightness(
            ratio=best["ratio"], source=f"Light Pollution Atlas {lightpollution.ATLAS_YEAR}"
        ),
        distance_km=best["distance"],
        direction=compass_direction(best["bearing"]),
    )


def _sector_candidates(latitude, longitude, radius_km):
    """The darkest atlas point in each sector of the circle around a place."""
    best = {}   # (sector, ring) -> candidate
    for latitudes, longitudes, ratios in lightpollution.grid_around(latitude, longitude, radius_km):
        lat_grid, lon_grid = np.meshgrid(latitudes, longitudes, indexing="ij")
        distance, bearing = distance_and_bearing(latitude, longitude, lat_grid, lon_grid)
        inside = distance <= radius_km
        sector = (np.floor(bearing / (360.0 / SECTORS)).astype(int)) % SECTORS
        ring = np.minimum(RINGS - 1, (distance / radius_km * RINGS).astype(int))
        cell = np.where(inside, sector * RINGS + ring, -1)

        for cell_id in np.unique(cell[inside]):
            in_cell = np.where(cell == cell_id, ratios, np.inf)
            row, column = np.unravel_index(np.argmin(in_cell), in_cell.shape)
            candidate = {
                "latitude": float(lat_grid[row, column]),
                "longitude": float(lon_grid[row, column]),
                "ratio": float(ratios[row, column]),
                "distance": float(distance[row, column]),
                "bearing": float(bearing[row, column]),
            }
            if cell_id not in best or candidate["ratio"] < best[cell_id]["ratio"]:
                best[cell_id] = candidate
    return list(best.values())


def distance_and_bearing(latitude, longitude, to_latitude, to_longitude):
    """Great-circle distance (km) and initial compass bearing (degrees).

    The destination may be arrays; the results then have the same shape.
    """
    phi1, phi2 = math.radians(latitude), np.radians(to_latitude)
    d_lambda = np.radians(to_longitude - longitude)

    haversine = (
        np.sin((phi2 - phi1) / 2) ** 2
        + math.cos(phi1) * np.cos(phi2) * np.sin(d_lambda / 2) ** 2
    )
    distance = 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(haversine, 0.0, 1.0)))

    bearing = np.degrees(
        np.arctan2(
            np.sin(d_lambda) * np.cos(phi2),
            math.cos(phi1) * np.sin(phi2) - math.sin(phi1) * np.cos(phi2) * np.cos(d_lambda),
        )
    ) % 360.0
    return distance, bearing


def _on_land(candidates):
    """For each candidate, True unless it looks like open water."""
    probe_lat = FLATNESS_PROBE_KM / lightpollution.KM_PER_DEGREE
    latitudes, longitudes = [], []
    for c in candidates:
        probe_lon = probe_lat / max(0.05, math.cos(math.radians(c["latitude"])))
        latitudes += [c["latitude"], c["latitude"] + probe_lat, c["latitude"]]
        longitudes += [c["longitude"], c["longitude"], c["longitude"] + probe_lon]

    heights = elevations(latitudes, longitudes)
    return [
        not (heights[i] == heights[i + 1] == heights[i + 2])
        for i in range(0, len(heights), 3)
    ]


def elevations(latitudes, longitudes):
    """Height above sea level in metres at each point (the sea itself is 0)."""
    params = {
        "latitude": ",".join(f"{value:.4f}" for value in latitudes),
        "longitude": ",".join(f"{value:.4f}" for value in longitudes),
    }
    try:
        heights = net.get(ELEVATION_URL, params, timeout=TIMEOUT_SECONDS).json()["elevation"]
    except (requests.RequestException, ValueError, KeyError) as error:
        raise DarkSiteError(str(error)) from error
    if len(heights) != len(latitudes):
        raise DarkSiteError("The elevation service returned the wrong number of points.")
    return heights
