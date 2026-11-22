"""Tests for the links to Wikipedia and to the sky chart."""

from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pytest

from noxorbis import catalog, links


@pytest.mark.parametrize(
    "target_id, name, expected",
    [
        ("M31", "Andromeda Galaxy", "https://en.wikipedia.org/wiki/Messier_31"),
        ("M45", "Pleiades", "https://en.wikipedia.org/wiki/Messier_45"),
        ("NGC 869", "h Persei Cluster", "https://en.wikipedia.org/wiki/NGC_869"),
        ("IC 2391", "omi Vel Cluster", "https://en.wikipedia.org/wiki/IC_2391"),
        ("NGC 2232", None, "https://en.wikipedia.org/wiki/NGC_2232"),
        ("Jupiter", None, "https://en.wikipedia.org/wiki/Jupiter"),
        ("Moon", None, "https://en.wikipedia.org/wiki/Moon"),
        # Plain "Mercury" is a disambiguation page.
        ("Mercury", None, "https://en.wikipedia.org/wiki/Mercury_(planet)"),
        # Filed under the nebula's own name, not its catalog number.
        ("IC 4604", "rho Oph Nebula", "https://en.wikipedia.org/wiki/Rho_Ophiuchi_cloud_complex"),
        # Objects from neither catalog go by their common name.
        ("ESO056-115", "Large Magellanic Cloud", "https://en.wikipedia.org/wiki/Large_Magellanic_Cloud"),
        ("Cl399", "Brocchi's Cluster", "https://en.wikipedia.org/wiki/Brocchi's_Cluster"),
    ],
)
def test_about_url(target_id, name, expected):
    assert links.about_url(target_id, name) == expected


def test_objects_without_a_page_get_no_link():
    assert links.about_url("NGC 5138", None) is None
    assert links.about_url("IC 1287", None) is None


def test_missing_wikipedia_articles_get_labeled_catalog_records():
    link = links.details_link("NGC 5138")
    assert link["source"] == "SIMBAD" and link["label"] == "Catalog record"
    assert parse_qs(urlparse(link["url"]).query)["Ident"] == ["NGC 5138"]


def test_named_stars_use_audited_articles_and_unverified_stars_use_hip_records():
    assert links.details_link("HIP11767", "Polaris")["url"] == "https://en.wikipedia.org/wiki/Polaris"
    assert links.details_link("HIP28360", "Menkalinan")["url"] == "https://en.wikipedia.org/wiki/Beta_Aurigae"
    link = links.details_link("HIP5336", "Marfak")
    assert link["source"] == "SIMBAD"
    assert parse_qs(urlparse(link["url"]).query)["Ident"] == ["HIP 5336"]
    assert links.details_link("HIP999999")["source"] == "SIMBAD"


def test_the_link_audit_covers_every_catalog_target_and_named_star():
    from noxorbis.skymap import star_catalog
    audited = links.verified_links()
    checked = set(audited["wiki_titles"]) | set(audited["unavailable"])
    assert {o["id"] for o in catalog.deep_sky_objects()} <= checked
    assert {f"HIP{s[0]}" for s in star_catalog()["stars"] if s[4]} <= checked
    for obj in catalog.deep_sky_objects():
        assert links.details_link(obj["id"], obj["name"])["url"].startswith("https://")


def test_exceptions_refer_to_real_catalog_objects():
    known = {obj["id"] for obj in catalog.deep_sky_objects()}
    assert links.NO_WIKIPEDIA_PAGE <= known
    assert set(links.CHART_NAMES) <= known


def test_every_catalog_object_gets_a_well_formed_link_or_none():
    for obj in catalog.deep_sky_objects():
        url = links.about_url(obj["id"], obj["name"])
        if url is None:
            assert obj["id"] in links.NO_WIKIPEDIA_PAGE
        else:
            assert url.startswith("https://en.wikipedia.org/wiki/")
            assert " " not in url


def sighting(target_id="M31", azimuth=274.8, altitude=72.67):
    return SimpleNamespace(
        id=target_id,
        best_time=datetime(2026, 1, 15, 18, 20, tzinfo=ZoneInfo("America/New_York")),
        best_azimuth=azimuth,
        best_altitude=altitude,
    )


def test_area_map_opens_the_pin_for_exploring_in_google_maps():
    url = urlparse(links.area_map_url(-33.8688, 151.2093))
    assert url.netloc == "www.google.com" and url.path == "/maps/search/"
    assert parse_qs(url.query) == {"api": ["1"], "query": ["-33.8688,151.2093"]}


def test_chart_url_is_set_to_the_place_time_and_direction():
    url = urlparse(links.chart_url(sighting(), 42.3601, -71.0589))
    assert url.netloc == "stellarium-web.org"
    assert url.path == "/skysource/M31"
    query = {key: values[0] for key, values in parse_qs(url.query).items()}
    assert query == {
        "fov": "60",
        "date": "2026-01-15T23:20:00Z",     # 6:20 PM in Boston, in UTC
        "lat": "42.3601",
        "lng": "-71.0589",
        "elev": "0",
        "az": "274.8",
        "alt": "72.7",
    }


def test_chart_url_escapes_names_and_translates_odd_ones():
    assert "/skysource/NGC%20869?" in links.chart_url(sighting("NGC 869"), 0, 0)
    assert "/skysource/LMC?" in links.chart_url(sighting("ESO056-115"), 0, 0)
