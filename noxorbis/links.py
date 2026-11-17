"""Links that tell the user more about a target than a name can.

Two kinds, both to other sites:

* an encyclopedia page, for what the object is and what it looks like;
* a sky chart drawn for the observer's own place and the recommended time,
  facing the object, for where to look.
"""

import re
from datetime import timezone
from urllib.parse import quote, urlencode

WIKIPEDIA = "https://en.wikipedia.org/wiki/"
STELLARIUM = "https://stellarium-web.org/skysource/"

# How much sky the chart shows, in degrees: wide enough to take in the
# neighbouring constellations, so the object can be placed among them.
CHART_FIELD_OF_VIEW = 60

# Wikipedia titles that don't follow from the catalog name.
WIKIPEDIA_TITLES = {
    "Mercury": "Mercury (planet)",
    "IC 4604": "Rho Ophiuchi cloud complex",
}

# Objects with no Wikipedia page of their own (checked against every object
# in the catalog); these get no "About" link.
NO_WIKIPEDIA_PAGE = {
    "IC 1287", "IC 2581", "NGC 2343", "NGC 2571", "NGC 2669", "NGC 5138", "NGC 6322",
}

# Names the sky chart knows objects by, where it isn't the catalog name.
CHART_NAMES = {
    "ESO056-115": "LMC",
    "Cl399": "Collinder 399",
}


def about_url(target_id, name=None):
    """The Wikipedia page for a target, or None if it doesn't have one.

    Messier objects are filed under "Messier 31" and the rest under their
    catalog number ("NGC 869"); Wikipedia redirects those to the article's
    real title.  Anything else is looked up by its common name.
    """
    if target_id in NO_WIKIPEDIA_PAGE:
        return None
    if target_id in WIKIPEDIA_TITLES:
        title = WIKIPEDIA_TITLES[target_id]
    elif messier := re.fullmatch(r"M(\d+)", target_id):
        title = f"Messier {messier.group(1)}"
    elif re.fullmatch(r"(NGC|IC) \d+", target_id) or not name:
        title = target_id
    else:
        title = name
    return WIKIPEDIA + quote(title.replace(" ", "_"), safe="()_,'")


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
