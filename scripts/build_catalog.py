"""Build noxorbis/data/deepsky.json from the OpenNGC database.

The deep-sky catalog that the app ships with is a small, selected slice of
OpenNGC (https://github.com/mattiaverga/OpenNGC, CC-BY-SA-4.0), which the
`pyongc` package bundles as a SQLite file.  This script only needs to be run
when the selection rules below change:

    pip install -r requirements-dev.txt
    python scripts/build_catalog.py

Selection: Messier entries, eligible objects at MAG_LIMIT or brighter, and
the documented visual targets in amateur_targets.json. The curated list
can admit an object with no OpenNGC magnitude; sourced approximate observing
values remain separate from the original measurement. NGC 5866 is explicitly
identified as M102 following NASA's Messier guide.
"""

import json
import math
import sqlite3
from pathlib import Path

import pyongc

MAG_LIMIT = 7.0
OUTPUT = Path(__file__).resolve().parent.parent / "noxorbis" / "data" / "deepsky.json"
CURATED = OUTPUT.with_name("amateur_targets.json")

# OpenNGC type code -> the label shown to users.
TYPES = {
    "*Ass": "Star group",
    "**": "Double star",
    "OCl": "Open cluster",
    "GCl": "Globular cluster",
    "Cl+N": "Cluster with nebula",
    "G": "Galaxy",
    "GPair": "Galaxy pair",
    "GTrpl": "Galaxy triplet",
    "GGroup": "Galaxy group",
    "PN": "Planetary nebula",
    "HII": "Emission nebula",
    "EmN": "Emission nebula",
    "Neb": "Nebula",
    "RfN": "Reflection nebula",
    "SNR": "Supernova remnant",
    "DrkN": "Dark nebula",
    "Other": "Star group",
}

# Types that are never worth listing when they are not Messier objects.
SKIP_NON_MESSIER = {"*", "**", "Dup", "NonEx", "Nova", "Other", "DrkN"}


def display_id(name, messier):
    """Turn OpenNGC's zero-padded names into the usual designations."""
    if messier:
        return f"M{int(messier)}"
    for prefix in ("NGC", "IC"):
        if name.startswith(prefix):
            return f"{prefix} {name[len(prefix):].lstrip('0')}"
    return name


def build_objects(rows, curated):
    """Select physical OpenNGC rows once, then attach documented overrides."""
    by_name = {entry["catalog_name"]: entry for entry in curated}
    if len(by_name) != len(curated):
        raise ValueError("Duplicate curated OpenNGC identifier")
    seen = set()
    objects = []
    for row in rows:
        if row["name"] in seen:
            continue
        seen.add(row["name"])
        extra = by_name.get(row["name"], {})
        messier = row["messier"] or None
        # V magnitude where OpenNGC has one, otherwise fall back to B.
        mag = row["vmag"] if row["vmag"] is not None else row["bmag"]
        if row["ra"] is None or row["dec"] is None or row["type"] not in TYPES:
            continue
        if not extra:
            if mag is None:
                continue
            if not messier and (row["type"] in SKIP_NON_MESSIER or mag > MAG_LIMIT):
                continue

        common = [n for n in (row["commonnames"] or "").split(",") if n]
        objects.append(
            {
                "id": extra.get("id", display_id(row["name"], messier)),
                "name": extra.get("name", common[0] if common else None),
                "type": TYPES[row["type"]],
                "constellation": row["const"],
                # J2000 coordinates, in the units Skyfield wants.
                "ra_hours": round(math.degrees(row["ra"]) / 15, 5),
                "dec_degrees": round(math.degrees(row["dec"]), 4),
                "magnitude": round(mag, 2) if mag is not None else None,
                # Apparent size in arcminutes (major x minor axis).
                "size_arcmin": [row["majax"], row["minax"]],
                # mag/arcsec^2; OpenNGC only records this for galaxies.
                "surface_brightness": row["sbrightn"],
                **{k: v for k, v in extra.items() if k not in {"id", "name"}},
            }
        )

    selected = {o.get("catalog_name") for o in objects}
    if missing := set(by_name) - selected:
        raise ValueError(f"Curated targets missing usable OpenNGC coordinates/type: {sorted(missing)}")
    if len({o["id"] for o in objects}) != len(objects):
        raise ValueError("Duplicate display identifier")

    def brightness(obj):
        value = obj.get("magnitude_estimate", obj["magnitude"])
        return float("inf") if value is None else value

    objects.sort(key=lambda o: (brightness(o), o["id"]))
    return objects


def main():
    with sqlite3.connect(pyongc.DBPATH) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT name, type, ra, dec, const, majax, minax, bmag, vmag, sbrightn,"
            " messier, commonnames FROM objects WHERE ra IS NOT NULL"
        ).fetchall()
    curated = json.loads(CURATED.read_text(encoding="utf-8"))["objects"]
    objects = build_objects(rows, curated)
    payload = {
        "source": "OpenNGC (https://github.com/mattiaverga/OpenNGC)",
        "license": "CC-BY-SA-4.0",
        "database_date": str(pyongc.DBDATE),
        "selection": f"Messier entries, eligible objects of magnitude <= {MAG_LIMIT}, and documented amateur visual targets from amateur_targets.json",
        "objects": objects,
    }
    OUTPUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {len(objects)} objects to {OUTPUT}")


if __name__ == "__main__":
    main()
