"""Build the town, film and cinema pages.

  bioscoop/<town>/index.html           one per town with a cinema
  bioscoop/<town>/<cinema>/index.html  one per cinema we have times for
  film/<film>/index.html               one per film playing this week
  kinderfilms/index.html               this week's children's films, by age and by town
  english-subtitles/index.html         this week's showings with English subtitles, in English
  filmweek/index.html                  the coming seven days in numbers, without the app

Each page is the full app (index.html + app.js) opened on that town, film or cinema, plus
plain HTML that search engines read without running scripts: a Dutch title and description,
the facts (the town's cinemas and films; where a film plays; a cinema's address), the week's
times with the moment they were collected, and links between them. AI crawlers don't run scripts,
so times that only the app shows don't exist for them. Also writes the "Bioscopen per plaats"
list on the home page, sitemap.xml, robots.txt and llms.txt.

The output depends only on the inputs (dates come from the data, not the clock), so a run that
changes nothing leaves git clean.

Run:  python tools/build_pages.py
"""
import html
import hashlib
import json
import math
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://bioscoopradar.nl/"
PAGES_DIR = "bioscoop"
FILM_DIR = "film"
KIDS_DIR = "kinderfilms"
SUBS_DIR = "english-subtitles"
WEEK_DIR = "filmweek"
ENGLISH_SUBS = "ensub"   # the flag scraper/common.py gives a showing
SAFE_ID = re.compile(r"[a-z0-9][a-z0-9-]*")   # film and cinema ids become folder names
TEST_DIR = "proef"         # the former test version: now forwards to the home page
RADIUS_KM = 15          # the app's default radius: the page's film list matches what the app shows
NEARBY_TOWNS_KM = 35
MAX_FILMS = 40
MAX_NEARBY = 10
TOWN_PROGRAMME_CINEMAS = 3   # a town with more cinemas links to their pages instead of listing every time
FILM_TIMES_MAX = 300          # the same for a film with more showings than this
MAX_EVENTS = 60               # showings described as events per cinema page

# Registry spelling -> the name people search for.
TOWN_ALIASES = {"'s-Hertogenbosch": "Den Bosch"}
OFFICIAL_NAMES = {"Den Bosch": "'s-Hertogenbosch"}

esc = html.escape


def slugify(name):
    """Same rule as townSlug() in app.js."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text.replace("'", "")).strip("-")


def km_between(lat1, lon1, lat2, lon2):
    p = math.radians
    a = math.sin(p(lat2 - lat1) / 2) ** 2 + math.cos(p(lat1)) * math.cos(p(lat2)) * math.sin(p(lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def fmt_km(km):
    return f"{km:.1f} km".replace(".", ",") if km < 10 else f"{round(km)} km"


def app_city_centres(app_js):
    """The start card's city shortcuts, so a town page and its shortcut use the same point."""
    block = re.search(r"const CITIES = \[(.*?)\];", app_js, re.S).group(1)
    return {name: (float(lat), float(lon)) for name, lat, lon in
            re.findall(r"\['([^']+)',\s*([\d.]+),\s*([\d.]+)\]", block)}


def build_towns(cinemas, centres):
    by_town = defaultdict(list)
    for c in cinemas:
        if c.get("city") and isinstance(c.get("lat"), (int, float)):
            by_town[TOWN_ALIASES.get(c["city"], c["city"])].append(c)
    towns = []
    for name, members in by_town.items():
        lat, lon = centres.get(name) or (sum(c["lat"] for c in members) / len(members),
                                         sum(c["lon"] for c in members) / len(members))
        towns.append({"name": name, "slug": slugify(name), "lat": round(lat, 5), "lon": round(lon, 5),
                      "cinemas": sorted(members, key=lambda c: c["name"].lower())})
    towns.sort(key=lambda t: t["slug"])
    slugs = [t["slug"] for t in towns]
    assert len(slugs) == len(set(slugs)), "two towns share a slug"
    return towns


def films_near(town, cinemas, schedule):
    """[(film id, title)], most screenings first."""
    near = {c["id"] for c in cinemas if km_between(town["lat"], town["lon"], c["lat"], c["lon"]) <= RADIUS_KM}
    counts = Counter(row[0] for row in schedule.get("screenings", []) if row[1] in near)
    films = schedule.get("films", {})
    found = [(fid, films[fid].get("title") or fid, n) for fid, n in counts.items() if fid in films]
    return [(fid, title) for fid, title, _ in sorted(found, key=lambda x: (-x[2], x[1].lower(), x[0]))][:MAX_FILMS]


def cinema_names_phrase(names):
    if len(names) <= 3:
        return ", ".join(names[:-1]) + (" en " if len(names) > 1 else "") + names[-1]
    return f"{', '.join(names[:3])} en {len(names) - 3} andere"


GENERIC_NAMES = {"bioscoop", "bios", "cinema", "cinemas", "filmhuis", "filmtheater", "theater"}


def short_cinema_name(name, town):
    """"Luxor Hoogeveen" in Hoogeveen is "Luxor"; "Cinema Amstelveen" stays whole, as "Cinema" alone says nothing."""
    for place in (town, OFFICIAL_NAMES.get(town)):
        if place and name.lower().endswith(" " + place.lower()):
            rest = name[:-len(place)].strip()
            if rest.lower() not in GENERIC_NAMES:
                return rest
    return name


def town_title(name, cinema_names):
    """The page title. A town with one or two cinemas names them, so someone looking for their cinema
    ("luxor hoogeveen") sees at once that this result is about it. Long titles drop "vandaag"."""
    shown = [short_cinema_name(c, name) for c in cinema_names] if 1 <= len(cinema_names) <= 2 else []
    which = f" ({' en '.join(shown)})" if shown else ""
    title = f"Bioscoop {name}{which}: films en filmtijden vandaag | Bioscoopradar"
    return title.replace(" vandaag |", " |") if len(title) > 75 else title


def town_texts(town, covered):
    name = town["name"]
    official = OFFICIAL_NAMES.get(name)
    also = f" ({official})" if official else ""
    # Promise only the times we have.
    names = [c["name"] for c in town["cinemas"] if c["id"] in covered]
    description = (f"Wat draait er in de bioscoop in {name}{also}? Filmtijden van {cinema_names_phrase(names)}, "
                   f"vandaag en deze week, met directe links naar kaartjes." if names else
                   f"Bioscopen in {name}{also}: adressen en links naar het programma, "
                   f"en filmtijden van bioscopen in de buurt, vandaag en deze week.")
    return {
        "title": town_title(name, names),
        "description": description,
        "intro": {
            "nl": {"title": f"Bioscoop {name}: films en filmtijden",
                   "text": f"Alle films en voorstellingen in en rond {name}{also}, vandaag en de komende dagen. Tik op een voorstelling voor kaartjes."},
            "en": {"title": f"Cinemas in {name}: films and showtimes",
                   "text": f"Every film and screening in and around {name}{also}, today and the coming days. Tap a screening for tickets."},
        },
    }


def json_ld(town, url):
    items = []
    for i, c in enumerate(town["cinemas"], 1):
        theater = {"@type": "MovieTheater", "name": c["name"],
                   "geo": {"@type": "GeoCoordinates", "latitude": c["lat"], "longitude": c["lon"]},
                   "address": {"@type": "PostalAddress", "addressLocality": c["city"], "addressCountry": "NL"}}
        if c.get("address"):
            theater["address"]["streetAddress"] = c["address"]
        if c.get("postcode"):
            theater["address"]["postalCode"] = c["postcode"]
        if web_url(c):
            theater["url"] = web_url(c)
        items.append({"@type": "ListItem", "position": i, "item": theater})
    return {"@context": "https://schema.org", "@type": "ItemList", "name": f"Bioscopen in {town['name']}",
            "url": url, "itemListElement": items}


def web_url(cinema):
    """The cinema's website, only if it is an http(s) link: registry data comes from
    OpenStreetMap, which anyone can edit, so a "javascript:" link must never reach a page."""
    url = (cinema.get("website") or "").strip()
    return url if re.match(r"https?://", url, re.I) else ""


# ---------------------------------------------------------------- times

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
WEEKDAYS = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
MONTHS = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
          "november", "december"]


def day_nl(day, short=False):
    d = date.fromisoformat(day)
    weekday, month = WEEKDAYS[d.weekday()], MONTHS[d.month - 1]
    return f"{weekday[:2]} {d.day} {month[:3]}" if short else f"{weekday} {d.day} {month}"


class Times:
    """The week's showings, from the same small files the app loads (data/films.json and data/days/)."""

    def __init__(self, root, titles):
        films = read_json(root / "data" / "films.json", {})
        self.titles = titles
        self.updated = None
        if films.get("updatedAt"):
            self.updated = datetime.fromisoformat(films["updatedAt"].replace("Z", "+00:00")).astimezone(AMSTERDAM)
        self.by_cinema, self.by_film = defaultdict(list), defaultdict(list)
        for day in films.get("days") or []:
            data = read_json(root / "data" / "days" / f"{day}.json", {})
            for cid, rows in (data.get("shows") or {}).items():
                prefix = (data.get("urlPrefix") or {}).get(cid, "")
                for row in rows:
                    fid, time, version = row[0], row[1], (row[2] if len(row) > 2 else "") or ""
                    if fid not in titles or not SAFE_ID.fullmatch(fid):
                        continue
                    link = prefix + (row[3] if len(row) > 3 and row[3] else "")
                    flags = (row[4] if len(row) > 4 else "") or ""
                    show = {"film": fid, "english_subs": ENGLISH_SUBS in flags.split(","), "cinema": cid, "day": day, "time": time, "version": version,
                            "url": link if re.match(r"https?://", link, re.I) else ""}
                    self.by_cinema[cid].append(show)
                    self.by_film[fid].append(show)

    def updated_html(self):
        if not self.updated:
            return ""
        u = self.updated
        return (f'        <p class="mt-2 text-zinc-400 text-xs">Filmtijden bijgewerkt op <time datetime="{u.isoformat(timespec="minutes")}">'
                f'{day_nl(u.date().isoformat())} {u.year} om {u:%H:%M}</time>. Kijk voor kaartjes en wijzigingen bij de bioscoop.</p>\n')


VERSION_NL = {"NL": "Nederlands gesproken", "OV": "ondertiteld"}


