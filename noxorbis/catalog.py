"""The deep-sky objects the app knows about.

The data lives in data/deepsky.json, which scripts/build_catalog.py generates
from OpenNGC.  It is read once, the first time it is needed.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).parent / "data" / "deepsky.json"

# IAU abbreviations -> names.  OpenNGC splits Serpens into its two halves.
CONSTELLATIONS = {
    "And": "Andromeda", "Ant": "Antlia", "Aps": "Apus", "Aqr": "Aquarius",
    "Aql": "Aquila", "Ara": "Ara", "Ari": "Aries", "Aur": "Auriga",
    "Boo": "Boötes", "Cae": "Caelum", "Cam": "Camelopardalis", "Cnc": "Cancer",
    "CVn": "Canes Venatici", "CMa": "Canis Major", "CMi": "Canis Minor",
    "Cap": "Capricornus", "Car": "Carina", "Cas": "Cassiopeia",
    "Cen": "Centaurus", "Cep": "Cepheus", "Cet": "Cetus", "Cha": "Chamaeleon",
    "Cir": "Circinus", "Col": "Columba", "Com": "Coma Berenices",
    "CrA": "Corona Australis", "CrB": "Corona Borealis", "Crv": "Corvus",
    "Crt": "Crater", "Cru": "Crux", "Cyg": "Cygnus", "Del": "Delphinus",
    "Dor": "Dorado", "Dra": "Draco", "Equ": "Equuleus", "Eri": "Eridanus",
    "For": "Fornax", "Gem": "Gemini", "Gru": "Grus", "Her": "Hercules",
    "Hor": "Horologium", "Hya": "Hydra", "Hyi": "Hydrus", "Ind": "Indus",
    "Lac": "Lacerta", "Leo": "Leo", "LMi": "Leo Minor", "Lep": "Lepus",
    "Lib": "Libra", "Lup": "Lupus", "Lyn": "Lynx", "Lyr": "Lyra",
    "Men": "Mensa", "Mic": "Microscopium", "Mon": "Monoceros", "Mus": "Musca",
    "Nor": "Norma", "Oct": "Octans", "Oph": "Ophiuchus", "Ori": "Orion",
    "Pav": "Pavo", "Peg": "Pegasus", "Per": "Perseus", "Phe": "Phoenix",
    "Pic": "Pictor", "Psc": "Pisces", "PsA": "Piscis Austrinus",
    "Pup": "Puppis", "Pyx": "Pyxis", "Ret": "Reticulum", "Sge": "Sagitta",
    "Sgr": "Sagittarius", "Sco": "Scorpius", "Scl": "Sculptor",
    "Sct": "Scutum", "Ser": "Serpens", "Se1": "Serpens", "Se2": "Serpens",
    "Sex": "Sextans", "Tau": "Taurus", "Tel": "Telescopium",
    "Tri": "Triangulum", "TrA": "Triangulum Australe", "Tuc": "Tucana",
    "UMa": "Ursa Major", "UMi": "Ursa Minor", "Vel": "Vela", "Vir": "Virgo",
    "Vol": "Volans", "Vul": "Vulpecula",
}


def constellation_name(abbreviation):
    """Full constellation name, or the abbreviation itself if unknown."""
    return CONSTELLATIONS.get(abbreviation, abbreviation)


@lru_cache(maxsize=1)
def deep_sky_objects():
    """Every deep-sky object in the catalog, brightest first."""
    with open(DATA_FILE, encoding="utf-8") as f:
        return json.load(f)["objects"]


@lru_cache(maxsize=1)
def coverage():
    """Describe the shipped selection, rather than promising a complete sky."""
    objects = deep_sky_objects()
    messier = {o["id"] for o in objects if re.fullmatch(r"M\d+", o["id"])}
    with (DATA_FILE.parent / "stars.json").open(encoding="utf-8") as source:
        star_count = len(json.load(source)["stars"])
    return {
        "deep_sky": len(objects), "messier": len(messier),
        "additional": len(objects) - len(messier), "stars": star_count,
        "curated": sum("observing_source" in o for o in objects),
        "missing_messier": [f"M{i}" for i in range(1, 111) if f"M{i}" not in messier],
    }
