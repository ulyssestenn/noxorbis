"""Tests for the light pollution atlas reader, using a made-up tile."""

import gzip
import math

import numpy as np
import pytest
import requests

from noxorbis import lightpollution

N = lightpollution.TILE_POINTS


def encode_tile(values):
    """The inverse of lightpollution.decode_tile, for building test tiles."""
    values = np.asarray(values, dtype=np.int32)
    steps = np.zeros_like(values)
    steps[1:, 0] = np.diff(values[:, 0])
    steps[:, 1:] = np.diff(values, axis=1)
    corner = int(values[0, 0])
    body = steps.astype(np.int8).tobytes()[1:]      # the corner is stored separately
    return bytes([corner // 128, corner % 128]) + body


def ratio_for(value):
    return (5.0 / 195.0) * (math.exp(0.0195 * value) - 1.0)


@pytest.fixture
def sample_tile():
    """A tile that gets brighter towards the north-east."""
    rows, columns = np.mgrid[0:N, 0:N]
    return 20 + rows // 4 + columns // 3


@pytest.fixture
def atlas(tmp_path, monkeypatch, sample_tile):
    """Serve `sample_tile` for every tile request and count the downloads."""
    requested = []

    class Response:
        content = gzip.compress(encode_tile(sample_tile))

        def raise_for_status(self):
            pass

    def fake_get(url, **kwargs):
        requested.append(url)
        return Response()

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(lightpollution, "CACHE_DIR", tmp_path)
    lightpollution._load_tile.cache_clear()
    yield requested
    lightpollution._load_tile.cache_clear()


def test_decode_tile_recovers_the_values(sample_tile):
    decoded = lightpollution.decode_tile(encode_tile(sample_tile))
    assert decoded.shape == (N, N)
    assert decoded[0, 0] == pytest.approx(ratio_for(20))
    assert decoded[599, 599] == pytest.approx(ratio_for(sample_tile[599, 599]))
    assert decoded[123, 456] == pytest.approx(ratio_for(sample_tile[123, 456]))


def test_decode_tile_rejects_the_wrong_size():
    with pytest.raises(ValueError):
        lightpollution.decode_tile(b"\x00" * 100)


@pytest.mark.parametrize(
    "latitude, longitude, expected",
    [
        (42.355, -71.066, (22, 22, 472, 282)),   # Boston
        (-65.0, -180.0, (1, 1, 0, 0)),           # south-west corner of the atlas
        (74.999, 179.999, (72, 28, 599, 599)),   # north-east corner
        (0.0, 0.0, (37, 14, 0, 0)),
        (-33.87, 151.21, (67, 7, 145, 135)),     # Sydney
        (80.0, 0.0, None),                       # north of the atlas
        (-70.0, 0.0, None),                      # south of it
    ],
)
def test_grid_position(latitude, longitude, expected):
    assert lightpollution._grid_position(latitude, longitude) == expected


def test_lookup_reads_the_right_point(atlas, sample_tile):
    found = lightpollution.lookup(42.355, -71.066)
    assert found.ratio == pytest.approx(ratio_for(sample_tile[282, 472]))
    assert "Light Pollution Atlas" in found.source
    assert atlas == [
        "https://djlorenz.github.io/astronomy/binary_tiles/2025/binary_tile_22_22.dat.gz"
    ]


def test_tiles_are_downloaded_only_once(atlas, tmp_path):
    lightpollution.lookup(42.355, -71.066)
    lightpollution.lookup(42.9, -73.5)            # same tile
    lightpollution._load_tile.cache_clear()       # as if the app had restarted
    lightpollution.lookup(41.0, -70.5)            # still the same tile, now from disk
    assert len(atlas) == 1
    assert [p.name for p in tmp_path.iterdir()] == ["2025_22_22.dat.gz"]


def test_lookup_outside_the_atlas(atlas):
    assert lightpollution.lookup(78.2, 15.6) is None
    assert atlas == []


def test_download_failure(tmp_path, monkeypatch):
    def broken_get(url, **kwargs):
        raise requests.ConnectionError("no network")

    monkeypatch.setattr(requests, "get", broken_get)
    monkeypatch.setattr(lightpollution, "CACHE_DIR", tmp_path)
    lightpollution._load_tile.cache_clear()
    with pytest.raises(lightpollution.LightPollutionError):
        lightpollution.lookup(42.355, -71.066)
    assert list(tmp_path.iterdir()) == []


def test_corrupt_download_is_not_kept(tmp_path, monkeypatch):
    class Response:
        content = b"this is not gzip"

        def raise_for_status(self):
            pass

    monkeypatch.setattr(requests, "get", lambda url, **kwargs: Response())
    monkeypatch.setattr(lightpollution, "CACHE_DIR", tmp_path)
    lightpollution._load_tile.cache_clear()
    with pytest.raises(lightpollution.LightPollutionError):
        lightpollution.lookup(42.355, -71.066)
    assert list(tmp_path.iterdir()) == []


def test_brightness_conversions():
    pristine = lightpollution.SkyBrightness(ratio=0.0, source="test")
    assert pristine.magnitude == 22.0
    assert pristine.zone == "0"
    assert pristine.description == "Pristine dark sky"

    # Artificial light equal to natural light: 0.75 mag brighter, zone 4a.
    doubled = lightpollution.SkyBrightness(ratio=1.0, source="test")
    assert doubled.magnitude == pytest.approx(21.25, abs=0.01)
    assert doubled.zone == "4a"

    city = lightpollution.SkyBrightness(ratio=70.0, source="test")
    assert city.magnitude == pytest.approx(17.37, abs=0.01)
    assert city.zone == "7b"
    assert city.description == "City-centre sky"

    for magnitude in (17.5, 19.5, 21.0, 21.8):
        ratio = lightpollution.magnitude_to_ratio(magnitude)
        assert lightpollution.ratio_to_magnitude(ratio) == pytest.approx(magnitude)
    assert lightpollution.magnitude_to_ratio(22.5) == 0.0
