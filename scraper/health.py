"""Per-site health for the small-venue parsers, and the GitHub issues that report it.

    python -m scraper.health               # update data/health.json from data/status.json
    python -m scraper.health --issues      # also open/close GitHub issues (needs `gh` and GH_TOKEN)

--issues also keeps one list issue up to date: "Broken ticket links" (from data/linkcheck.json,
scraper/linkcheck.py). "Possible duplicate films" is updated by scraper/duplicates.py.

Each site's history (one entry per day: screenings parsed, error) says what is normal
for it. A problem is one of:

  changed  the page loads but the parser fails, finds nothing, or far less than usual:
           the site's layout probably changed. The repair job may fix it.
  down     timeouts, connection errors, 5xx: wait, sites come back.
  blocked  403/429 or a bot check: a person decides (we don't get past bot checks).

`changed` from a parser error is reported at once; everything else only once it has
lasted into a second day, so one bad night doesn't open an issue. A site that is quiet
by nature (a film a month) has a low usual count and is never flagged for being empty.

The chains and shared platforms (Vue, Pathé, Cineville, Luxor, C-Cinema, JSON-LD ...) are
watched per cinema too ("cinemas" in health.json): a cinema that usually has plenty of
showings but has none, or under a quarter, while its source otherwise worked, is reported
at once as `empty` (Cineworld Beverwijk vanished that way when its date format changed),
and handed to the repair job if its reader is one the repair may change.
A source that fails as a whole already turns the run red, so its cinemas aren't listed
one by one; nor are cinemas given yesterday's times. When more than FEW cinemas of one
source drop at once, that source gets one issue instead of one per cinema.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
STATUS = ROOT / "data" / "status.json"
HEALTH = ROOT / "data" / "health.json"
LINKCHECK = ROOT / "data" / "linkcheck.json"
KEEP = 21            # days of history per site
LABEL = "scraper-broken"
HUMAN = "needs-human"
FIXABLE = {"changed"}
MAX_REPAIRS = 2      # sites handed to the repair job per night
CINEMA_KEEP = 12     # days of history per cinema of the other sources (usual() looks at 10)
FEW = 4              # more cinemas than this dropping in one source: one issue for the source

_BLOCKED = re.compile(r"\b(403|429)\b|forbidden|captcha|challenge|cloudflare|just a moment|access denied|\bbot\b", re.I)
_DOWN = re.compile(r"timeout|timed out|connection|resolve|ssl|\b5\d\d\b|server error|max retries|temporarily", re.I)


def classify_error(error: str) -> str:
    if _BLOCKED.search(error):
        return "blocked"
    if _DOWN.search(error):
        return "down"
    return "changed"  # a parser exception, a 404 (page moved), odd data: the code needs a look


def usual(history: list[dict]) -> float:
    """Typical number of screenings parsed on a good day (0 if unknown)."""
    good = [h["parsed"] for h in history[-10:] if not h.get("error")]
    return median(good) if len(good) >= 3 else 0


def assess(entry: dict, history: list[dict]) -> tuple[str, str] | None:
    """(kind, detail) when this run looks wrong for the site, else None. `history` excludes today."""
    if entry.get("error"):
        return classify_error(entry["error"]), entry["error"]
    typical = usual(history)
    if typical >= 3 and entry["parsed"] == 0:
        return "changed", f"no screenings found (usually about {typical:g})"
    if typical >= 8 and entry["parsed"] < typical / 4:
        return "changed", f"only {entry['parsed']} screenings found (usually about {typical:g})"
    return None


def update(status: dict, health: dict, today: str) -> dict:
    sites = health.setdefault("sites", {})
    problems = []
    for cid, detail in sorted(status.get("sources", {}).get("indie", {}).get("sites", {}).items()):
        site = sites.setdefault(cid, {"history": [], "lastOk": None, "problemSince": None})
        site["module"] = detail.get("module", "")
        history = [h for h in site["history"] if h["date"] != today]
        entry = {"date": today, "parsed": detail.get("parsed", 0), "error": detail.get("error", "")}
        found = assess(entry, history)
        site["history"] = (history + [entry])[-KEEP:]
        if not found:
            site["lastOk"], site["problemSince"] = today, None
            continue
        kind, text = found
        site["problemSince"] = site["problemSince"] or today
        lasting = site["problemSince"] < today
        if (kind == "changed" and entry["error"]) or lasting:
            problems.append({"site": cid, "kind": kind, "since": site["problemSince"], "detail": text,
                             "module": site["module"], "lastOk": site["lastOk"], "usual": usual(history)})
    problems += update_cinemas(status, health, today)
    health["problems"] = problems
    health["updatedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return health


def update_cinemas(status: dict, health: dict, today: str) -> list[dict]:
    """Per-cinema history for the sources other than indie; returns today's `empty` problems."""
    cinemas = health.setdefault("cinemas", {})
    health["sourcesRead"] = []
    found: dict[str, list[dict]] = {}
    # Where each cinema's showings came from tonight: one that moved to another source isn't empty.
    read_by = {cid: name for name, src in status.get("sources", {}).items()
               for cid, n in {**(src.get("perCinema") or {}), **(src.get("sites") or {})}.items() if n}
    for name, src in sorted(status.get("sources", {}).items()):
        if name == "indie" or src.get("skipped") or "perCinema" not in src or not src.get("cinemas"):
            continue  # not read tonight, or failed as a whole (that turns the run red already)
        counts, carried = src["perCinema"], set(src.get("carriedCinemas") or [])
        health["sourcesRead"].append(name)
        known = {cid for cid, c in cinemas.items() if c.get("source") == name}
        for cid in sorted(known | set(counts)):
            if cid in carried or read_by.get(cid, name) != name:
                continue
            c = cinemas.setdefault(cid, {"history": [], "lastOk": None, "problemSince": None})
            if c.get("source") not in (None, name):
                c["history"] = []  # moved to another source: start its history afresh
            c["source"] = name
            history = [h for h in c["history"] if h["date"] != today]
            entry = {"date": today, "parsed": counts.get(cid, 0)}
            c["history"] = (history + [entry])[-CINEMA_KEEP:]
            typical = usual(history)
            if typical >= 8 and entry["parsed"] < typical / 4:
                c["problemSince"] = c["problemSince"] or today
                what = "no showings" if not entry["parsed"] else f"only {entry['parsed']} showings"
                found.setdefault(name, []).append({"site": cid, "kind": "empty", "since": c["problemSince"],
                    "detail": f"{what} tonight (usually about {typical:g})", "module": f"source {name}", "source": name,
                    "lastOk": c["lastOk"], "usual": typical})
            else:
                c["lastOk"], c["problemSince"] = today, None
    problems = []
    for name, ps in found.items():
        if len(ps) > FEW:
            problems.append({"site": name, "kind": "empty", "since": min(p["since"] for p in ps),
                             "detail": f"{len(ps)} cinemas with far fewer showings than usual:\n"
                                       + "\n".join(f"{p['site']}: {p['detail']}" for p in ps),
                             "module": f"source {name}", "source": name, "lastOk": None, "usual": 0})
        else:
            problems += ps
    return problems


