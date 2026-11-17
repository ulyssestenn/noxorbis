"""How bright the night sky is at a place, from David Lorenz's Light
Pollution Atlas (https://djlorenz.github.io/astronomy/lp/).

The atlas models the artificial brightness of the sky straight overhead from
satellite measurements of night-time lights (VIIRS), on a grid of 1/120
degree, between 65 S and 75 N.  It is published as 5 x 5 degree tiles of 600 x
600 points, which this module downloads on demand and keeps on disk, so each
tile is only ever fetched once.

Note on vocabulary: the atlas gives *zenith brightness*, which is not the
Bortle scale, and its author asks that the two not be conflated.  Nothing
here or in the pages should call these numbers Bortle classes.
"""

import gzip
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests

from . import net

ATLAS_YEAR = 2025
TILE_URL = "https://djlorenz.github.io/astronomy/binary_tiles/{year}/binary_tile_{x}_{y}.dat.gz"
TIMEOUT_SECONDS = 15

TILE_DEGREES = 5.0
POINTS_PER_DEGREE = 120
TILE_POINTS = 600            # points along each side of a tile
SOUTH_EDGE = -65.0           # the atlas starts at 65 S ...
TILE_ROWS = 28               # ... and has 28 rows of tiles, ending at 75 N

KM_PER_DEGREE = 111.2        # of latitude

# The brightness of a sky with no artificial light, in mag/arcsec^2.  This is
# the value the atlas itself uses to turn ratios into magnitudes.
NATURAL_SKY = 22.0

CACHE_DIR = Path(
    os.environ.get("NOXORBIS_CACHE", Path(__file__).resolve().parent.parent / ".cache")
) / "lightpollution"

# The atlas's own zones: each whole number is 3x more artificial light than
# the last.  (Upper limit of the artificial/natural ratio, zone name.)
ZONES = [
    (0.01, "0"), (0.06, "1a"), (0.11, "1b"), (0.19, "2a"), (0.33, "2b"),
    (0.58, "3a"), (1.00, "3b"), (1.73, "4a"), (3.00, "4b"), (5.20, "5a"),
    (9.00, "5b"), (15.59, "6a"), (27.00, "6b"), (46.77, "7a"), (math.inf, "7b"),
]


class LightPollutionError(Exception):
    """The atlas could not be downloaded or read."""


@dataclass
class SkyBrightness:
    """Brightness of the moonless night sky overhead at one place."""

    ratio: float           # artificial brightness / natural brightness
    source: str            # where the number came from, for the page

    @property
    def magnitude(self):
        """Total zenith brightness in mag/arcsec^2 (bigger is darker)."""
        return ratio_to_magnitude(self.ratio)

    @property
    def zone(self):
        """The atlas zone ("0" darkest to "7b" brightest) for this ratio."""
        return next(name for limit, name in ZONES if self.ratio < limit)

    @property
    def description(self):
        """A plain-language name for this much light pollution."""
        if self.ratio < 0.11:
            return "Pristine dark sky"
        if self.ratio < 0.58:
            return "Dark rural sky"
        if self.ratio < 1.73:
            return "Rural sky"
        if self.ratio < 5.2:
            return "Outer-suburban sky"
        if self.ratio < 15.59:
            return "Suburban sky"
        if self.ratio < 46.77:
            return "Urban sky"
        return "City-centre sky"


def ratio_to_magnitude(ratio):
    return NATURAL_SKY - 2.5 * math.log10(1.0 + ratio)


def magnitude_to_ratio(magnitude):
    return max(0.0, 10 ** (0.4 * (NATURAL_SKY - magnitude)) - 1.0)


def lookup(latitude, longitude):
    """Sky brightness at a point, or None if the atlas doesn't reach there.

    Raises LightPollutionError if the tile can't be fetched.
    """
    position = _grid_position(latitude, longitude)
    if position is None:
        return None
    tile_x, tile_y, column, row = position
    ratio = float(_load_tile(tile_x, tile_y)[row, column])
    return SkyBrightness(ratio=ratio, source=f"Light Pollution Atlas {ATLAS_YEAR}")


