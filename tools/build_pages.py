"""Build the town, film and cinema pages.

  bioscoop/<town>/index.html           one per town with a cinema
  bioscoop/<town>/<cinema>/index.html  one per cinema we have times for
  film/<film>/index.html               one per film playing this week

Each page is the full app (index.html + app.js) opened on that town, film or cinema, plus
plain HTML that search engines read without running scripts: a Dutch title and description,
and the facts (the town's cinemas and films; where a film plays; a cinema's address and
programme), with links between them. The times themselves come from the app, live, so a page
is never out of date. Also writes the "Bioscopen per plaats" list on the home page,
sitemap.xml and robots.txt.

The output depends only on the inputs (no dates), so a run that changes nothing
leaves git clean.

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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://bioscoopradar.nl/"
PAGES_DIR = "bioscoop"
FILM_DIR = "film"
SAFE_ID = re.compile(r"[a-z0-9][a-z0-9-]*")   # film and cinema ids become folder names
TEST_DIR = "proef"         # the former test version: now forwards to the home page
RADIUS_KM = 15          # the app's default radius: the page's film list matches what the app shows
NEARBY_TOWNS_KM = 35
MAX_FILMS = 40
MAX_NEARBY = 10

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
        "title": f"Bioscoop {name}: films en filmtijden vandaag | Bioscoopradar",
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


def town_section(town, towns, films, covered):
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
        <p class="mt-5"><a href="../../#plaatsen" class="text-amber-400 hover:underline font-semibold">Alle plaatsen</a></p>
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


def app_page(template, *, base, url, title, description, intro, section, preset, ld=None, image=None):
    """The app (index.html) as a page of its own: its title and description, an h1 intro, a section of
    plain HTML in place of the home page's town list, and a preset that opens the app on this page."""
    page = template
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
    nl = intro["nl"]
    page = replace_marked(page, "PAGE_INTRO",
                          f'    <div class="mb-3 sm:mb-5"><h1 id="pageIntroTitle" class="text-xl sm:text-3xl font-extrabold text-white tracking-tight">{esc(nl["title"])}</h1>'
                          f'<p id="pageIntroText" class="hidden sm:block text-sm text-zinc-400 mt-1 max-w-3xl">{esc(nl["text"])}</p></div>')
    page = replace_marked(page, "TOWNS", section)
    # A JSON data block, not a script: the Content-Security-Policy allows no inline code.
    preset_json = json.dumps({"base": base, **preset, "intro": intro}, ensure_ascii=False).replace("</", "<\\/")
    page = replace_once(page, '<script src="app.js"></script>',
                        f'<script type="application/json" id="br-page">{preset_json}</script>\n  <script src="{base}app.js"></script>')
    page = replace_once(page, '<link rel="stylesheet" href="assets/site.css" />',
                        f'<link rel="stylesheet" href="{base}assets/site.css" />')
    page = replace_once(page, '<a href="privacy/"', f'<a href="{base}privacy/"')
    return page