def times_text(shows, languages=True):
    """'14:00, 19:30 (ondertiteld)'."""
    by_version = defaultdict(list)
    for s in sorted(shows, key=lambda s: s["time"]):
        by_version[s["version"]].append(s["time"])
    return "; ".join(", ".join(dict.fromkeys(ts)) + (f" ({VERSION_NL[v]})" if languages and v in VERSION_NL else "")
                     for v, ts in sorted(by_version.items()))


ARROW = ('<svg class="saved-arrow w-4 h-4 shrink-0 text-zinc-400 transition-transform" fill="none" stroke="currentColor" '
         'stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" '
         'd="M19 9l-7 7-7-7"/></svg>')


def fold(title, body, day=""):
    """A line that opens. What is inside is in the page either way, for search engines too."""
    attr = f' data-programme-day="{day}"' if day else ""
    return (f'        <details{attr} class="border-b border-cinema-800">\n'
            f'          <summary class="flex items-center justify-between gap-3 py-2.5 cursor-pointer font-semibold text-zinc-200 hover:text-white">'
            f'<span>{title}</span>{ARROW}</summary>\n{body}        </details>\n')


def programme_html(cid, times, base):
    """A cinema's week: a line per day, opening to its films and times."""
    by_day = defaultdict(lambda: defaultdict(list))
    for s in times.by_cinema.get(cid) or []:
        by_day[s["day"]][s["film"]].append(s)
    out = ""
    for day, films in sorted(by_day.items()):
        rows = "".join(
            f'            <li><a href="{base}{FILM_DIR}/{esc(fid)}/" class="text-zinc-200 hover:text-amber-400">{esc(times.titles[fid])}</a>: '
            f'<span class="tabular-nums">{times_text(shows)}</span></li>\n'
            for fid, shows in sorted(films.items(), key=lambda f: (min(s["time"] for s in f[1]), times.titles[f[0]].lower())))
        n = len(films)
        out += fold(f'{day_nl(day).capitalize()} <span class="font-normal text-zinc-400">· {n} {"film" if n == 1 else "films"}</span>',
                    f'          <ul class="pb-3 text-zinc-400 leading-relaxed max-sm:leading-9">\n{rows}          </ul>\n', day)
    return out


def film_times_html(fid, places, times):
    """Every showing of a film this week, per cinema; nothing for a film with hundreds of them."""
    shows = times.by_film.get(fid) or []
    if not shows or len(shows) > FILM_TIMES_MAX:
        return ""
    by_cinema = defaultdict(lambda: defaultdict(list))
    for s in shows:
        by_cinema[s["cinema"]][s["day"]].append(s)
    rows = ""
    for name, _, cs in places:
        for c in cs:
            days = sorted(by_cinema.get(c["id"], {}).items())
            versions = {s["version"] for _, day_shows in days for s in day_shows}
            only = VERSION_NL.get(next(iter(versions))) if len(versions) == 1 else None   # said once, not per day
            if days:
                rows += (f'            <li class="py-1.5"><span class="font-semibold text-zinc-200">{esc(c["name"])}, {esc(name)}</span>'
                         + (f" ({only})" if only else "") + ': <span class="tabular-nums">'
                         + " · ".join(f'<span class="text-zinc-300">{day_nl(day, short=True)}</span> {times_text(day_shows, not only)}'
                                      for day, day_shows in days) + "</span></li>\n")
    n = len(shows)
    return fold(f'Alle tijden deze week <span class="font-normal text-zinc-400">· {n} {"voorstelling" if n == 1 else "voorstellingen"}</span>',
                f'          <ul class="pb-3 text-zinc-400 leading-relaxed">\n{rows}          </ul>\n')


def town_section(town, towns, films, covered, times, kids=()):
    name = esc(town["name"])
    cards = []
    for c in town["cinemas"]:
        where = ", ".join(x for x in (c.get("address"), " ".join(x for x in (c.get("postcode"), c.get("city")) if x)) if x)
        status = ('<div class="text-xs mt-1 font-semibold text-emerald-400">Filmtijden op Bioscoopradar</div>'
                  if c["id"] in covered else
                  '<div class="text-xs mt-1 font-semibold text-zinc-400">Programma op de eigen website</div>')
        if c["id"] in covered:
            title = f'<a href="{esc(c["id"])}/" class="font-semibold text-white hover:text-amber-400">{esc(c["name"])}</a>'
        else:
            title = f'<span class="font-semibold text-white">{esc(c["name"])}</span>'
        site = (f' <a href="{esc(web_url(c))}" target="_blank" rel="noopener" class="text-xs text-zinc-400 hover:text-amber-400">website</a>'
                if web_url(c) else "")
        cards.append(f'          <li class="p-3.5 rounded-xl bg-cinema-900 border border-cinema-800">{title}{site}'
                     f'<div class="text-xs text-zinc-400 mt-0.5">{esc(where)}</div>{status}</li>')
    nearby = sorted(((km_between(town["lat"], town["lon"], o["lat"], o["lon"]), o) for o in towns if o is not town),
                    key=lambda x: (x[0], x[1]["slug"]))
    nearby = [(d, o) for d, o in nearby if d <= NEARBY_TOWNS_KM][:MAX_NEARBY]
    nearby_html = "\n".join(
        f'          <li><a href="../{o["slug"]}/" class="text-zinc-200 hover:text-amber-400">Bioscoop {esc(o["name"])}</a> '
        f'<span class="text-zinc-400 text-xs">{fmt_km(d)}</span></li>' for d, o in nearby)
    films_html = (f'        <h2 class="text-lg font-bold text-white mt-8 mb-3">Films deze week in en rond {name}</h2>\n'
                  f'        <p class="text-zinc-400 leading-relaxed max-sm:leading-9">{film_links(films, "../../")}</p>\n') if films else ""
    listed = [(c, programme_html(c["id"], times, "../../")) for c in town["cinemas"] if c["id"] in covered]
    listed = [(c, programme) for c, programme in listed if programme]
    if listed and len(listed) <= TOWN_PROGRAMME_CINEMAS:
        films_html = "".join(f'        <h2 class="text-lg font-bold text-white mt-8 mb-1">Programma van {esc(c["name"])} deze week</h2>\n{programme}'
                             for c, programme in listed) + times.updated_html() + films_html
    kids_html = (f'        <p class="mt-5"><a href="../../{KIDS_DIR}/?plaats={quote(town["name"])}" class="text-amber-400 hover:underline font-semibold">'
                 f'Kinderfilms in {name}</a></p>\n' if any(s["film"] in kids for c in town["cinemas"] for s in times.by_cinema.get(c["id"]) or []) else "")
    if any(s["english_subs"] for c in town["cinemas"] for s in times.by_cinema.get(c["id"]) or []):
        kids_html += (f'        <p class="{"mt-1.5" if kids_html else "mt-5"}"><a href="../../{SUBS_DIR}/?plaats={quote(town["name"])}" lang="en" '
                      f'class="text-amber-400 hover:underline font-semibold">Films with English subtitles in {name}</a></p>\n')
    return f"""  <section id="plaats-info" lang="nl" class="border-t border-cinema-800 bg-cinema-900/40">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 grid gap-8 lg:grid-cols-3 text-sm">
      <div class="lg:col-span-2">
        <h2 class="text-lg font-bold text-white mb-3">Bioscopen in {name}</h2>
        <ul class="grid sm:grid-cols-2 gap-3">
{chr(10).join(cards)}
        </ul>
{films_html}      </div>
      <div>
        <h2 class="text-lg font-bold text-white mb-3">Bioscopen in de buurt</h2>
        <ul class="space-y-1.5 max-sm:space-y-0 max-sm:leading-9">
{nearby_html}
        </ul>
{kids_html}        <p class="mt-5"><a href="../../#plaatsen" class="text-amber-400 hover:underline font-semibold">Alle plaatsen</a></p>
      </div>
    </div>
  </section>"""


def home_section(towns):
    links = "\n".join(
        f'        <li class="break-inside-avoid py-0.5 max-sm:py-2"><a href="{PAGES_DIR}/{t["slug"]}/" class="text-zinc-300 hover:text-amber-400">{esc(t["name"])}</a></li>'
        for t in sorted(towns, key=lambda t: t["name"].lower().lstrip("'")))
    return f"""  <section id="plaatsen" class="border-t border-cinema-800 bg-cinema-900/40">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 text-sm">
      <h2 class="text-lg font-bold text-white" data-i18n="townsTitle">Bioscopen per plaats</h2>
      <p class="mt-1"><a href="{KIDS_DIR}/" class="tap text-amber-400 hover:underline font-semibold" data-i18n="kidsPromo">Met kinderen naar de film? Bekijk alle kinderfilms, per leeftijd en per plaats</a></p>
      <p class="text-zinc-400 mt-1 mb-4" data-i18n="townsText">Alle bioscopen en filmtijden in een plaats, op één pagina.</p>
      <ul class="columns-2 sm:columns-3 lg:columns-6 gap-6">
{links}
      </ul>
    </div>
  </section>"""


def replace_marked(page, marker, content):
    start, end = f"<!--{marker}-->", f"<!--/{marker}-->"
    i, j = page.index(start), page.index(end)
    return page[:i] + start + "\n" + content + "\n  " + page[j:]


def replace_once(page, old, new):
    assert page.count(old) == 1, f"template changed: {old[:60]!r}"
    return page.replace(old, new)


def film_links(films, base):
    return " · ".join(f'<a href="{base}{FILM_DIR}/{esc(fid)}/" class="text-zinc-300 hover:text-amber-400">{esc(title)}</a>'
                      for fid, title in films)