def _grid_position(latitude, longitude):
    """Which tile a point falls in, and which grid point inside that tile.

    Tiles are numbered from 1, eastward from the date line and northward from
    65 S.  Returns (tile_x, tile_y, column, row) with column and row counted
    from 0, or None outside the atlas.
    """
    east_of_date_line = (longitude + 180.0) % 360.0
    north_of_edge = latitude - SOUTH_EDGE
    tile_x = int(east_of_date_line // TILE_DEGREES) + 1
    tile_y = int(north_of_edge // TILE_DEGREES) + 1
    if not 1 <= tile_y <= TILE_ROWS:
        return None
    # Grid points sit at the centres of their cells.
    column = int((east_of_date_line - TILE_DEGREES * (tile_x - 1)) * POINTS_PER_DEGREE)
    row = int((north_of_edge - TILE_DEGREES * (tile_y - 1)) * POINTS_PER_DEGREE)
    return tile_x, tile_y, min(column, TILE_POINTS - 1), min(row, TILE_POINTS - 1)


def grid_around(latitude, longitude, radius_km):
    """The atlas around a point, for searching the neighbourhood.

    Yields (latitudes, longitudes, ratios) for each tile that comes within
    `radius_km` of the point, cropped to the square that just contains the
    circle.  `latitudes` and `longitudes` are 1-D arrays giving the position
    of each row and column of the 2-D `ratios` array.
    """
    reach_lat = radius_km / KM_PER_DEGREE
    reach_lon = min(180.0, reach_lat / max(0.05, math.cos(math.radians(latitude))))
    offsets = (np.arange(TILE_POINTS) + 0.5) / POINTS_PER_DEGREE

    south = max(1, int((latitude - reach_lat - SOUTH_EDGE) // TILE_DEGREES) + 1)
    north = min(TILE_ROWS, int((latitude + reach_lat - SOUTH_EDGE) // TILE_DEGREES) + 1)
    west = math.floor((longitude - reach_lon + 180.0) / TILE_DEGREES)
    east = math.floor((longitude + reach_lon + 180.0) / TILE_DEGREES)
    tiles_around_the_world = int(360 / TILE_DEGREES)

    for tile_y in range(south, north + 1):
        latitudes = SOUTH_EDGE + TILE_DEGREES * (tile_y - 1) + offsets
        rows = np.abs(latitudes - latitude) <= reach_lat
        for step in range(west, min(east, west + tiles_around_the_world - 1) + 1):
            tile_x = step % tiles_around_the_world + 1
            longitudes = -180.0 + TILE_DEGREES * (tile_x - 1) + offsets
            # Difference in longitude the short way round the globe.
            apart = (longitudes - longitude + 180.0) % 360.0 - 180.0
            columns = np.abs(apart) <= reach_lon
            if rows.any() and columns.any():
                ratios = _load_tile(tile_x, tile_y)
                yield latitudes[rows], longitudes[columns], ratios[rows][:, columns]


@lru_cache(maxsize=16)
def _load_tile(tile_x, tile_y):
    """One tile as a 600 x 600 array of artificial/natural brightness ratios.

    Row 0 is the southern edge, column 0 the western edge.
    """
    path = CACHE_DIR / f"{ATLAS_YEAR}_{tile_x}_{tile_y}.dat.gz"
    if not path.exists():
        url = TILE_URL.format(year=ATLAS_YEAR, x=tile_x, y=tile_y)
        try:
            response = net.get(url, timeout=TIMEOUT_SECONDS)
        except requests.RequestException as error:
            raise LightPollutionError(str(error)) from error
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)

    try:
        return decode_tile(gzip.decompress(path.read_bytes()))
    except (OSError, EOFError, ValueError) as error:
        path.unlink(missing_ok=True)  # don't keep a corrupt download
        raise LightPollutionError(f"Unreadable atlas tile: {error}") from error


def decode_tile(raw):
    """Unpack the atlas's tile format into brightness ratios.

    To make the tiles compress well they store differences, one signed byte
    each.  The south-west corner holds an actual value (in two bytes); the
    rest of the first column holds the change from the point to the south;
    every other point holds the change from the point to its west.  Summing
    up the first column and then along each row recovers the values, which
    are on a logarithmic scale that the last line undoes.
    """
    data = np.frombuffer(raw, dtype=np.int8).astype(np.int32)
    if data.size != TILE_POINTS * TILE_POINTS + 1:
        raise ValueError(f"expected {TILE_POINTS * TILE_POINTS + 1} bytes, got {data.size}")
    corner = 128 * data[0] + data[1]
    steps = data[1:].reshape(TILE_POINTS, TILE_POINTS).copy()
    steps[0, 0] = corner
    steps[:, 0] = np.cumsum(steps[:, 0])
    values = np.cumsum(steps, axis=1)
    return (5.0 / 195.0) * (np.exp(0.0195 * values) - 1.0)
