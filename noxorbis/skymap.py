"""A condition-filtered sky at a single instant; no network access here."""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import appearance, catalog, links, ranking, sky

OVERCAST = 0.90
DATA_FILE = Path(__file__).parent / "data" / "stars.json"


@lru_cache(maxsize=1)
def star_catalog():
    with DATA_FILE.open(encoding="utf-8") as source:
        return json.load(source)


def site_view(night, brightness, clouds, label):
    """Small page payload; positions are fetched only for the selected time."""
    return {
        "label": label,
        "latitude": night.latitude,
        "longitude": night.longitude,
        "timezone": night.timezone,
        "sky_ratio": brightness.ratio,
        "brightness": round(brightness.magnitude, 2),
        "source": brightness.source,
        "times": [t.isoformat() for t in night.times],
        "clouds": None if clouds is None else np.round(clouds, 3).tolist(),
    }


def frame(latitude, longitude, moment, equipment, sky_ratio, cloud=None):
    """Only return stars/targets that could be observed under these conditions.

    Background stars are naked-eye landmarks (catalog complete to mag 6).
    Highlighted targets use the selected instrument. Partial cloud means
    potentially visible through gaps; >=90% cover suppresses the sky.
    """
    night = sky.observe_moment(latitude, longitude, moment)
    result = {
        "at": moment.isoformat(), "stars": [], "targets": [], "lines": [],
        "cloud": cloud, "overcast": cloud is not None and cloud >= OVERCAST,
        "daylight": not bool(night.after_dusk[0]),
        "moon_phase": night.moon_phase,
        "moon_illumination": round(night.moon_illumination, 3),
        "moon_altitude": round(float(night.moon_altitude[0]), 1),
        "star_appearance": appearance.describe("", "Star"),
    }
    if result["overcast"] or result["daylight"]:
        return result

    data = star_catalog()
    stars = data["stars"]
    altitude, azimuth = sky.star_positions(
        latitude, longitude, moment, [s[1] for s in stars], [s[2] for s in stars]
    )
    point_stars = sky.Target(
        id="stars", name=None, kind="Star", constellation="",
        magnitude=np.array([s[3] for s in stars]), size_arcmin=None,
        altitude=altitude, azimuth=azimuth, min_altitude=0,
    )
    margin, _ = ranking.detection_margin(night, point_stars, ranking.EQUIPMENT["eye"], sky_ratio)
    visible = (altitude > 0) & (margin >= 0)
    for index in np.flatnonzero(visible):
        hip, _, _, magnitude, name, _ = stars[index]
        about = links.details_link(f"HIP{hip}", name)
        result["stars"].append({
            "id": f"HIP{hip}", "name": name or f"HIP {hip}",
            "kind": "Star", "altitude": round(float(altitude[index]), 3),
            "azimuth": round(float(azimuth[index]), 3), "magnitude": magnitude,
            "margin": round(float(margin[index]), 2), "named": bool(name),
            "about": about["url"], "about_label": about["label"], "about_source": about["source"],
        })
    # A guide line is drawn only when both of its actual stars are visible.
    for a, b, constellation in data["lines"]:
        if visible[a] and visible[b]:
            result["lines"].append([
                f"HIP{stars[a][0]}", f"HIP{stars[b][0]}",
                catalog.constellation_name(constellation),
            ])

    clouds = None if cloud is None else np.array([cloud])
    for sighting in ranking.rank(night, equipment, sky_ratio, clouds).sightings:
        about = links.details_link(sighting.id, sighting.name)
        result["targets"].append({
            "id": sighting.id, "name": sighting.name or sighting.id,
            "kind": sighting.kind, "altitude": round(sighting.best_altitude, 3),
            "azimuth": round(sighting.best_azimuth, 3), "direction": sighting.best_direction,
            "magnitude": sighting.magnitude, "rating": sighting.rating,
            "magnitude_estimate": sighting.details.get("magnitude_estimate"),
            "observing_source": sighting.details.get("observing_source"),
            "observing_source_label": sighting.details.get("observing_source_label"),
            "observing_note": sighting.details.get("observing_note"),
            "score": sighting.score, "about": about["url"],
            "about_label": about["label"], "about_source": about["source"],
            "chart": links.chart_url(sighting, latitude, longitude),
            "appearance": appearance.describe(sighting.id, sighting.kind, equipment.key, sighting.rating),
        })
    return result
