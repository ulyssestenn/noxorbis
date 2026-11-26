"""Links that tell the user more about a target than a name can.

Links to other sites:

* an encyclopedia page, for what the object is and what it looks like;
* a SIMBAD record when a Wikipedia article could not be verified;
* a sky chart drawn for the observer's own place and the recommended time,
  facing the object, for where to look.
"""

import re
import json
from datetime import timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlencode

WIKIPEDIA = "https://en.wikipedia.org/wiki/"
STELLARIUM = "https://stellarium-web.org/skysource/"
SIMBAD = "https://simbad.cfa.harvard.edu/simbad/sim-id?"
VERIFIED_FILE = Path(__file__).parent / "data" / "object_links.json"

# How much sky the chart shows, in degrees: wide enough to take in the
# neighbouring constellations, so the object can be placed among them.
CHART_FIELD_OF_VIEW = 60

# Wikipedia titles that don't follow from the catalog name.
WIKIPEDIA_TITLES = {
    "Mercury": "Mercury (planet)",
    "IC 4604": "Rho Ophiuchi cloud complex",
}

# Objects with no Wikipedia page of their own (checked against every object
# in the catalog); these use a clearly labeled SIMBAD record instead.
NO_WIKIPEDIA_PAGE = {
    "IC 1287", "IC 2581", "NGC 2343", "NGC 2571", "NGC 2669", "NGC 5138", "NGC 6322",
}

# Names the sky chart knows objects by, where it isn't the catalog name.
CHART_NAMES = {
    "ESO056-115": "LMC",
    "Cl399": "Collinder 399",
}


def candidate_title(target_id, name=None):
    """A Wikipedia title to verify, independent of the last audit's results."""
    if target_id in WIKIPEDIA_TITLES:
        return WIKIPEDIA_TITLES[target_id]
    if messier := re.fullmatch(r"M(\d+)", target_id):
        return f"Messier {messier.group(1)}"
    if re.fullmatch(r"(NGC|IC) \d+", target_id) or not name:
        return target_id
    return name


@lru_cache(maxsize=1)
def verified_links():
    if not VERIFIED_FILE.exists():
        return {}
    with VERIFIED_FILE.open(encoding="utf-8") as source:
        return json.load(source)


def about_url(target_id, name=None):
    """The Wikipedia page for a target, or None if it doesn't have one.

    Messier objects are filed under "Messier 31" and the rest under their
    catalog number ("NGC 869"); Wikipedia redirects those to the article's
    real title.  Anything else is looked up by its common name.
    """
    audited = verified_links()
    title = audited.get("wiki_titles", {}).get(target_id)
    if title:
        return WIKIPEDIA + quote(title.replace(" ", "_"), safe="()_,'")
    if target_id in audited.get("unavailable", []) or re.fullmatch(r"HIP\d+", target_id):
        return None
    if target_id in NO_WIKIPEDIA_PAGE:
        return None
    title = candidate_title(target_id, name)
    return WIKIPEDIA + quote(title.replace(" ", "_"), safe="()_,'")


def details_link(target_id, name=None):
    """A verified article where possible, otherwise an explicit catalog link."""
    if wikipedia := about_url(target_id, name):
        return {"url": wikipedia, "label": "About", "source": "Wikipedia"}
    identifier = re.sub(r"^HIP(\d+)$", r"HIP \1", target_id)
    return {
        "url": SIMBAD + urlencode({"Ident": identifier}),
        "label": "Catalog record", "source": "SIMBAD",
    }


def area_map_url(latitude, longitude):
    """Explore the darker area in Google Maps; directions are available there."""
    return "https://www.google.com/maps/search/?" + urlencode({
        "api": 1, "query": f"{latitude:.4f},{longitude:.4f}",
    })


def light_pollution_map_url(latitude, longitude):
    """Open regional sky-brightness zones, centered on this location."""
    return "https://www.lightpollutionmap.info/#" + urlencode({
        "zoom": 8, "lat": f"{latitude:.4f}", "lon": f"{longitude:.4f}",
    })


def chart_url(sighting, latitude, longitude):
    """A Stellarium Web chart of the sky at the recommended moment.

    The chart is set to the observer's position and the sighting's best
    time, and turned to face the target's direction and height, so that it
    shows what is in front of the observer even if the chart doesn't
    recognise the target's name.
    """
    name = CHART_NAMES.get(sighting.id, sighting.id)
    when = sighting.best_time.astimezone(timezone.utc)
    query = {
        "fov": CHART_FIELD_OF_VIEW,
        "date": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lat": f"{latitude:.4f}",
        "lng": f"{longitude:.4f}",
        "elev": 0,
        "az": f"{sighting.best_azimuth:.1f}",
        "alt": f"{sighting.best_altitude:.1f}",
    }
    return STELLARIUM + quote(name) + "?" + urlencode(query)