def app_page(template, *, base, url, title, description, intro, section, preset, ld=None, image=None, under_intro="", lang="nl"):
    """The app (index.html) as a page of its own: its title and description, an h1 intro, a section of
    plain HTML in place of the home page's town list, and a preset that opens the app on this page."""
    page = template
    page = re.sub(r'  <script type="application/ld\+json" id="ld-site">.*?</script>\n', "", page, flags=re.S)   # the home page's own
    page = re.sub(r"<title>.*?</title>", f"<title>{esc(title)}</title>", page, count=1)
    for attr, value in (('name="description"', description), ('property="og:title"', title),
                        ('property="og:description"', description), ('property="og:url"', url)):
        page = re.sub(rf'<meta {attr} content="[^"]*" />', f'<meta {attr} content="{esc(value)}" />', page, count=1)
    if image:   # the preview picture when the link is shared (WhatsApp, social media)
        page = replace_once(page, f'<meta property="og:url" content="{esc(url)}" />',
                            f'<meta property="og:url" content="{esc(url)}" />\n  <meta property="og:image" content="{esc(image)}" />')
    page = re.sub(r'<link rel="canonical" href="[^"]*" />', f'<link rel="canonical" href="{url}" />', page, count=1)
    if ld:
        # "</" can't appear inside a script element.
        ld_json = json.dumps(ld, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        page = replace_once(page, "</head>", f'  <script type="application/ld+json">{ld_json}</script>\n</head>')
    # The page's own heading is its h1; the logo links home.
    page = replace_once(page, '<a href="./" class="flex items-center gap-2.5 sm:gap-3"', f'<a href="{base}" class="flex items-center gap-2.5 sm:gap-3"')
    page = replace_once(page, '<h1 class="text-lg sm:text-xl font-extrabold tracking-tight text-white">',
                        '<div class="text-lg sm:text-xl font-extrabold tracking-tight text-white">')
    page = replace_once(page, "</h1>", "</div>")
    nl = intro[lang]   # what the page says before any script runs
    if lang != "nl":
        page = replace_once(page, '<html lang="nl"', f'<html lang="{lang}"')
    page = replace_marked(page, "PAGE_INTRO",
                          f'    <div class="mb-3 sm:mb-5"><h1 id="pageIntroTitle" class="text-xl sm:text-3xl font-extrabold text-white tracking-tight">{esc(nl["title"])}</h1>'
                          f'<p id="pageIntroText" class="hidden sm:block text-sm text-zinc-400 mt-1 max-w-3xl">{esc(nl["text"])}</p>{under_intro}</div>')
    page = replace_marked(page, "TOWNS", section)
    # A JSON data block, not a script: the Content-Security-Policy allows no inline code.
    preset_json = json.dumps({"base": base, **preset, "intro": intro}, ensure_ascii=False).replace("</", "<\\/")
    page = replace_once(page, '<script src="app.js"></script>',
                        f'<script type="application/json" id="br-page">{preset_json}</script>\n  <script src="{base}app.js"></script>')
    page = replace_once(page, '<script src="assets/text-size.js"></script>',
                        f'<script src="{base}assets/text-size.js"></script>')
    page = replace_once(page, '<link rel="stylesheet" href="assets/site.css" />',
                        f'<link rel="stylesheet" href="{base}assets/site.css" />')
    page = replace_once(page, '<a href="privacy/"', f'<a href="{base}privacy/"')
    for folder in (KIDS_DIR, SUBS_DIR, WEEK_DIR, "over"):
        page = replace_once(page, f'<a href="{folder}/"', f'<a href="{base}{folder}/"')
    return page


def town_page(template, town, towns, cinemas, schedule, covered, times, kids=()):
    url = f"{SITE_URL}{PAGES_DIR}/{town['slug']}/"
    texts = town_texts(town, covered)
    return app_page(template, base="../../", url=url, title=texts["title"], description=texts["description"],
                    intro=texts["intro"], section=town_section(town, towns, films_near(town, cinemas, schedule), covered, times, kids),
                    preset={"slug": town["slug"], "place": {"label": town["name"], "lat": town["lat"], "lon": town["lon"]}},
                    ld=json_ld(town, url))


# ---------------------------------------------------------------- films

KIJKWIJZER_NL = {"AL": "Alle leeftijden"}


def film_facts(film):
    facts = []
    if film.get("year"):
        facts.append(str(film["year"]))
    if film.get("runtime"):
        facts.append(f'{film["runtime"]} min')
    if film.get("kijkwijzer"):
        facts.append(KIJKWIJZER_NL.get(film["kijkwijzer"], f'{film["kijkwijzer"]}+'))
    facts += [GENRES_NL.get(g, g) for g in film.get("genres") or []][:4]
    return facts


GENRES_NL = {"Action": "Actie", "Adventure": "Avontuur", "Animation": "Animatie", "Comedy": "Komedie",
             "Crime": "Misdaad", "Documentary": "Documentaire", "Drama": "Drama", "Family": "Familie",
             "Fantasy": "Fantasy", "History": "Geschiedenis", "Horror": "Horror", "Music": "Muziek",
             "Mystery": "Mysterie", "Romance": "Romantiek", "Science Fiction": "Sciencefiction",
             "Thriller": "Thriller", "War": "Oorlog", "Western": "Western", "Kids": "Kinderen"}


def film_places(fid, schedule, cinema_by_id):
    """[(town name, town slug, [cinemas])] where the film plays this week, biggest towns first."""
    ids = {row[1] for row in schedule.get("screenings", []) if row[0] == fid}
    by_town = defaultdict(list)
    for cid in ids:
        c = cinema_by_id.get(cid)
        if c and c.get("city"):
            by_town[TOWN_ALIASES.get(c["city"], c["city"])].append(c)
    places = [(name, slugify(name), sorted(cs, key=lambda c: c["name"].lower())) for name, cs in by_town.items()]
    return sorted(places, key=lambda p: (-len(p[2]), p[0].lower()))


def scores_html(r):
    parts = []
    if r.get("metacritic") is not None:
        parts.append(f'Metascore {r["metacritic"]}')
    if r.get("imdb") is not None:
        parts.append(f'IMDb {str(r["imdb"]).replace(".", ",")}')
    if r.get("rt") is not None:
        parts.append(f'Rotten Tomatoes {r["rt"]}%')
    if not parts:
        return ""
    return (f'        <p class="mt-3 text-zinc-300">{" · ".join(esc(x) for x in parts)} '
            f'<span class="text-zinc-400 text-xs">(via OMDb)</span></p>\n')


def film_texts(film, places):
    title = film.get("title") or ""
    towns = [p[0] for p in places]
    more = len(towns) - 3
    where = (f" in {', '.join(towns[:3])} en {more} andere {'plaats' if more == 1 else 'plaatsen'}" if more > 0
             else f" in {cinema_names_phrase(towns)}" if towns else "")
    n = sum(len(p[2]) for p in places)
    description = (f"Waar draait {title}? Filmtijden in {n} {'bioscoop' if n == 1 else 'bioscopen'}{where}, "
                   f"vandaag en deze week, met directe links naar kaartjes.")
    return {
        "title": f"{title} in de bioscoop: waar draait het? | Bioscoopradar",
        "description": description,
        "intro": {
            "nl": {"title": f"{title} in de bioscoop",
                   "text": f"Alle voorstellingen van {title}, de dichtstbijzijnde bioscoop eerst. Kies je plaats voor de bioscopen bij jou in de buurt."},
            "en": {"title": f"{title} in cinemas",
                   "text": f"Every screening of {title}, nearest cinema first. Choose your town to see the cinemas near you."},
        },
    }


def film_ld(film, url, image):
    data = {"@context": "https://schema.org", "@type": "Movie", "name": film.get("title"), "url": url}
    if film.get("originalTitle") and film["originalTitle"] != film.get("title"):
        data["alternateName"] = film["originalTitle"]
    if film.get("synopsis"):
        data["description"] = film["synopsis"]
    if film.get("runtime"):
        data["duration"] = f'PT{int(film["runtime"])}M'
    if film.get("genres"):
        data["genre"] = film["genres"]
    if film.get("year"):
        data["dateCreated"] = str(film["year"])
    if image:
        data["image"] = image
    return data


TRAILER_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def trailer_html(trailer):
    """A link to the trailer on YouTube. Nothing from YouTube loads on our page: only a visitor who clicks goes there."""
    if not TRAILER_ID.fullmatch(trailer or ""):
        return ""
    return (f'        <p class="mt-4"><a href="https://www.youtube.com/watch?v={trailer}" target="_blank" rel="noopener noreferrer" '
            f'class="inline-flex items-center gap-2 max-sm:min-h-[2.5rem] rounded-lg bg-cinema-800 hover:bg-cinema-700 px-3 py-2 font-semibold text-zinc-100">'
            f'<span aria-hidden="true">▶</span> Bekijk de trailer <span class="font-normal text-zinc-400">op YouTube</span></a></p>\n')


def film_section(film, places, rating, poster, trailer=None, all_times=""):
    title = esc(film.get("title") or "")
    facts = film_facts(film)
    poster_html = (f'<img src="../../{esc(poster)}" alt="Poster van {title}" width="360" height="540" loading="lazy" '
                   f'class="w-24 sm:w-40 rounded-xl ring-1 ring-white/10 shrink-0" />' if poster else "")
    about = "".join([
        f'        <p class="text-zinc-400">{esc(" · ".join(facts))}</p>\n' if facts else "",
        f'        <p class="mt-1 text-zinc-400 text-xs">Originele titel: {esc(film["originalTitle"])}</p>\n'
        if film.get("originalTitle") and film["originalTitle"] != film.get("title") else "",
        scores_html(rating) if rating else "",
        f'        <p class="mt-3 text-zinc-300 leading-relaxed max-w-2xl">{esc(film["synopsis"])}</p>\n' if film.get("synopsis") else "",
        trailer_html(trailer),
    ])
    rows = "\n".join(
        f'          <li><a href="../../{PAGES_DIR}/{slug}/" class="font-semibold text-zinc-200 hover:text-amber-400">{esc(name)}</a>: '
        + ", ".join(f'<a href="../../{PAGES_DIR}/{slug}/{esc(c["id"])}/" class="text-zinc-400 hover:text-amber-400">{esc(c["name"])}</a>' for c in cs)
        + "</li>" for name, slug, cs in places)
    return f"""  <section id="film-info" lang="nl" class="border-t border-cinema-800 bg-cinema-900/40">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 grid gap-8 lg:grid-cols-3 text-sm">
      <div class="lg:col-span-2 min-w-0">
        <div class="flex gap-4 sm:gap-5 items-start min-w-0">
        {poster_html}
        <div class="min-w-0 break-words">
        <h2 class="text-lg font-bold text-white mb-2">Over {title}</h2>
{about}        </div>
        </div>
{all_times}      </div>
      <div>
        <h2 class="text-lg font-bold text-white mb-3">Waar draait {title}?</h2>
        <ul class="space-y-1.5 max-sm:space-y-0 max-sm:leading-9">
{rows}
        </ul>
        <p class="mt-5"><a href="../../" class="text-amber-400 hover:underline font-semibold">Alle films</a></p>
      </div>
    </div>
  </section>"""


def film_page(template, fid, film, schedule, cinema_by_id, rating, poster, times, preview=None, trailer=None):
    url = f"{SITE_URL}{FILM_DIR}/{fid}/"
    places = film_places(fid, schedule, cinema_by_id)
    texts = film_texts(film, places)
    all_times = film_times_html(fid, places, times)
    all_times = f'        <div class="mt-5">\n{all_times}{times.updated_html()}        </div>\n' if all_times else times.updated_html()
    # The link preview: the poster's JPEG copy when there is one (WhatsApp shows no WebP).
    image = f"{SITE_URL}{preview or poster}" if poster else None
    return app_page(template, base="../../", url=url, title=texts["title"], description=texts["description"],
                    intro=texts["intro"], section=film_section(film, places, rating, poster, trailer, all_times),
                    preset={"film": fid}, ld=film_ld(film, url, image), image=image)


# ---------------------------------------------------------------- cinemas

def cinema_texts(c, town_name):
    name = c["name"]
    label = name if town_name.lower() in name.lower() else f"{name} {town_name}"
    return {
        "title": f"{label}: filmagenda en filmtijden | Bioscoopradar",
        "description": f"Wat draait er in {name} in {town_name}? Het programma van vandaag en deze week, "
                       f"met filmtijden en directe links naar kaartjes.",
        "intro": {
            "nl": {"title": f"{name}: filmagenda",
                   "text": f"Het programma van {name} in {town_name}, vandaag en de komende dagen. Tik op een voorstelling voor kaartjes."},
            "en": {"title": f"{name}: what's on",
                   "text": f"The programme of {name} in {town_name}, today and the coming days. Tap a screening for tickets."},
        },
    }


def cinema_ld(c, url):
    theater = {"@context": "https://schema.org", "@type": "MovieTheater", "name": c["name"], "url": url,
               "geo": {"@type": "GeoCoordinates", "latitude": c["lat"], "longitude": c["lon"]},
               "address": {"@type": "PostalAddress", "addressLocality": c["city"], "addressCountry": "NL"}}
    if c.get("address"):
        theater["address"]["streetAddress"] = c["address"]
    if c.get("postcode"):
        theater["address"]["postalCode"] = c["postcode"]
    if web_url(c):
        theater["sameAs"] = web_url(c)
    return theater


def cinema_events(c, theater, times, films_by_id):
    """The cinema's next showings as schema.org events, from the moment the times were collected."""
    now = times.updated.replace(tzinfo=None) if times.updated else None
    events = []
    for s in sorted(times.by_cinema.get(c["id"]) or [], key=lambda s: (s["day"], s["time"], s["film"])):
        start = datetime.fromisoformat(f'{s["day"]}T{s["time"]}')
        if now and start < now:
            continue
        film = films_by_id.get(s["film"]) or {}
        movie = {"@type": "Movie", "name": times.titles[s["film"]], "url": f'{SITE_URL}{FILM_DIR}/{s["film"]}/'}
        if film.get("runtime"):
            movie["duration"] = f'PT{int(film["runtime"])}M'
        event = {"@type": "ScreeningEvent", "name": f'{times.titles[s["film"]]} in {c["name"]}',
                 "startDate": start.replace(tzinfo=AMSTERDAM).isoformat(), "workPresented": movie,
                 "location": {k: theater[k] for k in ("@type", "@id", "name", "address")}}
        if s["version"] == "NL":
            event["inLanguage"] = "nl"
        if s["url"]:
            event["offers"] = {"@type": "Offer", "url": s["url"]}
        events.append(event)
        if len(events) == MAX_EVENTS:
            break
    return events


def cinema_section(c, town, films, others, times):
    name = esc(c["name"])
    where = ", ".join(x for x in (c.get("address"), " ".join(x for x in (c.get("postcode"), c.get("city")) if x)) if x)
    site = (f'        <p class="mt-1"><a href="{esc(web_url(c))}" target="_blank" rel="noopener" class="text-amber-400 hover:underline">'
            f'Website van {name}</a></p>\n' if web_url(c) else "")
    films_html = (f'        <h2 class="text-lg font-bold text-white mt-8 mb-3">Films deze week in {name}</h2>\n'
                  f'        <p class="text-zinc-400 leading-relaxed max-sm:leading-9">{film_links(films, "../../../")}</p>\n'
                  if films else f'        <p class="text-zinc-400 mt-6">Deze week staan er geen voorstellingen op het programma.</p>\n')
    programme = programme_html(c["id"], times, "../../../")
    if programme:
        films_html = f'        <h2 class="text-lg font-bold text-white mt-8 mb-1">Programma deze week</h2>\n{programme}{times.updated_html()}'
    others_html = "\n".join(
        f'          <li><a href="../{esc(o["id"])}/" class="text-zinc-200 hover:text-amber-400">{esc(o["name"])}</a></li>' for o in others)
    return f"""  <section id="bioscoop-info" lang="nl" class="border-t border-cinema-800 bg-cinema-900/40">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 grid gap-8 lg:grid-cols-3 text-sm">
      <div class="lg:col-span-2">
        <h2 class="text-lg font-bold text-white mb-2">{name}</h2>
        <p class="text-zinc-400">{esc(where)}</p>
{site}{films_html}      </div>
      <div>
        <h2 class="text-lg font-bold text-white mb-3">{"Andere bioscopen in " + esc(town["name"]) if others else "Bioscopen in de buurt"}</h2>
        <ul class="space-y-1.5 max-sm:space-y-0 max-sm:leading-9">
{others_html}
        </ul>
        <p class="mt-5"><a href="../" class="text-amber-400 hover:underline font-semibold">Alle bioscopen en films in {esc(town["name"])}</a></p>
      </div>
    </div>
  </section>"""


def cinema_page(template, c, town, schedule, covered, times):
    url = f"{SITE_URL}{PAGES_DIR}/{town['slug']}/{c['id']}/"
    texts = cinema_texts(c, town["name"])
    films_by_id = schedule.get("films", {})
    fids = {row[0] for row in schedule.get("screenings", []) if row[1] == c["id"]}
    films = sorted(((fid, films_by_id[fid].get("title") or fid) for fid in fids if fid in films_by_id and SAFE_ID.fullmatch(fid)),
                   key=lambda x: (x[1].lower(), x[0]))
    others = [o for o in town["cinemas"] if o["id"] != c["id"] and o["id"] in covered]
    ld = cinema_ld(c, url)
    events = cinema_events(c, {**ld, "@id": f"{url}#bioscoop"}, times, films_by_id)
    if events:
        theater = {"@id": f"{url}#bioscoop", **{k: v for k, v in ld.items() if k != "@context"}}
        ld = {"@context": "https://schema.org", "@graph": [theater, *events]}
    return app_page(template, base="../../../", url=url, title=texts["title"], description=texts["description"],
                    intro=texts["intro"], section=cinema_section(c, town, films, others, times),
                    preset={"cinema": c["id"]}, ld=ld)


# ---------------------------------------------------------------- children's films

# rijksoverheid.nl, schoolvakanties 2026-2027: (name, first day, last day, when). Add the next school year here;
# without a holiday near, the page is about "deze week".
HOLIDAYS = [
    ("kerstvakantie", "2026-12-19", "2027-01-03", "19 december 2026 t/m 3 januari 2027, in heel Nederland"),
    ("voorjaarsvakantie", "2027-02-13", "2027-02-28", "13 t/m 21 februari 2027 (regio Zuid) en 20 t/m 28 februari 2027 (regio Noord en Midden)"),
    ("meivakantie", "2027-04-24", "2027-05-09", "24 april t/m 2 mei 2027, bij veel scholen t/m 9 mei"),
    ("zomervakantie", "2027-07-10", "2027-09-05", "10 juli t/m 22 augustus 2027 (Noord), 17 juli t/m 29 augustus (Midden) en 24 juli t/m 5 september (Zuid)"),
]
HOLIDAYS_EN = {"kerstvakantie": "Christmas holidays", "voorjaarsvakantie": "spring holidays",
               "meivakantie": "May holidays", "zomervakantie": "summer holidays"}
HOLIDAY_AHEAD = timedelta(days=7)   # the week before, parents are already looking
KIDS_GROUPS = [("AL", "Voor alle leeftijden"), ("6", "Vanaf 6 jaar"), ("9", "Vanaf 9 jaar"), ("", "Zonder leeftijdsadvies")]


def is_kids_film(film):
    """Same rule as the app's "Kinderfilms" filter without an age (getFilteredMovies and suitsAge in app.js)."""
    age = str(film.get("kijkwijzer") or "")
    genres = {g.lower() for g in film.get("genres") or []}
    return age in ("", "AL", "6", "9") and bool(film.get("isKids") or (age and genres & {"family", "kids", "animation"}))


def holiday_at(day):
    return next((h for h in HOLIDAYS if date.fromisoformat(h[1]) - HOLIDAY_AHEAD <= day <= date.fromisoformat(h[2])), None)


def some_of(titles, most=5):
    """'A, B, C, D en 6 andere': big towns show much the same films, so not every title every time."""
    return ", ".join(titles) if len(titles) <= most else f"{', '.join(titles[:most - 1])} en {len(titles) - most + 1} andere"


def shorten(text, limit=190):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"


def kids_film_html(fid, film, shows, poster):
    title = esc(film.get("title") or fid)
    n = len({s["cinema"] for s in shows})
    versions = {s["version"] for s in shows}
    spoken = " en ".join(VERSION_NL[v] for v in ("NL", "OV") if v in versions)
    facts = [f'{film["runtime"]} min' if film.get("runtime") else "", spoken, f'in {n} {"bioscoop" if n == 1 else "bioscopen"}']
    picture = (f'<img src="../{esc(poster)}" alt="" width="360" height="540" loading="lazy" class="w-16 sm:w-20 h-auto rounded-lg ring-1 ring-white/10 shrink-0" />'
               if poster else '<span class="w-16 sm:w-20 aspect-[2/3] rounded-lg bg-cinema-800 shrink-0 flex items-center justify-center text-2xl" aria-hidden="true">🧸</span>')
    about = f'<p class="mt-1.5 text-zinc-300 leading-relaxed">{esc(shorten(film["synopsis"]))}</p>' if film.get("synopsis") else ""
    return (f'          <li class="flex gap-3.5 p-3.5 rounded-xl bg-cinema-900 border border-cinema-800 min-w-0">{picture}'
            f'<div class="min-w-0"><h4 class="font-semibold"><a href="../{FILM_DIR}/{esc(fid)}/" class="tap text-white hover:text-amber-400">{title}</a></h4>'
            f'<p class="text-xs text-zinc-400 mt-0.5">{esc(" · ".join(x for x in facts if x))}</p>{about}</div></li>')


def kids_page(template, films, kids, towns, times, poster_of):
    """kinderfilms/: the app with only children's films, and this week's films by age and by town in plain HTML."""
    url = f"{SITE_URL}{KIDS_DIR}/"
    order = sorted((f for f in kids if times.by_film.get(f)), key=lambda f: (-len(times.by_film[f]), times.titles[f].lower()))
    start = times.updated.date() if times.updated else None
    holiday = holiday_at(start) if start else None
    last_day = max((s["day"] for f in order for s in times.by_film[f]), default=None)
    label = f"{holiday[0]} {holiday[1][:4]}" if holiday else ""
    when = f"in de {holiday[0]}" if holiday else "deze week"

    by_town = []
    for t in towns:
        here = {s["film"] for c in t["cinemas"] for s in times.by_cinema.get(c["id"]) or []}
        if any(f in here for f in order):
            by_town.append((t["name"], [times.titles[f] for f in order if f in here]))
    by_town.sort(key=lambda x: x[0].lower().lstrip("'"))

    groups = ""
    for age, heading in KIDS_GROUPS:
        members = [f for f in order if str(films[f].get("kijkwijzer") or "") == age]
        if members:
            groups += (f'        <h3 class="font-bold text-amber-300 mt-6 mb-3">{heading}</h3>\n        <ul class="grid gap-3 md:grid-cols-2 lg:grid-cols-3">\n'
                       + "\n".join(kids_film_html(f, films[f], times.by_film[f], poster_of(f)[0]) for f in members) + "\n        </ul>\n")
    if not groups:
        groups = '        <p class="text-zinc-400">Er staan nu geen kinderfilms op het programma.</p>\n'
    town_rows = "\n".join(
        f'          <li class="break-inside-avoid py-1.5"><a href="?plaats={quote(name)}" class="tap font-semibold text-zinc-200 hover:text-amber-400">{esc(name)}</a>'
        f'<span class="block text-zinc-400">{esc(some_of(titles))}</span></li>' for name, titles in by_town)
    know = [f'De {holiday[0]} is van {holiday[3]}.' if holiday else "",
            f"Je ziet hier de voorstellingen tot en met {day_nl(last_day)}. Bioscopen maken hun programma per week bekend; nieuwe dagen komen er vanzelf bij." if last_day else "",
            "De leeftijd is die van Kijkwijzer, zoals de bioscoop hem opgeeft. “Alle leeftijden” zegt dat een film niet schadelijk is, niet dat een peuter hem al kan volgen.",
            "Let bij kleine kinderen op “Nederlands gesproken”: van sommige films draait ook de ondertitelde versie."]
    section = f"""  <section id="kinderfilms-info" lang="nl" class="border-t border-cinema-800 bg-cinema-900/40">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 text-sm">
        <h2 class="text-lg font-bold text-white">Welke kinderfilms draaien er {when}?</h2>
{groups}{times.updated_html()}        <h2 class="text-lg font-bold text-white mt-10 mb-1">Kinderfilms per plaats</h2>
        <p class="text-zinc-400 mb-3">Tik op je plaats voor de filmtijden en kaartjes.</p>
        <ul class="sm:columns-2 lg:columns-3 gap-8">
{town_rows}
        </ul>
        <h2 class="text-lg font-bold text-white mt-10 mb-3">Goed om te weten</h2>
        <ul class="list-disc pl-5 space-y-1.5 text-zinc-300 leading-relaxed max-w-3xl">
{chr(10).join(f"          <li>{esc(k)}</li>" for k in know if k)}
        </ul>
        <p class="mt-6"><a href="../" class="tap text-amber-400 hover:underline font-semibold">Alle films, ook voor volwassenen</a></p>
    </div>
  </section>"""
    en_when = f"in the {HOLIDAYS_EN[holiday[0]]}" if holiday else "this week"
    intro = {"nl": {"title": f"Kinderfilms in de bioscoop{': ' + label if label else ''}",
                    "text": f"Alle kinderfilms {when}, met filmtijden en kaartjes bij jou in de buurt. Kies je plaats en hoe oud je kind is."},
             "en": {"title": f"Kids films in Dutch cinemas {en_when}",
                    "text": f"Every kids film {en_when}, with showtimes and tickets near you. Choose your town and your child's age."}}
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": intro["nl"]["title"], "url": url,
          "itemListElement": [{"@type": "ListItem", "position": i, "name": times.titles[f], "url": f"{SITE_URL}{FILM_DIR}/{f}/"}
                              for i, f in enumerate(order, 1)]}
    preview = next((poster_of(f)[1] for f in order if poster_of(f)[1]), None)
    n_towns = len(by_town)
    return app_page(template, base="../", url=url, title=f"Kinderfilms in de bioscoop{' ' + when if holiday else ''}: alle filmtijden | Bioscoopradar",
                    description=(f"Welke kinderfilms draaien er {when}? {len(order)} films in {n_towns} {'plaats' if n_towns == 1 else 'plaatsen'}, met leeftijd, "
                                 f"filmtijden en directe links naar kaartjes. Kies je plaats en hoe oud je kind is."),
                    intro=intro, section=section, preset={"kids": True}, ld=ld, image=f"{SITE_URL}{preview}" if preview else None,
                    under_intro='<div id="pageAges" class="page-ages mt-2 min-h-[2.5rem] flex items-center"></div>')


