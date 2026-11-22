"""Verify article links and build an offline lookup table.

Run from the repository root: python scripts/check_object_links.py
Uses Wikipedia's read-only API, follows redirects and rejects missing or
disambiguation pages. A named star's article must contain its HIP number;
a matching name alone is insufficient. Only titles/IDs are saved, no text.
"""

import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from noxorbis import links

API = "https://en.wikipedia.org/w/api.php"
OUTPUT = ROOT / "noxorbis" / "data" / "object_links.json"


def fetch_pages(session, titles):
    """Map requested titles to their final pages, preserving redirect aliases."""
    result = {}
    titles = list(dict.fromkeys(titles))
    for start in range(0, len(titles), 20):
        batch = titles[start:start + 20]
        response = session.get(API, params={
            "action": "query", "format": "json", "formatversion": 2,
            "redirects": 1, "prop": "pageprops|revisions", "rvprop": "content",
            "rvslots": "main", "titles": "|".join(batch), "maxlag": 5,
        }, timeout=30)
        response.raise_for_status()
        payload = response.json()
        if "error" in payload:
            raise RuntimeError(payload["error"])
        query = payload["query"]
        aliases = {a["from"]: a["to"] for key in ("normalized", "redirects") for a in query.get(key, [])}
        pages = {p["title"]: p for p in query["pages"]}
        for title in batch:
            canonical = title
            seen = set()
            while canonical in aliases and canonical not in seen:
                seen.add(canonical)
                canonical = aliases[canonical]
            page = pages.get(canonical)
            result[title] = page if page and not page.get("missing", False) and "disambiguation" not in page.get("pageprops", {}) else None
        if start % 100 == 0:
            print(f"Checked {min(start + 20, len(titles))}/{len(titles)} article titles", flush=True)
    return result


def matches_hip(page, hip):
    if not page:
        return False
    text = page.get("revisions", [{}])[0].get("slots", {}).get("main", {}).get("content", "")
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]+)\]\]", r"\1", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return bool(re.search(rf"\bHIP[\s=_:{{}}\\-]*0*{hip}(?!\d)", text, re.I))


def main():
    objects = json.loads((ROOT / "noxorbis/data/deepsky.json").read_text())["objects"]
    objects += [{"id": name, "name": None} for name in ("Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune")]
    stars = [s for s in json.loads((ROOT / "noxorbis/data/stars.json").read_text())["stars"] if s[4]]
    target_titles = {o["id"]: links.candidate_title(o["id"], o["name"]) for o in objects}
    session = requests.Session()
    session.headers["User-Agent"] = "NoxOrbis/1.0 (https://github.com/ulyssestenn/noxorbis; catalog link verification)"
    pages = fetch_pages(session, [*target_titles.values(), *(s[4] for s in stars)])
    verified, unavailable = {}, []
    for identifier, title in target_titles.items():
        if pages.get(title):
            verified[identifier] = title  # retain valid catalog redirects in existing links
        else:
            unavailable.append(identifier)
    unresolved = []
    for hip, _, _, _, name, _ in stars:
        if matches_hip(pages.get(name), hip):
            verified[f"HIP{hip}"] = pages[name]["title"]
        else:
            unresolved.append((hip, name))
    alternatives = fetch_pages(session, [f"{name} (star)" for _, name in unresolved])
    for hip, name in unresolved:
        page = alternatives.get(f"{name} (star)")
        if matches_hip(page, hip):
            verified[f"HIP{hip}"] = page["title"]
        else:
            unavailable.append(f"HIP{hip}")
    payload = {
        "checked_on": datetime.now(timezone.utc).date().isoformat(),
        "method": "Wikipedia API; missing/disambiguation pages rejected; named-star identity checked against HIP number in article",
        "targets_checked": len(objects), "named_stars_checked": len(stars),
        "wiki_titles": dict(sorted(verified.items())), "unavailable": sorted(unavailable),
    }
    OUTPUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(verified)} verified links; {len(unavailable)} use SIMBAD instead.", flush=True)


if __name__ == "__main__":
    main()
