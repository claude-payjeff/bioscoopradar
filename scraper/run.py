"""Run every source, merge, and write data/schedule.json + data/status.json.

    python -m scraper.run                 # all sources
    python -m scraper.run --only vue      # one source (for testing)

Merging rules
- Cinemas: each source's cinemas are matched to data/cinemas.json (feed alias,
  then GPS distance within the same chain, then town name within the chain).
- Films: recognised across sources by their (original) title; metadata from
  earlier sources wins. Edition labels ('(re-release)', '(10th Anniversary)', '(Atmos)'),
  'Disney's', '&' and word order don't matter (scraper.common.title_keys). Two titles that
  got the same IMDb number last night are one film. registry/film_aliases.json merges what
  the rules miss, and keeps apart what they wrongly join. A merged film remembers the ids its
  other titles would have had ("aliases"), and those addresses redirect to its page.
- A cinema gets its screenings from exactly one source: the first in SOURCES
  that covers it.
- If a direct source fails completely, the previous run's screenings for its
  cinemas are carried over (still-future ones only), so one blocked request
  does not empty half the country.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import duplicates
from .adapters import ccinema, cinemagouda, cineville, indie, jsonld, kinepolis, luxor, pathe, pauly, rsb, tricket, vista, vue
from .duplicates import load_imdb_ids
from .common import (TZ, SourceResult, clean_title, haversine_km, slugify, special_label, english_subs_label, ENGLISH_SUBS, strip_edition, strip_series,
                     title_keys, window)

ROOT = Path(__file__).resolve().parent.parent
CINEMAS = ROOT / "data" / "cinemas.json"
FILM_ALIASES = ROOT / "registry" / "film_aliases.json"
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
# What the home relay's errors say when the board (or its mailbox) couldn't be reached, as opposed to the
# cinema's site refusing: only the first is worth trying again the same day
# (--again, at most twice: update-showtimes.yml and timer/start-scan.php look at boardOffline and retries).
BOARD_OFFLINE = ("relay device offline", "mailbox ")
TOWN_ALIASES = {"den-bosch": "s-hertogenbosch", "nijmegen-lent": "nijmegen"}
FILM_FIELDS = ("spoken", "title", "originalTitle", "kijkwijzer", "runtime", "genres", "synopsis", "poster", "still", "isKids", "ratings", "url", "year",
               "trailer")  # trailer: a YouTube video id from the cinema's own listing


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


def load_film_rules(path=FILM_ALIASES, matches=duplicates.MATCHES):
    """{"merge": {"title-slug": "same film's title-slug"}, "separate": ["title-slug", ...]}"""
    try:
        rules = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        rules = {}
    by_hand = rules.get("merge") or {}
    different = list(rules.get("different") or [])
    apart = {frozenset(p) for p in different}
    # The nightly answers of scraper/duplicates.py; what a person wrote in film_aliases.json wins.
    judged, judged_different = duplicates.rules(duplicates.load(matches))
    merge = {**{a: b for a, b in judged.items() if frozenset((a, b)) not in apart}, **by_hand}
    joined = {frozenset(p) for p in by_hand.items()}
    different += [p for p in judged_different if frozenset(p) not in apart | joined]
    for slug in merge:   # a -> b and b -> c: a -> c
        seen = {slug}
        while merge[slug] in merge and merge[slug] not in seen:
            seen.add(merge[slug])
            merge[slug] = merge[merge[slug]]
    return {"merge": {a: b for a, b in merge.items() if a != b}, "separate": set(rules.get("separate") or []),
            "different": different}


def film_keys(meta: dict, rules: dict, imdb_ids: dict) -> list[str]:
    keys = title_keys(meta.get("title", ""), meta.get("originalTitle", ""))
    if not keys:
        return keys
    keys = [rules["merge"].get(k, k) for k in keys]
    if imdb_ids.get(keys[0]):
        keys.append("imdb:" + imdb_ids[keys[0]])
    return list(dict.fromkeys(keys))


def _compare_form(title: str) -> str:
    words = slugify(strip_series(strip_edition(clean_title(title or "")[0])).replace("&", " and ")).split("-")
    return " ".join(w for w in words if w not in {"the", "de", "het", "a", "and", "en", "disney", "s"})


def possible_duplicates(films: dict, rules: dict | None = None, threshold: float = 0.86,
                        imdb_ids: dict | None = None) -> list[list[str]]:
    """Pairs of films whose titles look alike, or where one title is part of the other, but which
    didn't merge: [[id, title, id, title], ...]. Left out: titles with different numbers (sequels,
    years, parts), two films with different IMDb numbers, and pairs known to be different."""
    imdb_ids = imdb_ids or {}
    different = {frozenset(p) for p in ((rules or {}).get("different") or [])}
    items = []
    for fid, f in films.items():
        forms = {_compare_form(t) for t in (f.get("title"), f.get("originalTitle")) if t} - {""}
        items.append((fid, f.get("title") or fid, forms, set(re.findall(r"\d+", " ".join(forms)))))
    pairs = []
    for i, (a, ta, fa, na) in enumerate(items):
        for b, tb, fb, nb in items[i + 1:]:
            if na != nb or frozenset((a, b)) in different or (imdb_ids.get(a) and imdb_ids.get(b)):
                continue
            if any(f" {x} " in f" {y} " or f" {y} " in f" {x} " for x in fa for y in fb) or \
                    max((difflib.SequenceMatcher(None, x, y).ratio() for x in fa for y in fb), default=0) >= threshold:
                pairs.append([a, ta, b, tb])
    return pairs


def build(results: dict, registry: Registry, previous: dict | None = None, rules: dict | None = None,
          imdb_ids: dict | None = None, again: str = ""):
    """again: only this source was read this time; the others keep all they had, past times included."""
    rules = rules or {"merge": {}, "separate": set()}
    imdb_ids = imdb_ids or {}
    films: dict[str, dict] = {}
    key_index: dict[str, str] = {}
    aliases: dict[str, set] = {}
    named_by_other: set[str] = set()   # films whose title so far is one that merges into them

    def film_for(meta: dict, fallback: str) -> str:
        # The id this title had before edition labels were ignored ('la-la-land-10th-anniversary'):
        # its old address redirects to the film's page.
        meta = {**meta, "title": english_subs_label(meta.get("title") or "")[0]}
        before = slugify(clean_title(meta["title"])[0]) or fallback
        if before in rules["separate"]:  # matched only by exactly this title, edition label and all
            own = before
            keys = [before]
        else:
            # 'X - voorpremière' is film X; the label goes on the screenings (see special_label)
            meta = {**meta, "title": strip_edition(special_label(meta.get("title") or "")[0])}
            keys = film_keys(meta, rules, imdb_ids)
            own = (title_keys(meta["title"], meta.get("originalTitle", "")) or [fallback])[0]
        listed_as, own = own, rules["merge"].get(own, own)
        fid = next((key_index[k] for k in keys if k in key_index), None)
        if fid is None:
            fid = own
            while fid in films:
                fid += "-2"
            films[fid] = {}
        aliases.setdefault(fid, set()).update(a for a in (listed_as, own, before) if a != fid and not a.startswith("~"))
        if listed_as == fid and fid in named_by_other and meta.get("title"):
            films[fid]["title"] = meta["title"]
            named_by_other.discard(fid)
        elif listed_as != own and not films[fid]:
            named_by_other.add(fid)
        merge_film(films[fid], meta)
        if meta.get("title") and strip_series(films[fid].get("title", "")) != films[fid].get("title") \
                and strip_series(meta["title"]) == meta["title"]:
            films[fid]["title"] = meta["title"]  # the film's own title, not a series' listing of it
        for k in keys:
            key_index.setdefault(k, fid)
        return fid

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

        film_ids, film_tags = {}, {}
        for ref, meta in res.films.items():
            film_ids[ref] = film_for(meta, slugify(ref))
            title, english_subs = english_subs_label(meta.get("title") or "")
            film_tags[ref] = special_label(title)[1] + ([ENGLISH_SUBS] if english_subs else [])

        claimed = {cid for cid in mapping.values() if cid and cid not in cinema_source}
        added, cinemas_used, per_cinema = 0, set(), {}
        for s in res.screenings:
            cid = mapping.get(s.cinema)
            if not cid or cid not in claimed or s.start[:10] not in days or s.film not in film_ids:
                continue
            flags = list(s.flags) + [t for t in film_tags[s.film] if t not in s.flags]
            rows.add((film_ids[s.film], cid, s.start, s.version, s.url, ",".join(flags)))
            cinemas_used.add(cid)
            per_cinema[cid] = per_cinema.get(cid, 0) + 1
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
        if name in DIRECT and previous and (not cinemas_used or res.failed or again == name):
            # Source failed, or some of its cinemas did: keep yesterday's still-future screenings for them.
            prev_sources = previous.get("cinemaSources") or {}
            prev_films = previous.get("films") or {}
            keep = {cid for cid, src in prev_sources.items()
                    if src == name and cid not in cinema_source and (not cinemas_used or cid in res.failed)}
            carried_ids = {}
            for row in previous.get("screenings") or []:
                fid, cid, start = row[0], row[1], row[2]
                # A source read again later in the day no longer lists what has already begun.
                begun_today = again == name and prev_sources.get(cid) == name and start < now_local
                if (begun_today or cid in keep and (start >= now_local or again)) and start[:10] in days:
                    if fid not in carried_ids:
                        # Recognised by title like any other film, so a later source's copy of the
                        # same film merges into it instead of becoming a second entry ('home-alone-2').
                        meta = {k: v for k, v in (prev_films.get(fid) or {"title": fid}).items() if k != "aliases"}
                        carried_ids[fid] = film_for(meta, fid)
                        if again:
                            aliases[carried_ids[fid]].update((prev_films.get(fid) or {}).get("aliases") or [])
                    row = [carried_ids[fid], *row[1:6]]
                    rows.add(tuple(row) + ("",) * (6 - len(row)))
                    carried += 1
            for cid in keep:
                cinema_source[cid] = name
            status_carried = sorted(keep)
        else:
            status_carried = []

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
            # Showings read per cinema, and the cinemas given yesterday's times: scraper/health.py
            # warns when one that usually has plenty suddenly has none.
            "perCinema": dict(sorted(per_cinema.items())),
            "carriedCinemas": status_carried,
        }
        if res.via == "relay" and any(why in e for e in res.errors for why in BOARD_OFFLINE):
            status[name]["boardOffline"] = True
        if res.sites:
            status[name]["sites"] = res.sites

    used_films = {r[0] for r in rows}
    films = {fid: {k: v for k, v in f.items() if v not in (None, "", [], {})} for fid, f in films.items() if fid in used_films}
    for fid, f in films.items():
        f.setdefault("isKids", False)
        own = sorted(a for a in aliases.get(fid, ()) if a != fid and a not in films)
        if own:
            f["aliases"] = own
    screenings = sorted(rows, key=lambda r: (r[1], r[2], r[0]))
    return films, screenings, cinema_source, status


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=list(SOURCES), action="append")
    ap.add_argument("--skip", default="", help="comma-separated sources to leave out this run; "
                    "their cinemas keep the previous run's still-future screenings")
    ap.add_argument("--again", choices=list(SOURCES), help="read only this source, after a scan that missed it; "
                    "everything else stays as that scan left it")
    ap.add_argument("--previous", default=str(OUT), help="previous schedule.json (path or URL) for carry-over; 'none' to skip")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--status", default=str(STATUS))
    args = ap.parse_args(argv)

    skip = {x.strip() for x in args.skip.split(",") if x.strip()}
    if skip - set(SOURCES):
        ap.error(f"--skip: unknown source(s) {', '.join(sorted(skip - set(SOURCES)))}")
    if args.again:
        skip = set(SOURCES) - {args.again}
    skip |= {name for name in PAUSED if not (args.only and name in args.only)}
    registry = Registry(json.loads(CINEMAS.read_text(encoding="utf-8"))["cinemas"])
    results, timings = {}, {}
    for name, fetch in SOURCES.items():
        if args.only and name not in args.only:
            continue
        if name in skip:
            if not args.again:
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
    rules = load_film_rules()
    films, screenings, cinema_source, status = build(results, registry, previous, rules, load_imdb_ids(), args.again or "")
    for name, t in timings.items():
        status[name]["seconds"] = t
    for name in skip & set(status):
        status[name]["skipped"] = True

    updated = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    if args.again:
        # The other sources' report, and the time of the data, stay those of the scan before this one.
        before = json.loads(Path(args.status).read_text(encoding="utf-8"))
        status[args.again]["retries"] = before["sources"].get(args.again, {}).get("retries", 0) + 1
        status = {**before["sources"], args.again: status[args.again]}
        updated = before["updatedAt"]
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
        # Judged by scraper.duplicates after the scan; what stays unsure goes in one GitHub issue.
        "possibleDuplicateFilms": possible_duplicates(films, rules, imdb_ids=load_imdb_ids()),
    }
    Path(args.status).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {len(screenings)} screenings of {len(films)} films at {len(cinema_source)} cinemas -> {args.out}")
    direct_ok = any(status.get(s, {}).get("cinemas") for s in DIRECT if s in status and s not in skip)
    return 0 if direct_ok else 1


if __name__ == "__main__":
    sys.exit(main())