# ---------------------------------------------------------------- English subtitles

WEEKDAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LANGUAGES_EN = {"ar": "Arabic", "cn": "Cantonese", "cs": "Czech", "da": "Danish", "de": "German", "el": "Greek", "en": "English",
                "es": "Spanish", "fa": "Persian", "fi": "Finnish", "fr": "French", "he": "Hebrew", "hi": "Hindi", "hr": "Croatian",
                "hu": "Hungarian", "is": "Icelandic", "it": "Italian", "ja": "Japanese", "ko": "Korean", "lv": "Latvian",
                "ml": "Malayalam", "nl": "Dutch", "no": "Norwegian", "pl": "Polish", "pt": "Portuguese", "ro": "Romanian",
                "ru": "Russian", "sv": "Swedish", "th": "Thai", "tr": "Turkish", "uk": "Ukrainian", "zh": "Chinese"}
OFFICIAL_EN = {"Den Haag": "The Hague (Den Haag)"}


def day_en(day):
    d = date.fromisoformat(day)
    return f"{WEEKDAYS_EN[d.weekday()]} {d.day} {MONTHS_EN[d.month - 1]}"


def count_en(n, one, more=None):
    return f"{n} {one if n == 1 else more or one + 's'}"


def subs_page(template, films, towns, times, poster_of):
    """english-subtitles/: the app with only showings the cinema says have English subtitles, and all of
    them in plain HTML. In English: the people it is for don't read Dutch."""
    url = f"{SITE_URL}{SUBS_DIR}/"
    by_film = defaultdict(list)
    for fid, shows in times.by_film.items():
        for s in shows:
            if s["english_subs"]:
                by_film[fid].append(s)
    order = sorted(by_film, key=lambda f: (-len(by_film[f]), times.titles[f].lower()))
    cinemas = {s["cinema"] for f in order for s in by_film[f]}

    cards = ""
    for f in order:
        film, shows = films[f], by_film[f]
        poster = poster_of(f)[0]
        picture = (f'<img src="../{esc(poster)}" alt="" width="360" height="540" loading="lazy" class="w-14 h-auto rounded-lg ring-1 ring-white/10 shrink-0" />'
                   if poster else '<span class="w-14 aspect-[2/3] rounded-lg bg-cinema-800 shrink-0" aria-hidden="true"></span>')
        # What the cinemas' own listing says is spoken. (TMDB's "original language" can be the producer's.)
        spoken = ", ".join(LANGUAGES_EN[x] for x in (film.get("spoken") or [])[:3] if x in LANGUAGES_EN)
        facts = [f"in {spoken}" if spoken else "", f'{film["runtime"]} min' if film.get("runtime") else "",
                 count_en(len(shows), "showing"), count_en(len({s["cinema"] for s in shows}), "cinema")]
        cards += (f'          <li class="flex gap-3.5 p-3.5 rounded-xl bg-cinema-900 border border-cinema-800 min-w-0">{picture}<div class="min-w-0">'
                  f'<h3 class="font-semibold"><a href="../{FILM_DIR}/{esc(f)}/" class="tap text-white hover:text-amber-400">{esc(times.titles[f])}</a></h3>'
                  f'<p class="text-xs text-zinc-400 mt-0.5">{esc(" · ".join(x for x in facts if x))}</p></div></li>\n')

    by_town = ""
    places = []
    for t in towns:
        rows = ""
        for c in t["cinemas"]:
            shows = [s for s in times.by_cinema.get(c["id"]) or [] if s["english_subs"]]
            if not shows:
                continue
            per_film = defaultdict(lambda: defaultdict(list))
            for s in shows:
                per_film[s["film"]][s["day"]].append(s["time"])
            lines = "".join(
                f'              <li><a href="../{FILM_DIR}/{esc(f)}/" class="text-zinc-200 hover:text-amber-400">{esc(times.titles[f])}</a>: <span class="tabular-nums">'
                + "; ".join(f'{day_en(d)} {", ".join(sorted(set(ts)))}' for d, ts in sorted(days.items())) + "</span></li>\n"
                for f, days in sorted(per_film.items(), key=lambda x: times.titles[x[0]].lower()))
            rows += (f'            <h4 class="mt-2"><a href="../{PAGES_DIR}/{t["slug"]}/{esc(c["id"])}/" class="tap font-semibold text-zinc-200 hover:text-amber-400">{esc(c["name"])}</a></h4>\n'
                     f'            <ul class="pb-2 text-zinc-400 leading-relaxed max-sm:leading-9">\n{lines}            </ul>\n')
        if rows:
            n = len([1 for c in t["cinemas"] for s in times.by_cinema.get(c["id"]) or [] if s["english_subs"]])
            places.append((n, t["name"], rows))
    for n, name, rows in sorted(places, key=lambda p: (-p[0], p[1])):
        by_town += fold(f'{esc(OFFICIAL_EN.get(name, name))} <span class="font-normal text-zinc-400">· {count_en(n, "showing")}</span>',
                        f'          <div class="pb-3">\n            <p><a href="?plaats={quote(name)}" class="tap text-amber-400 hover:underline">Show these with ticket links</a></p>\n{rows}          </div>\n')
    updated = (f'        <p class="mt-3 text-zinc-400 text-xs">Showtimes collected on <time datetime="{times.updated.isoformat(timespec="minutes")}">{day_en(times.updated.date().isoformat())} '
               f'{times.updated.year}, {times.updated:%H:%M}</time> (Dutch time). Check with the cinema before you go.</p>\n' if times.updated else "")
    know = ["Films in English don’t need this page: cinemas in the Netherlands show them in English, with Dutch subtitles. The exception is children’s films, which are often dubbed: look for “Original language (OV)”.",
            "We only list a showing when the cinema itself says it has English subtitles. Some cinemas don’t say so in their listings, so there may be more. If you’re not sure, ask the cinema.",
            "The same film can have English subtitles at one time and Dutch subtitles at another, so check the time as well as the film."]
    listing = (f'        <ul class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">\n{cards}        </ul>\n{updated}'
               f'        <h2 class="text-lg font-bold text-white mt-10 mb-1">Showtimes by city</h2>\n{by_town}' if order else
               '        <p class="text-zinc-400">No cinema lists a showing with English subtitles right now.</p>\n')
    section = f"""  <section id="subtitles-info" lang="en" class="border-t border-cinema-800 bg-cinema-900/40">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 text-sm">
        <h2 class="text-lg font-bold text-white mb-3">Films with English subtitles this week</h2>
{listing}        <h2 class="text-lg font-bold text-white mt-10 mb-3">Good to know</h2>
        <ul class="list-disc pl-5 space-y-1.5 text-zinc-300 leading-relaxed max-w-3xl">
{chr(10).join(f"          <li>{esc(k)}</li>" for k in know)}
        </ul>
        <p class="mt-6"><a href="../?lang=en" class="tap text-amber-400 hover:underline font-semibold">All films in Dutch cinemas</a></p>
    </div>
  </section>"""
    intro = {"en": {"title": "Films with English subtitles in Dutch cinemas",
                    "text": "Foreign-language and Dutch films you can follow in English, with showtimes and tickets near you. Choose your town to start."},
             "nl": {"title": "Films met Engelse ondertiteling",
                    "text": "Voorstellingen met Engelse ondertiteling, met filmtijden en kaartjes bij jou in de buurt. Kies je plaats."}}
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": intro["en"]["title"], "url": url, "inLanguage": "en",
          "itemListElement": [{"@type": "ListItem", "position": i, "name": times.titles[f], "url": f"{SITE_URL}{FILM_DIR}/{f}/"}
                              for i, f in enumerate(order, 1)]}
    big = [OFFICIAL_EN.get(p[1], p[1]).split(" (")[0] for p in sorted(places, key=lambda p: (-p[0], p[1]))[:3]]
    where = f", in {', '.join(big)} and elsewhere" if len(places) > 3 else ""
    return app_page(template, base="../", url=url, title="Films with English subtitles in the Netherlands: showtimes | Bioscoopradar",
                    description=(f"Cinema showings with English subtitles this week: {count_en(len(order), 'film')} at {count_en(len(cinemas), 'cinema')}{where}. "
                                 f"Showtimes and direct ticket links, free and without ads."),
                    intro=intro, section=section, preset={"subs": True, "lang": "en"}, ld=ld, lang="en")


