"""Rebuild the small chart catalog from a pinned D3-Celestial revision.

Run: python scripts/build_stars.py
The app uses only the bundled output and never downloads star data at runtime.
"""
import json
import math
from pathlib import Path

import requests

REVISION = "7e720a3de062059d4c5400a379146a601d9010e0"
BASE = f"https://raw.githubusercontent.com/ofrohn/d3-celestial/{REVISION}/"
OUTPUT = Path(__file__).resolve().parent.parent / "noxorbis" / "data" / "stars.json"


def download(path):
    response = requests.get(BASE + path, timeout=30)
    response.raise_for_status()
    return response.json()


def main():
    stars = download("data/stars.6.json")["features"]
    names = download("data/starnames.json")
    lines = download("data/constellations.lines.json")["features"]
    output = {
        "stars": [
            [s["id"], s["geometry"]["coordinates"][0] / 15,
             s["geometry"]["coordinates"][1], s["properties"]["mag"],
             names.get(str(s["id"]), {}).get("name", ""),
             float(s["properties"].get("bv") or 0)]
            for s in stars
        ],
        "lines": [],
    }

    def nearest(coordinate):
        ra, dec = coordinate
        def distance(star):
            lon, lat = star["geometry"]["coordinates"]
            dra = ((lon - ra + 540) % 360 - 180) * math.cos(math.radians(dec))
            return dra * dra + (lat - dec) ** 2
        index = min(range(len(stars)), key=lambda i: distance(stars[i]))
        return index if distance(stars[index]) < 0.00001 else None

    for constellation in lines:
        for line in constellation["geometry"]["coordinates"]:
            indices = [nearest(point) for point in line]
            for a, b in zip(indices, indices[1:]):
                if a is not None and b is not None:
                    output["lines"].append([a, b, constellation["id"]])
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {len(stars)} stars and {len(output['lines'])} guide segments to {OUTPUT}")


if __name__ == "__main__":
    main()
