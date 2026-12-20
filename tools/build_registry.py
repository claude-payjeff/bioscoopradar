"""Build data/cinemas.json: one record for every public cinema in the Netherlands.

Inputs (all in registry/):
  osm_raw.json            from tools/fetch_osm_cinemas.py  (© OpenStreetMap contributors, ODbL)
  cineville_theaters.json Cineville member theatres, used to fill gaps OSM misses
  platforms.json          from tools/detect_platforms.py (which feed/scraper fits each site)
  overrides.json          hand curation: exclusions, renames, feed aliases, additions

Output:
  data/cinemas.json       loaded by the web app
  registry/REVIEW.md      what was excluded, merged and added, for a human to check

Run:  python tools/build_registry.py
"""
import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REG = ROOT / "registry"
OUT = ROOT / "data" / "cinemas.json"
REVIEW = REG / "REVIEW.md"

# Brands whose bare name ("Vue") should get the town appended ("Vue Hilversum").
BRANDS = {
    "pathé": "Pathé", "pathe": "Pathé", "vue": "Vue", "kinepolis": "Kinepolis",
    "luxor": "Luxor", "c-cinema": "C-Cinema", "movie unlimited": "Movie Unlimited",
    "kok cinemaxx": "Kok CinemaxX", "foroxity": "Foroxity",
}
CHAIN_PREFIXES = ("Pathé", "Vue", "Kinepolis")
ADULT_WORDS = ("sex", "erot", "b1 ", "maze ", "pussycat")


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def km_between(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


STOPWORDS = {"film", "filmtheater", "filmhuis", "cinema", "bioscoop", "theater", "theatre", "the", "de", "het", "en", "t", "bios", "service", "podium"}


def name_tokens(name, city=""):
    city_parts = set(slugify(city).split("-"))
    return {t for t in slugify(name).split("-") if len(t) >= 3 and t not in STOPWORDS and t not in city_parts}


def same_name(a, b, city_a="", city_b=""):
    if slugify(a) == slugify(b):
        return True
    return bool(name_tokens(a, city_a) & name_tokens(b, city_b))


def in_nl(point):
    return point["lat"] is not None and 50.6 < point["lat"] < 53.7 and 3.2 < point["lon"] < 7.3


def geocode_address(street, house_number, city):
    """Look an address up in the Dutch government's PDOK Locatieserver."""
    import requests
    q = f"{street} {house_number} {city}".strip()
    r = requests.get("https://api.pdok.nl/bzk/locatieserver/search/v3_1/free",
                     params={"q": q, "fq": "type:adres", "rows": 1, "fl": "centroide_ll"}, timeout=30)
    r.raise_for_status()
    docs = r.json()["response"]["docs"]
    m = re.search(r"POINT\(([-\d.]+) ([-\d.]+)\)", docs[0]["centroide_ll"]) if docs else None
    return {"lat": float(m.group(2)), "lon": float(m.group(1))} if m else None


def exclusion_reason(item):
    tags = item.get("extratags") or {}
    name = (item.get("name") or "").strip()
    lower = f" {name.lower()} "
    if tags.get("cinema") in ("erotic", "adult") or tags.get("shop") == "erotic":
        return "Adult venue"
    if any(w in lower for w in ADULT_WORDS):
        return "Adult venue"
    if tags.get("access") in ("customers", "private"):
        return "Private cinema (hotel, park or attraction customers only)"
    if not name or name.lower() in ("bioscoop", "filmhuis", "?"):
        return "No name"
    return None


def city_of(address):
    for key in ("city", "town", "village", "municipality"):
        if address.get(key):
            return address[key]
    return ""


def from_osm(item):
    tags = item.get("extratags") or {}
    addr = item.get("address") or {}
    city = city_of(addr)
    name = (item.get("name") or "").strip()
    brand = BRANDS.get(name.lower())
    if brand:
        name = f"{brand} {tags.get('branch') or city}"
    elif name.lower().startswith("pathe "):
        name = "Pathé " + name[6:]
    street = " ".join(x for x in (addr.get("road"), addr.get("house_number")) if x)
    return {
        "name": name,
        "city": city,
        "address": street,
        "postcode": (addr.get("postcode") or "").replace(" ", ""),
        "lat": round(float(item["lat"]), 6),
        "lon": round(float(item["lon"]), 6),
        "website": tags.get("website") or tags.get("contact:website") or "",
        "osm": f"{item['osm_type']}/{item['osm_id']}",
        "sources": ["osm"],
    }


def chain_of(name):
    for prefix in CHAIN_PREFIXES:
        if name.startswith(prefix + " ") or name == prefix:
            return prefix
    return None


def main():
    osm = json.loads((REG / "osm_raw.json").read_text(encoding="utf-8"))
    cineville = json.loads((REG / "cineville_theaters.json").read_text(encoding="utf-8"))
    overrides = json.loads((REG / "overrides.json").read_text(encoding="utf-8"))
    platforms_path = REG / "platforms.json"
    platforms = json.loads(platforms_path.read_text(encoding="utf-8")) if platforms_path.exists() else {}

    excluded, merged, added = [], [], []
    cinemas = []

    for item in osm:
        key = f"{item['osm_type']}/{item['osm_id']}"
        reason = overrides["exclude"].get(key) or exclusion_reason(item)
        if reason:
            excluded.append((item.get("name") or "?", city_of(item.get("address") or {}), key, reason))
            continue
        c = from_osm(item)
        c.update(overrides["patch"].get(key, {}))
        cinemas.append(c)

    # Merge Cineville: a shared name word within 2.5 km, or the very same spot (<25 m).
    for t in cineville:
        if overrides["exclude"].get(f"cineville/{t['slug']}"):
            continue  # excluded together with its OpenStreetMap record (e.g. a paused programme)
        point = {"lat": t.get("latitude"), "lon": t.get("longitude")}
        best = None
        if in_nl(point):
            for c in cinemas:
                d = km_between(point, c)
                if d < 0.025 or (same_name(t["name"], c["name"], t.get("city", ""), c["city"]) and d < 2.5):
                    if best is None or d < best[0]:
                        best = (d, c)
        else:
            # Bad coordinates: match on name within the same town, otherwise geocode the address.
            scored = []
            for c in cinemas:
                if slugify(c["city"]) != slugify(t.get("city") or ""):
                    continue
                overlap = len(name_tokens(t["name"], t.get("city", "")) & name_tokens(c["name"], c["city"]))
                score = 100 if slugify(c["name"]) == slugify(t["name"]) else overlap
                if score:
                    scored.append((score, c))
            if scored:
                best = (0.0, max(scored, key=lambda x: x[0])[1])
            if not best:
                point = geocode_address(t.get("street") or "", t.get("houseNumber") or "", t.get("city") or "")
                if not point:
                    print(f"WARNING: no coordinates for Cineville theatre {t['name']}, skipped")
                    continue
                t["latitude"], t["longitude"] = point["lat"], point["lon"]
        patch = overrides.get("cineville_patch", {}).get(t["slug"], {})
        if best:
            c = best[1]
            c["cineville"] = t["slug"]
            c["sources"].append("cineville")
            if not c.get("website") and t.get("website"):
                c["website"] = t["website"]
            c.update(patch)
            merged.append((t["name"], c["name"], f"{best[0] * 1000:.0f} m"))
        else:
            street = " ".join(x for x in (t.get("street"), t.get("houseNumber")) if x)
            c = {
                "name": t["name"],
                "city": t.get("city") or "",
                "address": street,
                "postcode": (t.get("postalCode") or "").replace(" ", ""),
                "lat": round(t["latitude"], 6),
                "lon": round(t["longitude"], 6),
                "website": t.get("website") or "",
                "cineville": t["slug"],
                "sources": ["cineville"],
            }
            c.update(patch)
            cinemas.append(c)
            added.append((c["name"], c["city"], "Cineville"))

    for extra in overrides.get("add", []):
        c = {"sources": ["manual"], **extra}
        cinemas.append(c)
        added.append((c["name"], c.get("city", ""), "manual"))

    # Finalise: ids, chain, data source
    used_ids = set()
    for c in cinemas:
        base = slugify(c["name"])
        city_slug = slugify(c.get("city") or "")
        if city_slug and city_slug not in base:
            base = f"{base}-{city_slug}"
        cid, n = base, 2
        while cid in used_ids:
            cid, n = f"{base}-{n}", n + 1
        used_ids.add(cid)
        c["id"] = cid
        c["chain"] = chain_of(c["name"])
        c["kind"] = "chain" if c["chain"] else ("filmtheater" if c.get("cineville") or re.search(r"film(huis|theater)", c["name"], re.I) else "independent")
        c["source"] = c.get("source") or platforms.get(c["id"]) or platforms.get(c.get("osm", "")) or ({"type": c["chain"].lower().replace("é", "e")} if c["chain"] else None)
        c.setdefault("aliases", [])

    cinemas.sort(key=lambda c: (c["city"].lower(), c["name"].lower()))
    field_order = ["id", "name", "city", "address", "postcode", "lat", "lon", "website", "kind", "chain", "source", "aliases", "osm", "cineville", "sources"]
    cinemas = [{k: c[k] for k in field_order if k in c and c[k] not in (None, "", [])} for c in cinemas]

    alias_ids = [a for c in cinemas for a in c.get("aliases", [])]
    dupes = {a for a in alias_ids if alias_ids.count(a) > 1}
    if dupes:
        raise SystemExit(f"Duplicate aliases: {dupes}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "license": "Cinema locations © OpenStreetMap contributors (ODbL 1.0), supplemented with Cineville's public theatre list.",
        "count": len(cinemas),
        "cinemas": cinemas,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    kinds = {k: sum(1 for c in cinemas if c["kind"] == k) for k in ("chain", "independent", "filmtheater")}
    with_source = sum(1 for c in cinemas if c.get("source"))
    lines = [
        "# Cinema registry review", "",
        f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `tools/build_registry.py`.", "",
        f"**{len(cinemas)} cinemas**: {kinds['chain']} chain, {kinds['independent']} independent, {kinds['filmtheater']} film theatres. "
        f"{with_source} have a known data source (scraper or feed).", "",
        f"## Excluded from OpenStreetMap ({len(excluded)})", "",
        "| Name | Place | OSM | Reason |", "|---|---|---|---|",
        *[f"| {n} | {p} | {k} | {r} |" for n, p, k, r in sorted(excluded, key=lambda x: (x[3], x[0]))], "",
        f"## Added (not in OpenStreetMap) ({len(added)})", "",
        "| Name | Place | From |", "|---|---|---|",
        *[f"| {n} | {p} | {s} |" for n, p, s in sorted(added)], "",
        f"## Cineville theatres matched to OSM ({len(merged)})", "",
        "| Cineville | Registry | Distance |", "|---|---|---|",
        *[f"| {a} | {b} | {d} |" for a, b, d in sorted(merged)], "",
    ]
    REVIEW.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(cinemas)} cinemas to {OUT.relative_to(ROOT)} ({kinds}); excluded {len(excluded)}, added {len(added)}, merged {len(merged)}")


if __name__ == "__main__":
    main()