# ---------------------------------------------------------------- The film week in numbers

NOT_FILMS = re.compile(r"\b(audiotour|maak je eigen)\b", re.I)   # in a cinema's programme, but no film: a tour, a workshop


def num_nl(n):
    return f"{n:,}".replace(",", ".")


def count_nl(n, one, more):
    return f"{num_nl(n)} {one if n == 1 else more}"


def length_nl(minutes):
    h, m = divmod(minutes, 60)
    return " en ".join(x for x in (f"{h} uur" if h else "", count_nl(m, "minuut", "minuten") if m else "") if x)


def period_nl(first, last):
    """'25 t/m 31 december 2026', '28 december 2026 t/m 3 januari 2027'."""
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    if a == b:
        return f"{a.day} {MONTHS[a.month - 1]} {a.year}"
    start = str(a.day) + (f" {MONTHS[a.month - 1]}" if a.month != b.month else "") + (f" {a.year}" if a.year != b.year else "")
    return f"{start} t/m {b.day} {MONTHS[b.month - 1]} {b.year}"


def week_figures(films, towns, times):
    """What the cinemas we have times for show in seven days, from the day the times were collected."""
    first = times.updated.date() if times.updated else min((date.fromisoformat(s["day"]) for x in times.by_film.values() for s in x), default=None)
    until = (first + timedelta(days=7)).isoformat() if first else ""
    town_of = {c["id"]: t for t in towns for c in t["cinemas"]}
    by_film = {}
    for fid, shows in times.by_film.items():
        shows = [s for s in shows if first.isoformat() <= s["day"] < until and s["cinema"] in town_of]
        if shows and not NOT_FILMS.search(times.titles[fid]):
            by_film[fid] = shows
    all_shows = [s for shows in by_film.values() for s in shows]
    cinemas, per_town, per_day = defaultdict(set), defaultdict(set), defaultdict(int)
    for s in all_shows:
        cinemas[s["cinema"]].add(s["film"])
        per_town[town_of[s["cinema"]]["slug"]].add(s["film"])
        per_day[s["day"]] += 1
    most = lambda sizes, name: sorted(sizes, key=lambda k: (-sizes[k], name(k).lower()))
    n_shows = {f: len(x) for f, x in by_film.items()}
    n_town = {k: len(v) for k, v in per_town.items()}
    n_cinema = {k: len(v) for k, v in cinemas.items()}
    names = {c["id"]: c["name"] for t in towns for c in t["cinemas"]}
    known = [s for s in all_shows if s["version"] in ("NL", "OV")]
    return {
        "days": sorted(per_day), "shows": len(all_shows), "by_film": by_film, "town_of": town_of, "names": names,
        "cinemas": n_cinema, "towns": n_town, "per_day": per_day,
        "top_films": most(n_shows, times.titles.get), "n_shows": n_shows,
        "top_towns": most(n_town, {t["slug"]: t["name"] for t in towns}.get),
        "top_cinemas": most(n_cinema, names.get),
        "only": {f for f, x in by_film.items() if len({s["cinema"] for s in x}) == 1},
        "dutch": sum(s["version"] == "NL" for s in known) / len(known) if known else None,
        "years": {f: int(films[f]["year"]) for f in by_film if str(films[f].get("year") or "").isdigit()},
        "lengths": {f: films[f]["runtime"] for f in by_film if isinstance(films[f].get("runtime"), int)},
    }


