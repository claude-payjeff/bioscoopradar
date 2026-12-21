"""Run every source, merge, and write data/schedule.json + data/status.json.

    python -m scraper.run                 # all sources
    python -m scraper.run --only vue      # one source (for testing)

Merging rules
- Cinemas: each source's cinemas are matched to data/cinemas.json (feed alias,
  then GPS distance within the same chain, then town name within the chain).
- Films: recognised across sources by their (original) title; metadata from
  earlier sources wins.
- A cinema gets its screenings from exactly one source: the first in SOURCES
  that covers it.
- If a direct source fails completely, the previous run's screenings for its
  cinemas are carried over (still-future ones only), so one blocked request
  does not empty half the country.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from .adapters import ccinema, cinemagouda, cineville, indie, jsonld, kinepolis, luxor, pathe, pauly, rsb, tricket, vista, vue
from .common import TZ, SourceResult, haversine_km, slugify, title_keys, window

ROOT = Path(__file__).resolve().parent.parent
CINEMAS = ROOT / "data" / "cinemas.json"
OUT = ROOT / "data" / "schedule.json"
STATUS = ROOT / "data" / "status.json"

# Priority order: earlier sources win a cinema.
SOURCES = {"vue": vue.fetch, "pathe": pathe.fetch, "cineville": cineville.fetch, "kinepolis": kinepolis.fetch,
           "rsb": rsb.fetch,
           "luxor": luxor.fetch, "ccinema": ccinema.fetch, "jsonld": jsonld.fetch,
           "tricket": tricket.fetch, "pauly": pauly.fetch,
           "vista": vista.fetch, "cinemagouda": cinemagouda.fetch,
           "indie": indie.fetch}
DIRECT = {"vue", "pathe", "cineville", "kinepolis", "rsb", "luxor", "ccinema", "jsonld", "tricket", "pauly", "vista", "cinemagouda", "indie"}
# Sources left out of every run (unless named with --only), with the reason.
PAUSED = {"kinepolis": "Kinepolis' firewall refuses plain requests to its API and its web pages, from home "
                       "connections too (Dec 2026); waiting for permission from Kinepolis"}
TOWN_ALIASES = {"den-bosch": "s-hertogenbosch", "nijmegen-lent": "nijmegen"}
FILM_FIELDS = ("title", "originalTitle", "kijkwijzer", "runtime", "genres", "synopsis", "poster", "still", "isKids", "ratings", "url", "year")


class Registry:
    def __init__(self, cinemas):
        self.cinemas = cinemas
        self.by_alias = {a: c["id"] for c in cinemas for a in c.get("aliases", [])}
        self.by_cineville = {c["cineville"]: c["id"] for c in cinemas if c.get("cineville")}
        self.ids = {c["id"] for c in cinemas}

    def match(self, ref: str, info: dict) -> str | None:
        if info.get("registryId"):  # adapters that list their cinemas by registry id
            return info["registryId"] if info["registryId"] in self.ids else None
        if info.get("cineville"):  # exact only: arthouses often sit next to a chain cinema
            return self.by_cineville.get(info["cineville"])
        if info.get("legacyId") and info["legacyId"] in self.by_alias:
            return self.by_alias[info["legacyId"]]
        chain = info.get("chain")
        pool = [c for c in self.cinemas if chain and c.get("chain") == chain] if chain else self.cinemas
        if info.get("lat") is not None and info.get("lon") is not None:
            best = min(((haversine_km(info["lat"], info["lon"], c["lat"], c["lon"]), c) for c in pool), default=None, key=lambda x: x[0])
            if best and best[0] <= 1.5:
                return best[1]["id"]
        town = slugify(info.get("city") or "")
        town = TOWN_ALIASES.get(town, town)
        if town:
            hits = [c for c in pool if slugify(c.get("city", "")) == town or town in slugify(c["name"])]
            if len(hits) == 1:
                return hits[0]["id"]
        return None


def film_year(meta: dict) -> int | None:
    """The film's year: a source's production year, else the year of its (Dutch) release date."""
    for v in (meta.get("year"), (meta.get("releaseDate") or "")[:4]):
        try:
            y = int(v)
        except (TypeError, ValueError):
            continue
        if 1890 <= y <= 2100:
            return y
    return None


def merge_film(target: dict, meta: dict):
    for k in FILM_FIELDS:
        v = meta.get(k)
        if k == "year":
            # The earliest year wins: a re-release or a late Dutch release keeps the original year,
            # which is what film databases list (and what ratings are matched on).
            y = film_year(meta)
            if y and (not target.get("year") or y < target["year"]):
                target["year"] = y
        elif k == "isKids":
            target["isKids"] = bool(target.get("isKids")) or bool(v)
        elif k == "ratings":
            if v:
                target["ratings"] = {**(target.get("ratings") or {}), **v}
        elif v and not target.get(k):
            target[k] = v


def load_previous(source: str | None):
    try:
        if source and source.startswith("http"):
            r = requests.get(source, timeout=30)
            return r.json() if r.ok else None
        if source and Path(source).exists():
            return json.loads(Path(source).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return None


def build(results: dict, registry: Registry, previous: dict | None = None):
    films: dict[str, dict] = {}
    key_index: dict[str, str] = {}
    cinema_source: dict[str, str] = {}
    rows = set()
    status = {}
    days = set(window())
    now_local = datetime.now(TZ).strftime("%Y-%m-%dT%H:%M")

    for name in SOURCES:
        res = results.get(name)
        if res is None:
            continue
        mapping = {ref: registry.match(ref, info) for ref, info in res.cinemas.items()}
        unmapped = sorted(f"{info.get('name')} ({ref})" for ref, info in res.cinemas.items() if not mapping[ref])

        film_ids = {}
        for ref, meta in res.films.items():
            keys = title_keys(meta.get("title", ""), meta.get("originalTitle", ""))
            fid = next((key_index[k] for k in keys if k in key_index), None)
            if fid is None:
                fid = keys[0] if keys else slugify(ref)
                while fid in films:
                    fid += "-2"
                films[fid] = {}
            merge_film(films[fid], meta)
            for k in keys:
                key_index.setdefault(k, fid)
            film_ids[ref] = fid

        claimed = {cid for cid in mapping.values() if cid and cid not in cinema_source}
        added, cinemas_used = 0, set()
        for s in res.screenings:
            cid = mapping.get(s.cinema)
            if not cid or cid not in claimed or s.start[:10] not in days or s.film not in film_ids:
                continue
            rows.add((film_ids[s.film], cid, s.start, s.version, s.url, ",".join(s.flags)))
            cinemas_used.add(cid)
            added += 1
        for cid in cinemas_used:
            cinema_source[cid] = name
        # A cinema whose programme was read but has no film this week (a monthly film house)
        # is still covered: the app says "nothing on" rather than "not covered yet".
        for ref in res.checked:
            cid = mapping.get(ref)
            if cid and cid in claimed and cid not in cinema_source:
                cinema_source[cid] = name

        carried = 0
        if name in DIRECT and previous and (not cinemas_used or res.failed):
            # Source failed, or some of its cinemas did: keep yesterday's still-future screenings for them.
            prev_sources = previous.get("cinemaSources") or {}
            prev_films = previous.get("films") or {}
            keep = {cid for cid, src in prev_sources.items()
                    if src == name and cid not in cinema_source and (not cinemas_used or cid in res.failed)}
            carried_ids = {}
            for row in previous.get("screenings") or []:
                fid, cid, start = row[0], row[1], row[2]
                if cid in keep and start >= now_local and start[:10] in days:
                    if fid not in carried_ids:
                        # Recognised by title like any other film, so a later source's copy of the
                        # same film merges into it instead of becoming a second entry ('home-alone-2').
                        meta = prev_films.get(fid) or {"title": fid}
                        keys = title_keys(meta.get("title", ""), meta.get("originalTitle", ""))
                        new = next((key_index[k] for k in keys if k in key_index), None)
                        if new is None:
                            new = fid
                            while new in films:
                                new += "-2"
                            films[new] = {}
                        merge_film(films[new], meta)
                        for k in keys:
                            key_index.setdefault(k, new)
                        carried_ids[fid] = new
                    row = [carried_ids[fid], *row[1:6]]
                    rows.add(tuple(row) + ("",) * (6 - len(row)))
                    carried += 1
            for cid in keep:
                cinema_source[cid] = name

        status[name] = {
            # A few failed requests out of thousands still counts as working.
            "ok": added > 0 and len(res.errors) <= max(3, res.requests // 50),
            "cinemas": len(cinemas_used),
            "screenings": added,
            "carriedOver": carried,
            "films": len(res.films),
            "requests": res.requests,
            "via": res.via,
            "unmappedCinemas": unmapped,
            "errors": res.errors[:15],
            "errorCount": len(res.errors),
        }
        if res.sites:
            status[name]["sites"] = res.sites

    # Fill unknown versions when every known screening of the film (at any cinema) agrees.
    known: dict[str, set] = {}
    for r in rows:
        if r[3]:
            known.setdefault(r[0], set()).add(r[3])
    rows = {(r[0], r[1], r[2], next(iter(known[r[0]])), *r[4:]) if not r[3] and len(known.get(r[0], ())) == 1 else r
            for r in rows}

    used_films = {r[0] for r in rows}
    films = {fid: {k: v for k, v in f.items() if v not in (None, "", [], {})} for fid, f in films.items() if fid in used_films}
    for f in films.values():
        f.setdefault("isKids", False)
    screenings = sorted(rows, key=lambda r: (r[1], r[2], r[0]))
    return films, screenings, cinema_source, status


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=list(SOURCES), action="append")
    ap.add_argument("--skip", default="", help="comma-separated sources to leave out this run; "
                    "their cinemas keep the previous run's still-future screenings")
    ap.add_argument("--previous", default=str(OUT), help="previous schedule.json (path or URL) for carry-over; 'none' to skip")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--status", default=str(STATUS))
    args = ap.parse_args(argv)

    skip = {x.strip() for x in args.skip.split(",") if x.strip()}
    if skip - set(SOURCES):
        ap.error(f"--skip: unknown source(s) {', '.join(sorted(skip - set(SOURCES)))}")
    skip |= {name for name in PAUSED if not (args.only and name in args.only)}
    registry = Registry(json.loads(CINEMAS.read_text(encoding="utf-8"))["cinemas"])
    results, timings = {}, {}
    for name, fetch in SOURCES.items():
        if args.only and name not in args.only:
            continue
        if name in skip:
            print(f"[{name}] skipped this run" + (f": {PAUSED[name]}" if name in PAUSED else ""), flush=True)
            if name in DIRECT:  # an empty result makes build() carry the previous screenings over
                results[name] = SourceResult(name, errors=[PAUSED.get(name, "skipped this run")])
            continue
        t0 = time.monotonic()
        print(f"[{name}] fetching…", flush=True)
        results[name] = fetch()
        timings[name] = round(time.monotonic() - t0, 1)
        r = results[name]
        print(f"[{name}] {len(r.cinemas)} cinemas, {len(r.films)} films, {len(r.screenings)} screenings, "
              f"{r.requests} requests, {len(r.errors)} errors in {timings[name]}s", flush=True)
        for e in r.errors[:5]:
            print(f"    ! {e}", flush=True)

    previous = load_previous(args.previous)
    films, screenings, cinema_source, status = build(results, registry, previous)
    for name, t in timings.items():
        status[name]["seconds"] = t
    for name in skip & set(status):
        status[name]["skipped"] = True

    updated = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    out = {
        "schemaVersion": 2,
        "updatedAt": updated,
        "days": window(),
        "fields": ["film", "cinema", "start", "version", "url", "flags"],
        "cinemaSources": dict(sorted(cinema_source.items())),
        "films": dict(sorted(films.items())),
        "screenings": [list(r) for r in screenings],
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    summary = {
        "updatedAt": updated,
        "cinemasWithShowtimes": len(cinema_source),
        "cinemasInRegistry": len(registry.cinemas),
        "films": len(films),
        "screenings": len(screenings),
        "sources": status,
    }
    Path(args.status).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {len(screenings)} screenings of {len(films)} films at {len(cinema_source)} cinemas -> {args.out}")
    direct_ok = any(status.get(s, {}).get("cinemas") for s in DIRECT if s in status and s not in skip)
    return 0 if direct_ok else 1


if __name__ == "__main__":
    sys.exit(main())