# --- GitHub issues -----------------------------------------------------------

def gh(*args: str, check: bool = True) -> str:
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True).stdout


def issue_title(cid: str) -> str:
    return f"Scraper: {cid}"


def issue_body(p: dict) -> str:
    what = {"changed": "The page loads, but the parser no longer reads it (the site probably changed). "
                       "The repair job will try to fix the parser.",
            "down": "The site doesn't answer properly. Nothing to fix in the parser unless this lasts.",
            "blocked": "The site refuses us (403/429 or a bot check). This needs a person: we don't get past bot checks.",
            "empty": "Its source worked tonight, but this cinema came back (nearly) empty. Check the cinema's own "
                     "programme: if it does list showings, the site probably changed how it writes them."}
    return (f"**{p['site']}** ({p['kind']}) since {p['since']}; last good run: {p['lastOk'] or 'unknown'}.\n\n"
            f"{what[p['kind']]}\n\n```\n{p['detail']}\n```\n\nParser: `{p['module']}`. Its earlier screenings "
            "stay on the site until they have passed. This issue closes itself when the site works again.")


def repairable(p: dict) -> bool:
    """Handed to the repair job: a small venue's parser that changed, or a cinema of a shared reader
    it may change (scraper/repair.py REPAIRABLE) that came back empty."""
    from .repair import REPAIRABLE
    return p["kind"] in FIXABLE or (p["kind"] == "empty" and p.get("source") in REPAIRABLE)