def bar_row(label, value, share, note=""):
    """A name with its number, and a bar under it. An SVG: the site's CSP allows no style attributes."""
    note = f' <span class="text-zinc-400">{note}</span>' if note else ""
    return (f'          <li class="py-2"><div class="flex items-baseline justify-between gap-3"><span class="min-w-0">{label}{note}</span><span class="tabular-nums font-semibold text-white shrink-0">{value}</span></div>'
            f'<svg class="mt-1.5 w-full h-1.5 rounded-r text-amber-500" viewBox="0 0 100 1" preserveAspectRatio="none" aria-hidden="true">'
            f'<rect width="{max(share * 100, 1):.1f}" height="1" fill="currentColor"/></svg></li>\n')


def week_page(films, towns, n_all, no_chain, times, poster_of):
    """filmweek/: figures and lists to read, share or quote. A page of its own without the app, like over/."""
    w = week_figures(films, towns, times)
    url = f"{SITE_URL}{WEEK_DIR}/"
    town_name = {t["slug"]: t["name"] for t in towns}
    film = lambda f, cls="text-zinc-200 hover:text-amber-400": f'<a href="../{FILM_DIR}/{esc(f)}/" class="tap {cls}">{esc(times.titles[f])}</a>'
    h2 = lambda text, extra="": f'      <h2 class="text-lg font-bold text-white mt-10 mb-1"{extra}>{text}</h2>\n'
    lead = lambda text: f'      <p class="text-zinc-400 mb-3">{text}</p>\n'
    n_films, only = len(w["by_film"]), w["only"]
    if not n_films:
        title, description = "De filmweek in cijfers | Bioscoopradar", "Wat er deze week in de Nederlandse bioscopen draait, in cijfers."
        period, body, preview = "", '      <p class="text-zinc-400 mt-4">Er staan nu geen voorstellingen op het programma.</p>\n', None
    else:
        period = period_nl(w["days"][0], w["days"][-1])
        top = w["top_films"][:10]
        top_share = round(100 * sum(w["n_shows"][f] for f in top) / w["shows"])
        tiles = "".join(
            f'        <div class="flex flex-col-reverse justify-end p-3.5 rounded-xl bg-cinema-900 border border-cinema-800"><dt class="text-xs text-zinc-400">{name}</dt>'
            f'<dd class="text-2xl font-extrabold text-white">{num_nl(n)}</dd></div>\n'
            for name, n in (("verschillende films", n_films), ("voorstellingen", w["shows"]), ("bioscopen", len(w["cinemas"])), ("plaatsen", len(w["towns"]))))
        body = f'      <dl class="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-5">\n{tiles}      </dl>\n'

        body += h2("Meest vertoond")
        body += lead(f"De tien films met de meeste voorstellingen zijn samen goed voor {top_share}% van alle voorstellingen.") if n_films > 10 else ""
        body += '      <ol class="grid sm:grid-cols-2 gap-x-8">\n' + "".join(
            bar_row(film(f), num_nl(w["n_shows"][f]), w["n_shows"][f] / w["n_shows"][top[0]],
                    f'in {count_nl(len({s["cinema"] for s in w["by_film"][f]}), "bioscoop", "bioscopen")}') for f in top) + "      </ol>\n"

        if only:
            by_town = defaultdict(list)
            for f in only:
                by_town[w["town_of"][w["by_film"][f][0]["cinema"]]["slug"]].append(f)
            body += h2("Maar in één bioscoop te zien", ' id="nergens-anders"')
            body += lead(f"{count_nl(len(only), 'film draait', 'films draaien')} deze week in maar één van de bioscopen waarvan we de tijden hebben. Klassiekers, documentaires, "
                         "bijzondere vertoningen: hier vind je ze per plaats.")
            groups = sorted(([town_name[k], fs] for k, fs in by_town.items() if len(fs) >= 3), key=lambda g: (-len(g[1]), g[0].lower()))
            small = [f for fs in by_town.values() if len(fs) < 3 for f in fs]   # one line to open, not thirty
            for name, members in groups + ([["Andere plaatsen" if groups else "Alle plaatsen", small]] if small else []):
                lines = ""
                for f in sorted(members, key=lambda f: times.titles[f].lower()):
                    shows = sorted(w["by_film"][f], key=lambda s: (s["day"], s["time"]))
                    c = shows[0]["cinema"]
                    town = w["town_of"][c]
                    where = "" if name == town["name"] or town["name"] in w["names"][c] else f' in {esc(town["name"])}'
                    moments = sorted({(s["day"], s["time"]) for s in shows})
                    when = f'{day_nl(moments[0][0], short=True)} {moments[0][1]}' if len(moments) == 1 else f'{len(moments)} keer, vanaf {day_nl(moments[0][0], short=True)}'
                    year = f' ({w["years"][f]})' if f in w["years"] else ""
                    lines += (f'            <li class="py-1.5">{film(f, "font-semibold text-zinc-200 hover:text-amber-400")}<span class="text-zinc-400">{year}</span>'
                              f'<span class="block text-zinc-400"><a href="../{PAGES_DIR}/{town["slug"]}/{esc(c)}/" class="hover:text-amber-400">{esc(w["names"][c])}</a>{where} · {when}</span></li>\n')
                body += fold(f'{esc(name)} <span class="font-normal text-zinc-400">· {count_nl(len(members), "film", "films")}</span>',
                             f'          <ul class="pb-3 sm:columns-2 gap-8">\n{lines}          </ul>\n')

        top_t = w["top_towns"][:10]
        body += h2("Waar kun je het meest kiezen?") + lead("De plaatsen met de meeste verschillende films.")
        body += '      <ol class="grid sm:grid-cols-2 gap-x-8">\n' + "".join(
            bar_row(f'<a href="../{PAGES_DIR}/{k}/" class="tap text-zinc-200 hover:text-amber-400">{esc(town_name[k])}</a>', num_nl(w["towns"][k]),
                    w["towns"][k] / w["towns"][top_t[0]]) for k in top_t) + "      </ol>\n"

        facts = []
        best = w["top_cinemas"][0]
        facts.append(f'<strong class="text-white">Meeste films onder één dak:</strong> <a href="../{PAGES_DIR}/{w["town_of"][best]["slug"]}/{esc(best)}/" class="tap text-amber-400 hover:underline">{esc(w["names"][best])}</a> '
                     f'laat er {num_nl(w["cinemas"][best])} zien.')
        if w["years"]:
            old = min(w["years"], key=lambda f: (w["years"][f], times.titles[f]))
            before = sum(y < 2000 for y in w["years"].values())
            facts.append(f'<strong class="text-white">Oudste film:</strong> {film(old, "text-amber-400 hover:underline")} uit {w["years"][old]}.'
                         + (f' In totaal {count_nl(before, "film", "films")} van vóór 2000.' if before > 1 else ""))
        if w["lengths"]:
            long = max(w["lengths"], key=lambda f: (w["lengths"][f], times.titles[f]))
            facts.append(f'<strong class="text-white">Langste zit:</strong> {film(long, "text-amber-400 hover:underline")}, {length_nl(w["lengths"][long])}.')
        if w["dutch"] is not None:
            facts.append(f'<strong class="text-white">Nederlands gesproken:</strong> ongeveer {round(100 * w["dutch"])}% van de voorstellingen, veel daarvan kinderfilms. De rest draait in de originele taal, meestal met ondertiteling.')
        if len(w["days"]) > 1:
            busy = max(w["per_day"], key=lambda d: (w["per_day"][d], d))
            facts.append(f'<strong class="text-white">Drukste dag:</strong> {day_nl(busy)}, met {num_nl(w["per_day"][busy])} voorstellingen.')
        body += h2("Opvallend") + '      <ul class="list-disc pl-5 space-y-1.5 text-zinc-300 leading-relaxed">\n' + "".join(f"        <li>{x}</li>\n" for x in facts) + "      </ul>\n"

        missing = f" Zo ontbreekt {no_chain}." if no_chain else ""
        know = [f"We tellen de {num_nl(len(w['cinemas']))} bioscopen en filmhuizen waarvan we voor deze dagen filmtijden hebben. In ons overzicht staan er {num_nl(n_all)}.{missing}",
                "Het gaat om geplande voorstellingen, niet om bezoekers of verkochte kaartjes.",
                "Bioscopen maken hun programma per week bekend. Voor de laatste dagen komen er vaak nog voorstellingen bij.",
                "De cijfers worden elke nacht opnieuw berekend, voor vandaag en de zes dagen erna."]
        body += (h2("Goed om te weten") + '      <ul class="list-disc pl-5 space-y-1.5 text-zinc-300 leading-relaxed">\n' + "".join(f"        <li>{esc(k)}</li>\n" for k in know) + "      </ul>\n"
                 + '      <p class="mt-4 text-zinc-300 leading-relaxed">Wil je deze cijfers gebruiken in een artikel of bericht? Dat mag, graag met een link naar bioscoopradar.nl/filmweek. '
                   'Heb je een vraag, mail dan naar <a href="mailto:info@bioscoopradar.nl" class="tap text-amber-400 hover:underline">info@bioscoopradar.nl</a>.</p>\n')
        body += times.updated_html().replace("        <p", "      <p", 1)
        body += (f'      <section id="english" lang="en" class="mt-10 pt-6 border-t border-cinema-800">\n        <h2 class="text-lg font-bold text-white mb-1">In English</h2>\n'
                 f'        <p class="text-zinc-300 leading-relaxed">From {day_en(w["days"][0])} to {day_en(w["days"][-1])}, the {count_en(len(w["cinemas"]), "cinema")} we have showtimes for show {count_en(n_films, "different film")} '
                 f'in {w["shows"]:,} showings. {count_en(len(only), "film")} can be seen at only one of them. These are scheduled showings, not visitor numbers. '
                 f'Looking for something to watch? See <a href="../{SUBS_DIR}/" class="tap text-amber-400 hover:underline">films with English subtitles</a> or <a href="../?lang=en" class="tap text-amber-400 hover:underline">all films</a>.</p>\n      </section>\n')
        title = "De filmweek in cijfers: wat draait er in de bioscoop? | Bioscoopradar"
        description = (f"{num_nl(n_films)} films en {num_nl(w['shows'])} voorstellingen, {period}. De meest vertoonde films, de plaatsen met de meeste keuze "
                       f"en {count_nl(len(only), 'film die', 'films die')} maar in één bioscoop {'draait' if len(only) == 1 else 'draaien'}.")
        preview = next((poster_of(f)[1] for f in w["top_films"] if poster_of(f)[1]), None)
    image = f'\n  <meta property="og:image" content="{SITE_URL}{esc(preview)}" />' if preview else ""
    return f"""<!DOCTYPE html>
<html lang="nl" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src https://bioscoopradar.goatcounter.com; object-src 'none'; base-uri 'self'; form-action 'none'" />
  <meta name="referrer" content="strict-origin-when-cross-origin" />
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}" />
  <link rel="canonical" href="{url}" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="De filmweek in cijfers" />
  <meta property="og:description" content="{esc(description)}" />
  <meta property="og:url" content="{url}" />{image}
  <link rel="icon" href="../assets/icons/icon-192.png" />
  <script src="../assets/text-size.js"></script>
  <script src="../assets/count.js" defer></script>
  <link rel="stylesheet" href="../assets/site.css" />
</head>
<body class="font-sans min-h-screen">
  <header class="border-b border-cinema-800/80 bg-cinema-950">
    <div class="max-w-3xl mx-auto px-4 sm:px-6 py-4 flex items-center justify-between gap-4">
      <a href="../" class="text-xl font-extrabold tracking-tight text-white">Bioscoop<span class="text-amber-400">radar</span></a>
      <a href="../" class="tap text-sm text-amber-400 hover:underline font-semibold">Films bij jou in de buurt</a>
    </div>
  </header>

  <main class="max-w-3xl mx-auto px-4 sm:px-6 py-8 text-sm">
      <h1 class="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">De filmweek in cijfers</h1>
      <p class="mt-1 text-zinc-400">Wat er in de Nederlandse bioscopen en filmhuizen draait{f", {period}" if period else ""}</p>
{body}  </main>

  <footer class="border-t border-cinema-800/80 py-6 text-xs text-zinc-400">
    <div class="max-w-3xl mx-auto px-4 sm:px-6">
      <a href="../" class="tap text-amber-400 hover:underline">Naar Bioscoopradar</a> · <a href="../over/" class="tap text-amber-400 hover:underline">Over deze site</a> · <a href="../privacy/" class="tap text-amber-400 hover:underline">Privacy en cookies</a>
    </div>
  </footer>
</body>
</html>
"""


