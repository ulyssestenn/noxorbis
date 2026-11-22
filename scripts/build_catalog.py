"""Build noxorbis/data/deepsky.json from the OpenNGC database.

The deep-sky catalog that the app ships with is a small, rule-selected slice of
OpenNGC (https://github.com/mattiaverga/OpenNGC, CC-BY-SA-4.0), which the
`pyongc` package bundles as a SQLite file.  This script only needs to be run
when the selection rules below change:

    pip install -r requirements-dev.txt
    python scripts/build_catalog.py

Selection: Messier entries available in OpenNGC, plus any other cluster, nebula or galaxy
whose catalogued magnitude is MAG_LIMIT or brighter (this is what brings in
the southern showpieces that Messier could never see from Paris).
The bundled database does not mark NGC 5866 as M102; at magnitude 9.89 it
also fails the non-Messier cutoff, so the resulting list has 109 Messier entries.
"""

import json
import math
import sqlite3
from pathlib import Path

import pyongc

MAG_LIMIT = 7.0
OUTPUT = Path(__file__).resolve().parent.parent / "noxorbis" / "data" / "deepsky.json"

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


def main():
    con = sqlite3.connect(pyongc.DBPATH)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT name, type, ra, dec, const, majax, minax, bmag, vmag, sbrightn,"
        " messier, commonnames FROM objects WHERE ra IS NOT NULL"
    ).fetchall()

    objects = []
    for row in rows:
        messier = row["messier"] or None
        # V magnitude where OpenNGC has one, otherwise fall back to B.
        mag = row["vmag"] if row["vmag"] is not None else row["bmag"]
        if mag is None or row["type"] not in TYPES:
            continue
        if not messier:
            if row["type"] in SKIP_NON_MESSIER or mag > MAG_LIMIT:
                continue

        common = [n for n in (row["commonnames"] or "").split(",") if n]
        objects.append(
            {
                "id": display_id(row["name"], messier),
                "name": common[0] if common else None,
                "type": TYPES[row["type"]],
                "constellation": row["const"],
                # J2000 coordinates, in the units Skyfield wants.
                "ra_hours": round(math.degrees(row["ra"]) / 15, 5),
                "dec_degrees": round(math.degrees(row["dec"]), 4),
                "magnitude": round(mag, 2),
                # Apparent size in arcminutes (major x minor axis).
                "size_arcmin": [row["majax"], row["minax"]],
                # mag/arcsec^2; OpenNGC only records this for galaxies.
                "surface_brightness": row["sbrightn"],
            }
        )

    objects.sort(key=lambda o: (o["magnitude"], o["id"]))
    payload = {
        "source": "OpenNGC (https://github.com/mattiaverga/OpenNGC)",
        "license": "CC-BY-SA-4.0",
        "database_date": str(pyongc.DBDATE),
        "selection": f"Messier entries available in OpenNGC plus other objects of magnitude <= {MAG_LIMIT}",
        "objects": objects,
    }
    OUTPUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {len(objects)} objects to {OUTPUT}")


if __name__ == "__main__":
    main()
