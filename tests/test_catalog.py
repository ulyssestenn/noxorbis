"""A documented visual target must not depend on a populated magnitude field."""

import json
import sqlite3

import pyongc
import pytest

from noxorbis import catalog
from scripts.build_catalog import CURATED, build_objects


def row(name="NGC0001", **changes):
    result = dict(name=name, type="OCl", ra=1.0, dec=-0.5, const="Car",
                  majax=10, minax=None, bmag=None, vmag=None,
                  sbrightn=None, messier="", commonnames="")
    return {**result, **changes}


def test_curated_unknown_brightness_is_retained_and_never_invented():
    source = row()
    result = build_objects([source], [{"catalog_name": source["name"]}])
    assert len(result) == 1
    assert result[0]["magnitude"] is None
    assert "magnitude_estimate" not in result[0]
    assert build_objects([source], []) == []


def test_documented_targets_bypass_the_brightness_cutoff_without_duplicates():
    source = row(vmag=9, bmag=10)
    curated = [{"catalog_name": source["name"], "magnitude_estimate": 8.5}]
    assert build_objects([source], []) == []
    selected = build_objects([source, source], curated)
    assert len(selected) == 1
    assert selected[0]["magnitude"] == 9  # preserve the original value
    assert selected[0]["magnitude_estimate"] == 8.5
    # Already-bright or Messier entries still appear only once.
    assert len(build_objects([row(vmag=5, messier="1")], curated)) == 1


def test_missing_coordinates_and_duplicate_curated_ids_fail_the_build():
    curated = [{"catalog_name": "NGC0001"}]
    with pytest.raises(ValueError, match="coordinates/type"):
        build_objects([row(dec=None)], curated)
    with pytest.raises(ValueError, match="Duplicate curated"):
        build_objects([row()], curated * 2)


def test_shipped_catalog_is_reproducible_from_the_database_and_documented_selection():
    curated = json.loads(CURATED.read_text())["objects"]
    with sqlite3.connect(pyongc.DBPATH) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM objects WHERE ra IS NOT NULL").fetchall()
    assert build_objects(rows, curated) == catalog.deep_sky_objects()
    assert all(o["observing_source"].startswith("https://") and o["observing_note"] for o in curated)
    by_id = {o["id"]: o for o in catalog.deep_sky_objects()}
    for identifier in ("NGC 4755", "IC 2602"):
        assert by_id[identifier]["magnitude"] is None
        assert by_id[identifier]["magnitude_estimate"] is not None
    assert by_id["M102"]["catalog_name"] == "NGC5866"
    assert "NGC 5866" not in by_id
    assert catalog.coverage()["messier"] == 110
    assert catalog.coverage()["missing_messier"] == []