def test_page():
    """proef/ was the test version with posters; posters are now on every page, so it sends
    visitors who still have the link to the home page."""
    return """<!DOCTYPE html>
<html lang="nl">
<head>
  <meta charset="UTF-8" />
  <meta name="robots" content="noindex" />
  <meta http-equiv="refresh" content="0; url=../" />
  <link rel="canonical" href="https://bioscoopradar.nl/" />
  <title>Bioscoopradar</title>
</head>
<body>
  <p>De filmposters staan nu op de gewone site: <a href="../">bioscoopradar.nl</a>.</p>
</body>
</html>
"""


_ASSET = re.compile(r'((?:\.\./)*(app\.js|assets/site\.css|assets/text-size\.js|assets/count\.js))(?:\?v=[0-9a-f]+)?"')


def asset_versions(root):
    """A short hash of app.js and assets/site.css, so a changed file gets a new URL and browsers
    fetch it at once instead of using the copy they keep (GitHub Pages lets them keep it 10 minutes)."""
    # app.js passes its own version on to the scripts it loads later, so those count too.
    parts = {"app.js": ["app.js", "assets/transfer.js", "assets/vendor/qrcode.js"], "assets/site.css": ["assets/site.css"],
             "assets/text-size.js": ["assets/text-size.js"], "assets/count.js": ["assets/count.js"]}
    return {name: hashlib.sha1(b"".join((Path(root) / f).read_bytes() for f in files if (Path(root) / f).exists())).hexdigest()[:10]
            for name, files in parts.items() if (Path(root) / name).exists()}