def sync_issues(health: dict) -> list[str]:
    """Open/close issues; return the sites to hand to the repair job."""
    gh("label", "create", LABEL, "--color", "d93f0b", "--description", "A cinema site's parser stopped working", "--force")
    gh("label", "create", HUMAN, "--color", "5319e7", "--description", "Needs a person (blocked, or repair failed)", "--force")
    open_issues = json.loads(gh("issue", "list", "--label", LABEL, "--state", "open", "--limit", "200",
                                "--json", "number,title,labels"))
    by_site = {i["title"].removeprefix("Scraper: ").strip(): i for i in open_issues if i["title"].startswith("Scraper: ")}
    problems = {p["site"]: p for p in health["problems"]}
    repair = []
    for cid, p in problems.items():
        issue = by_site.get(cid)
        if not issue:
            labels = [LABEL] + ([HUMAN] if p["kind"] == "blocked" else [])
            gh("issue", "create", "--title", issue_title(cid), "--body", issue_body(p), *sum((["--label", x] for x in labels), []))
            issue = {"labels": [{"name": x} for x in labels]}
        if repairable(p) and HUMAN not in {x["name"] for x in issue["labels"]}:
            repair.append(cid)
    cinemas = health.get("cinemas", {})
    for cid, issue in by_site.items():
        site = health["sites"].get(cid) or cinemas.get(cid)
        source_fine = cid in health.get("sourcesRead", [])  # a whole-source issue, and the source was read
        if cid in problems:
            continue
        if site and site["problemSince"] is None:
            n = site["history"][-1]["parsed"] if site["history"] else 0
            gh("issue", "close", str(issue["number"]), "--comment", f"Working again: {n} screenings read on {site['lastOk']}.")
        elif not site and source_fine:
            gh("issue", "close", str(issue["number"]), "--comment", "Working again: its cinemas have their usual showings.")
    return repair[:MAX_REPAIRS]


DUP_LABEL = "duplicate-films"
DUP_TITLE = "Possible duplicate films"


def duplicates_body(pairs: list) -> str:
    rows = "\n".join(f"| [{a}](https://bioscoopradar.nl/film/{a}/) {ta} | [{b}](https://bioscoopradar.nl/film/{b}/) {tb} | {why} |"
                     for a, ta, b, tb, why in pairs)
    return ("Tonight's listings have films that may be the same one. The nightly check (`scraper/duplicates.py`) "
            "wasn't certain, so it left them apart:\n\n"
            "| Film | Looks like | Why it's here |\n|---|---|---|\n" + rows + "\n\n"
            "In `registry/film_aliases.json`, add either\n"
            "- `\"merge\": {\"<one title's slug>\": \"<the other's>\"}` when they are the same film (one page, the "
            "old address redirects), or\n"
            "- `\"different\": [[\"<id>\", \"<id>\"]]` when they are different films, so they stop being listed.\n\n"
            "This issue updates itself every night and closes when nothing is left.")