def town_page(template, town, towns, cinemas, schedule, covered):
    url = f"{SITE_URL}{PAGES_DIR}/{town['slug']}/"
    texts = town_texts(town, covered)
    return app_page(template, base="../../", url=url, title=texts["title"], description=texts["description"],
                    intro=texts["intro"], section=town_section(town, towns, films_near(town, cinemas, schedule), covered),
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
    where = (f" in {cinema_names_phrase(towns[:3] + ([f'{len(towns) - 3} andere plaatsen'] if len(towns) > 3 else []))}"
             if towns else "")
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


def film_section(film, places, rating, poster, trailer=None):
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
      <div class="lg:col-span-2 flex gap-4 sm:gap-5 items-start min-w-0">
        {poster_html}
        <div class="min-w-0 break-words">
        <h2 class="text-lg font-bold text-white mb-2">Over {title}</h2>
{about}        </div>
      </div>
      <div>
        <h2 class="text-lg font-bold text-white mb-3">Waar draait {title}?</h2>
        <ul class="space-y-1.5 max-sm:space-y-0 max-sm:leading-9">
{rows}
        </ul>
        <p class="mt-5"><a href="../../" class="text-amber-400 hover:underline font-semibold">Alle films</a></p>
      </div>
    </div>
  </section>"""


def film_page(template, fid, film, schedule, cinema_by_id, rating, poster, preview=None, trailer=None):
    url = f"{SITE_URL}{FILM_DIR}/{fid}/"
    places = film_places(fid, schedule, cinema_by_id)
    texts = film_texts(film, places)
    # The link preview: the poster's JPEG copy when there is one (WhatsApp shows no WebP).
    image = f"{SITE_URL}{preview or poster}" if poster else None
    return app_page(template, base="../../", url=url, title=texts["title"], description=texts["description"],
                    intro=texts["intro"], section=film_section(film, places, rating, poster, trailer),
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


def cinema_section(c, town, films, others):
    name = esc(c["name"])
    where = ", ".join(x for x in (c.get("address"), " ".join(x for x in (c.get("postcode"), c.get("city")) if x)) if x)
    site = (f'        <p class="mt-1"><a href="{esc(web_url(c))}" target="_blank" rel="noopener" class="text-amber-400 hover:underline">'
            f'Website van {name}</a></p>\n' if web_url(c) else "")
    films_html = (f'        <h2 class="text-lg font-bold text-white mt-8 mb-3">Films deze week in {name}</h2>\n'
                  f'        <p class="text-zinc-400 leading-relaxed max-sm:leading-9">{film_links(films, "../../../")}</p>\n'
                  if films else f'        <p class="text-zinc-400 mt-6">Deze week staan er geen voorstellingen op het programma.</p>\n')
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


def cinema_page(template, c, town, schedule, covered):
    url = f"{SITE_URL}{PAGES_DIR}/{town['slug']}/{c['id']}/"
    texts = cinema_texts(c, town["name"])
    films_by_id = schedule.get("films", {})
    fids = {row[0] for row in schedule.get("screenings", []) if row[1] == c["id"]}
    films = sorted(((fid, films_by_id[fid].get("title") or fid) for fid in fids if fid in films_by_id and SAFE_ID.fullmatch(fid)),
                   key=lambda x: (x[1].lower(), x[0]))
    others = [o for o in town["cinemas"] if o["id"] != c["id"] and o["id"] in covered]
    return app_page(template, base="../../../", url=url, title=texts["title"], description=texts["description"],
                    intro=texts["intro"], section=cinema_section(c, town, films, others),
                    preset={"cinema": c["id"]}, ld=cinema_ld(c, url))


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


_ASSET = re.compile(r'((?:\.\./)*(app\.js|assets/site\.css))(?:\?v=[0-9a-f]+)?"')


def asset_versions(root):
    """A short hash of app.js and assets/site.css, so a changed file gets a new URL and browsers
    fetch it at once instead of using the copy they keep (GitHub Pages lets them keep it 10 minutes)."""
    return {name: hashlib.sha1((Path(root) / name).read_bytes()).hexdigest()[:10]
            for name in ("app.js", "assets/site.css") if (Path(root) / name).exists()}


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

    versions = asset_versions(root)
    index_path = root / "index.html"
    template = replace_marked(unversioned(index_path.read_text()), "TOWNS", home_section(towns))
    index_path.write_text(versioned(template, versions))

    urls = [SITE_URL]
    out = root / PAGES_DIR
    remove_dirs_except(out, {t["slug"] for t in towns})
    for town in towns:
        write_if_changed(out / town["slug"] / "index.html",
                         versioned(town_page(template, town, towns, cinemas, schedule, covered), versions))
        urls.append(f"{SITE_URL}{PAGES_DIR}/{town['slug']}/")
        mine = [c for c in town["cinemas"] if c["id"] in covered and SAFE_ID.fullmatch(c["id"])]
        remove_dirs_except(out / town["slug"], {c["id"] for c in mine})
        for c in mine:
            write_if_changed(out / town["slug"] / c["id"] / "index.html",
                             versioned(cinema_page(template, c, town, schedule, covered), versions))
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
        poster = posters.get(fid) if re.fullmatch(r"posters/[0-9a-f]+\.webp", posters.get(fid) or "") else None
        preview = poster[:-len(".webp")] + ".jpg" if poster else None
        preview = preview if preview and (root / preview).exists() else None
        write_if_changed(root / FILM_DIR / fid / "index.html",
                         versioned(film_page(template, fid, schedule["films"][fid], schedule, cinema_by_id,
                                             ratings.get(fid), poster, preview, trailers.get(fid)), versions))
        urls.append(f"{SITE_URL}{FILM_DIR}/{fid}/")

    test_target = root / TEST_DIR / "index.html"
    test_target.parent.mkdir(exist_ok=True)
    test_target.write_text(test_page())
    privacy = root / "privacy" / "index.html"
    if privacy.exists():
        privacy.write_text(versioned(privacy.read_text(), versions))

    (root / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n")
    (root / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n")
    return {"towns": len(towns), "cinemas": sum(1 for u in urls if u.count("/") == 6), "films": len(playing)}


if __name__ == "__main__":
    n = build()
    print(f"{n['towns']} town pages, {n['cinemas']} cinema pages in {PAGES_DIR}/; {n['films']} film pages in {FILM_DIR}/")