def unversioned(page):
    return _ASSET.sub(r'\1"', page)


def versioned(page, versions):
    return _ASSET.sub(lambda m: f'{m.group(1)}?v={versions[m.group(2)]}"' if m.group(2) in versions else m.group(0), page)


def write_if_changed(target, text):
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_text() != text:
        target.write_text(text)


def remove_dirs_except(folder, keep):
    if folder.exists():
        for d in folder.iterdir():
            if d.is_dir() and d.name not in keep:
                shutil.rmtree(d)


def redirect_page(target_url, title):
    """A merged film's old address ('/film/la-la-land-10th-anniversary/'): sends the visitor to the film's
    page. A meta refresh, because the site's CSP allows no inline script; search engines treat it as a move."""
    t, u = html.escape(title or ""), html.escape(target_url)
    return (f'<!DOCTYPE html>\n<html lang="nl">\n<head>\n<meta charset="utf-8">\n<title>{t} | Bioscoopradar</title>\n'
            f'<meta name="robots" content="noindex">\n<link rel="canonical" href="{u}">\n'
            f'<meta http-equiv="refresh" content="0; url={u}">\n</head>\n'
            f'<body><p><a href="{u}">{t}</a></p></body>\n</html>\n')


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, ValueError):
        return default


def llms_txt(towns, covered, n_films, times, no_chain):
    """A plain description of the site for AI tools (https://llmstxt.org)."""
    biggest = sorted(towns, key=lambda t: (-sum(c["id"] in covered for c in t["cinemas"]), t["name"]))[:12]
    n_cinemas = sum(c["id"] in covered for t in towns for c in t["cinemas"])
    when = f" Last collected: {times.updated:%Y-%m-%d %H:%M} (Dutch time)." if times.updated else ""
    links = "\n".join(f'- [Bioscoop {t["name"]}]({SITE_URL}{PAGES_DIR}/{t["slug"]}/)' for t in biggest)
    # Only what a reader can check, and what is missing: no praise.
    missing = f"No times yet for {no_chain.replace(' en ', ' and ')}: send people to their own site. " if no_chain else ""
    return f"""# Bioscoopradar

> Dutch cinema listings: which films play near you, in the {len(towns)} towns in the Netherlands that have a cinema, with showtimes and direct ticket links. Free, no ads, no cookies, no account. In Dutch, with an English switch.

Bioscoopradar (Dutch for "cinema radar") covers {n_cinemas} cinemas, from Pathé and Vue to independent film houses, and {n_films} films this week. Showtimes come from the cinemas' own programmes and are normally collected once a day.{when} Each page says when its times were collected. Programmes can change: the cinema's own site decides.

## Good for

- "What can I see near me tonight?": one list for a town or postcode, chains and film houses together, by start time, with ticket links
- Only the cinemas in one town, or everything within a distance: {SITE_URL}?plaats=Utrecht&km=alleen or {SITE_URL}?plaats=Utrecht&km=5 (km can be 1, 3, 5, 10, 15, 25, 50 or 100; add &lang=en for English)
- Holders of a film pass: only the cinemas that take Cineville or Pathé Unlimited
- Choosing by Dutch-spoken or original version, children's age, genre, or screen format such as IMAX, Dolby Cinema and 4DX
- Families: children's films by age. Non-Dutch speakers: showings the cinema itself marks as having English subtitles
- Finding a rare film: which cinemas show it this week, and which films only one of these cinemas has

Not for: booking (tickets are sold by the cinema itself), prices, or past programmes. {missing}Some small cinemas are missing too.

## Where to find what

- What plays in a town: {SITE_URL}{PAGES_DIR}/<town>/ (for example {SITE_URL}{PAGES_DIR}/utrecht/)
- A cinema's programme for the week, with times: {SITE_URL}{PAGES_DIR}/<town>/<cinema>/
- Where a film plays: {SITE_URL}{FILM_DIR}/<film>/
- Children's films this week, by age and by town: {SITE_URL}{KIDS_DIR}/
- Showings with English subtitles this week (in English): {SITE_URL}{SUBS_DIR}/
- The coming seven days in numbers, and the films only one cinema shows: {SITE_URL}{WEEK_DIR}/
- Every page: {SITE_URL}sitemap.xml

"NL" or "Nederlands gesproken" means spoken in Dutch; "OV" or "ondertiteld" means the original language, usually with Dutch subtitles.

## Largest towns

{links}

## About

- [About]({SITE_URL}over/): who makes the site and why, and where the data comes from
- [Privacy]({SITE_URL}privacy/): what the site does and doesn't keep
- [Source code](https://github.com/claude-payjeff/bioscoopradar) (AGPL)
"""


def build(root=ROOT):
    root = Path(root)
    cinemas = json.loads((root / "data" / "cinemas.json").read_text())["cinemas"]
    schedule = json.loads((root / "data" / "schedule.json").read_text())
    covered = {row[1] for row in schedule.get("screenings", [])} | set(schedule.get("cinemaSources") or {})
    towns = build_towns(cinemas, app_city_centres((root / "app.js").read_text()))
    cinema_by_id = {c["id"]: c for c in cinemas}
    posters = read_json(root / "data" / "posters.json", {}).get("films") or {}
    ratings = read_json(root / "data" / "ratings.json", {}).get("films") or {}
    trailers = read_json(root / "data" / "trailers.json", {}).get("films") or {}

    titles = {fid: f.get("title") or fid for fid, f in (schedule.get("films") or {}).items()}
    times = Times(root, titles)
    films = schedule.get("films") or {}
    kids = {fid for fid, f in films.items() if SAFE_ID.fullmatch(fid) and is_kids_film(f)}

    def poster_of(fid):
        """(the poster, its JPEG copy for link previews), each None when there is none."""
        poster = posters.get(fid) if re.fullmatch(r"posters/[0-9a-f]+\.webp", posters.get(fid) or "") else None
        preview = poster[:-len(".webp")] + ".jpg" if poster else None
        return poster, preview if preview and (root / preview).exists() else None

    versions = asset_versions(root)
    index_path = root / "index.html"
    template = replace_marked(unversioned(index_path.read_text()), "TOWNS", home_section(towns))
    index_path.write_text(versioned(template, versions))

    urls = [SITE_URL, f"{SITE_URL}{KIDS_DIR}/", f"{SITE_URL}{SUBS_DIR}/", f"{SITE_URL}{WEEK_DIR}/"]
    write_if_changed(root / KIDS_DIR / "index.html", versioned(kids_page(template, films, kids, towns, times, poster_of), versions))
    write_if_changed(root / SUBS_DIR / "index.html", versioned(subs_page(template, films, towns, times, poster_of), versions))
    chains = {c.get("chain") for c in cinemas if c.get("chain")} - {c.get("chain") for c in cinemas if c["id"] in covered}
    no_chain = " en ".join(sorted(chains))   # the chains we have no times for at all
    write_if_changed(root / WEEK_DIR / "index.html", versioned(week_page(films, towns, len(cinemas), no_chain, times, poster_of), versions))
    out = root / PAGES_DIR
    remove_dirs_except(out, {t["slug"] for t in towns})
    for town in towns:
        write_if_changed(out / town["slug"] / "index.html",
                         versioned(town_page(template, town, towns, cinemas, schedule, covered, times, kids), versions))
        urls.append(f"{SITE_URL}{PAGES_DIR}/{town['slug']}/")
        mine = [c for c in town["cinemas"] if c["id"] in covered and SAFE_ID.fullmatch(c["id"])]
        remove_dirs_except(out / town["slug"], {c["id"] for c in mine})
        for c in mine:
            write_if_changed(out / town["slug"] / c["id"] / "index.html",
                             versioned(cinema_page(template, c, town, schedule, covered, times), versions))
            urls.append(f"{SITE_URL}{PAGES_DIR}/{town['slug']}/{c['id']}/")

    playing = sorted({row[0] for row in schedule.get("screenings", [])} & set(schedule.get("films") or {}))
    playing = [fid for fid in playing if SAFE_ID.fullmatch(fid)]
    # Old addresses of merged films (a film's "aliases": the ids its other titles had) keep working
    # for as long as the film plays. data/film_redirects.json remembers them after the other title
    # is gone from the listings.
    redirects_path = root / "data" / "film_redirects.json"
    redirects = read_json(redirects_path, {})
    for fid in playing:
        for alias in schedule["films"][fid].get("aliases") or []:
            redirects[alias] = fid
    redirects = {a: fid for a, fid in sorted(redirects.items())
                 if fid in playing and a not in playing and SAFE_ID.fullmatch(a)}
    redirects_path.write_text(json.dumps(redirects, ensure_ascii=False, indent=1) + "\n")
    remove_dirs_except(root / FILM_DIR, set(playing) | set(redirects))
    for alias, fid in redirects.items():
        write_if_changed(root / FILM_DIR / alias / "index.html",
                         redirect_page(f"{SITE_URL}{FILM_DIR}/{fid}/", schedule["films"][fid].get("title")))
    for fid in playing:
        poster, preview = poster_of(fid)
        write_if_changed(root / FILM_DIR / fid / "index.html",
                         versioned(film_page(template, fid, schedule["films"][fid], schedule, cinema_by_id,
                                             ratings.get(fid), poster, times, preview, trailers.get(fid)), versions))
        urls.append(f"{SITE_URL}{FILM_DIR}/{fid}/")

    test_target = root / TEST_DIR / "index.html"
    test_target.parent.mkdir(exist_ok=True)
    test_target.write_text(test_page())
    for page in (root / "privacy" / "index.html", root / "over" / "index.html"):   # written by hand
        if page.exists():
            page.write_text(versioned(page.read_text(), versions))

    # Every page shows this week's times, so each really changes when they are collected again.
    lastmod = f'<lastmod>{times.updated.isoformat(timespec="seconds")}</lastmod>' if times.updated else ""
    (root / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc>{lastmod}</url>\n" for u in urls)
        + f"  <url><loc>{SITE_URL}over/</loc></url>\n</urlset>\n")
    (root / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n")
    (root / "llms.txt").write_text(llms_txt(towns, covered, len(playing), times, no_chain))
    return {"towns": len(towns), "cinemas": sum(1 for u in urls if u.count("/") == 6), "films": len(playing)}


if __name__ == "__main__":
    n = build()
    print(f"{n['towns']} town pages, {n['cinemas']} cinema pages in {PAGES_DIR}/; {n['films']} film pages in {FILM_DIR}/")