def sync_duplicates(pairs: list):
    """One issue listing the pairs a person should look at (duplicates.open_pairs); closed when there are none."""
    gh("label", "create", DUP_LABEL, "--color", "fbca04", "--description", "Films that may be listed twice", "--force")
    open_issues = json.loads(gh("issue", "list", "--label", DUP_LABEL, "--state", "open", "--limit", "5",
                                "--json", "number,title,body"))
    issue = next((i for i in open_issues if i["title"] == DUP_TITLE), None)
    if pairs and not issue:
        gh("issue", "create", "--title", DUP_TITLE, "--body", duplicates_body(pairs), "--label", DUP_LABEL)
    elif pairs and issue["body"].strip() != duplicates_body(pairs).strip():
        gh("issue", "edit", str(issue["number"]), "--body", duplicates_body(pairs))
    elif not pairs and issue:
        gh("issue", "close", str(issue["number"]), "--comment", "Nothing left to look at in tonight's listings.")


LINK_LABEL = "broken-ticket-links"
LINK_TITLE = "Broken ticket links"


def links_body(report: dict) -> str:
    rows = "\n".join(
        f"| {ref} | {f.get('status', '-')} | [ticket link]({f['url']}) | {('<' + f['final'] + '>') if f.get('final') else '-'} "
        f"| {f['since']} |" for ref, f in sorted(report.get("failing", {}).items()) if ref in report.get("broken", []))
    return ("These cinemas' ticket links (the next screening's) open an error page, and did so last night too:\n\n"
            "| Cinema | HTTP | Link | Ended up at | Since |\n|---|---|---|---|---|\n" + rows + "\n\n"
            "Usually the shop changed its addresses, or a link only works inside the cinema's own page. Fix the "
            "cinema's parser (`scraper/adapters/`) so it links to a page that opens, or to the cinema's programme page.\n\n"
            "Checked nightly by `scraper/linkcheck.py`. This issue updates itself and closes when every link opens again.")


def sync_links():
    """One issue listing the cinemas in data/linkcheck.json's "broken"; closed when there are none."""
    if not LINKCHECK.exists():
        return
    report = json.loads(LINKCHECK.read_text(encoding="utf-8"))
    broken = report.get("broken") or []
    gh("label", "create", LINK_LABEL, "--color", "d93f0b", "--description", "Ticket links that open an error page", "--force")
    open_issues = json.loads(gh("issue", "list", "--label", LINK_LABEL, "--state", "open", "--limit", "5",
                                "--json", "number,title,body"))
    issue = next((i for i in open_issues if i["title"] == LINK_TITLE), None)
    if broken and not issue:
        gh("issue", "create", "--title", LINK_TITLE, "--body", links_body(report), "--label", LINK_LABEL)
    elif broken and issue["body"].strip() != links_body(report).strip():
        gh("issue", "edit", str(issue["number"]), "--body", links_body(report))
    elif not broken and issue:
        gh("issue", "close", str(issue["number"]), "--comment", "Every checked ticket link opens again.")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--issues", action="store_true", help="open/close GitHub issues and print the sites to repair")
    ap.add_argument("--no-update", action="store_true", help="use data/health.json as it is")
    ap.add_argument("--today", default=date.today().isoformat())
    args = ap.parse_args(argv)
    status = json.loads(STATUS.read_text(encoding="utf-8"))
    health = json.loads(HEALTH.read_text(encoding="utf-8")) if HEALTH.exists() else {}
    if not args.no_update and "indie" in status.get("sources", {}) and not status["sources"]["indie"].get("skipped"):
        health = update(status, health, args.today)
        HEALTH.write_text(json.dumps(health, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for p in health.get("problems", []):
        print(f"{p['kind']:8} {p['site']}: {p['detail']}")
    if args.issues:
        try:
            sync_links()
        except (subprocess.CalledProcessError, ValueError, KeyError) as e:  # never let this stop the repair hand-off
            print(f"ticket links issue not updated: {e}")
        repair = sync_issues(health)
        print(f"repair: {repair}")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"repair={json.dumps(repair)}\n")


if __name__ == "__main__":
    main()
