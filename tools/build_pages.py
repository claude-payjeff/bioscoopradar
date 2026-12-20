"""Build the town pages: bioscoop/<town>/index.html, one per town with a cinema.

Each page is the full app (index.html + app.js) opened on that town, plus plain HTML
that search engines read without running scripts: a Dutch title and description,
the town's cinemas with addresses, the films playing nearby this week, and links
to nearby towns. Also writes the "Bioscopen per plaats" list on the home page,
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
TEST_DIR = "proef"         # test version with film posters; not in the sitemap, not indexed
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
    near = {c["id"] for c in cinemas if km_between(town["lat"], town["lon"], c["lat"], c["lon"]) <= RADIUS_KM}
    counts = Counter(row[0] for row in schedule.get("screenings", []) if row[1] in near)
    films = schedule.get("films", {})
    titles = Counter()
    for fid, n in counts.items():
        if fid in films:
            titles[films[fid].get("title") or fid] += n
    return [t for t, _ in sorted(titles.items(), key=lambda kv: (-kv[1], kv[0].lower()))][:MAX_FILMS]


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
    data = {"@context": "https://schema.org", "@type": "ItemList", "name": f"Bioscopen in {town['name']}",
            "url": url, "itemListElement": items}
    # "</" can't appear inside a script element.
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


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
        status = ('<div class="text-[11px] mt-1 font-semibold text-emerald-400">Filmtijden op Bioscoopradar</div>'
                  if c["id"] in covered else
                  '<div class="text-[11px] mt-1 font-semibold text-zinc-500">Programma op de eigen website</div>')
        title = (f'<a href="{esc(web_url(c))}" target="_blank" rel="noopener" class="font-semibold text-white hover:text-amber-400">{esc(c["name"])}</a>'
                 if web_url(c) else f'<span class="font-semibold text-white">{esc(c["name"])}</span>')
        cards.append(f'          <li class="p-3.5 rounded-xl bg-cinema-900 border border-cinema-800">{title}'
                     f'<div class="text-xs text-zinc-400 mt-0.5">{esc(where)}</div>{status}</li>')
    nearby = sorted(((km_between(town["lat"], town["lon"], o["lat"], o["lon"]), o) for o in towns if o is not town),
                    key=lambda x: (x[0], x[1]["slug"]))
    nearby = [(d, o) for d, o in nearby if d <= NEARBY_TOWNS_KM][:MAX_NEARBY]
    nearby_html = "\n".join(
        f'          <li><a href="../{o["slug"]}/" class="text-zinc-200 hover:text-amber-400">Bioscoop {esc(o["name"])}</a> '
        f'<span class="text-zinc-500 text-xs">{fmt_km(d)}</span></li>' for d, o in nearby)
    films_html = (f'        <h2 class="text-lg font-bold text-white mt-8 mb-3">Films deze week in en rond {name}</h2>\n'
                  f'        <p class="text-zinc-400 leading-relaxed">{" · ".join(esc(f) for f in films)}</p>\n') if films else ""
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
        <ul class="space-y-1.5">
{nearby_html}
        </ul>
        <p class="mt-5"><a href="../../#plaatsen" class="text-amber-400 hover:underline font-semibold">Alle plaatsen</a></p>
      </div>
    </div>
  </section>"""


def home_section(towns):
    links = "\n".join(
        f'        <li class="break-inside-avoid py-0.5"><a href="{PAGES_DIR}/{t["slug"]}/" class="text-zinc-300 hover:text-amber-400">{esc(t["name"])}</a></li>'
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


def town_page(template, town, towns, cinemas, schedule, covered):
    url = f"{SITE_URL}{PAGES_DIR}/{town['slug']}/"
    texts = town_texts(town, covered)
    page = template
    page = re.sub(r"<title>.*?</title>", f"<title>{esc(texts['title'])}</title>", page, count=1)
    for attr, value in (('name="description"', texts["description"]), ('property="og:title"', texts["title"]),
                        ('property="og:description"', texts["description"]), ('property="og:url"', url)):
        page = re.sub(rf'<meta {attr} content="[^"]*" />', f'<meta {attr} content="{esc(value)}" />', page, count=1)
    page = re.sub(r'<link rel="canonical" href="[^"]*" />', f'<link rel="canonical" href="{url}" />', page, count=1)
    page = replace_once(page, "</head>", f'  <script type="application/ld+json">{json_ld(town, url)}</script>\n</head>')
    # The town heading is this page's h1; the logo links home.
    page = replace_once(page, '<a href="./" class="flex items-center gap-3"', '<a href="../../" class="flex items-center gap-3"')
    page = replace_once(page, '<h1 class="text-xl font-extrabold tracking-tight text-white">',
                        '<div class="text-xl font-extrabold tracking-tight text-white">')
    page = replace_once(page, "</h1>", "</div>")
    intro = texts["intro"]["nl"]
    page = replace_marked(page, "PAGE_INTRO",
                          f'    <div class="mb-3 sm:mb-5"><h1 id="pageIntroTitle" class="text-xl sm:text-3xl font-extrabold text-white tracking-tight">{esc(intro["title"])}</h1>'
                          f'<p id="pageIntroText" class="hidden sm:block text-sm text-zinc-400 mt-1 max-w-3xl">{esc(intro["text"])}</p></div>')
    page = replace_marked(page, "TOWNS", town_section(town, towns, films_near(town, cinemas, schedule), covered))
    preset = {"base": "../../", "slug": town["slug"],
              "place": {"label": town["name"], "lat": town["lat"], "lon": town["lon"]}, "intro": texts["intro"]}
    # A JSON data block, not a script: the Content-Security-Policy allows no inline code.
    preset_json = json.dumps(preset, ensure_ascii=False).replace("</", "<\\/")
    page = replace_once(page, '<script src="app.js"></script>',
                        f'<script type="application/json" id="br-page">{preset_json}</script>\n  <script src="../../app.js"></script>')
    page = replace_once(page, '<link rel="stylesheet" href="assets/site.css" />',
                        '<link rel="stylesheet" href="../../assets/site.css" />')
    page = replace_once(page, '<a href="privacy/"', '<a href="../../privacy/"')
    return page


TEST_INTRO = {
    "nl": {"title": "Proefversie: met filmposters",
           "text": "Dezelfde agenda als op de gewone site, nu met de poster van elke film. "
                   "Wat vind je ervan? Laat het weten via info@bioscoopradar.nl."},
    "en": {"title": "Test version: with film posters",
           "text": "The same listings as the regular site, now with each film's poster. "
                   "What do you think? Let us know at info@bioscoopradar.nl."},
}


def test_page(template):
    """proef/index.html: the home page with posters (data/posters.json), for trying out a design."""
    page = template
    page = re.sub(r"<title>.*?</title>", f"<title>{esc(TEST_INTRO['nl']['title'])} — Bioscoopradar</title>", page, count=1)
    page = replace_once(page, "</head>", '  <meta name="robots" content="noindex" />\n</head>')
    page = replace_once(page, '<a href="./" class="flex items-center gap-3"', '<a href="../" class="flex items-center gap-3"')
    page = replace_once(page, '<h1 class="text-xl font-extrabold tracking-tight text-white">',
                        '<div class="text-xl font-extrabold tracking-tight text-white">')
    page = replace_once(page, "</h1>", "</div>")
    intro = TEST_INTRO["nl"]
    page = replace_marked(page, "PAGE_INTRO",
                          f'    <div class="mb-3 sm:mb-5 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3">'
                          f'<h1 id="pageIntroTitle" class="text-base sm:text-lg font-extrabold text-amber-200">{esc(intro["title"])}</h1>'
                          f'<p id="pageIntroText" class="text-sm text-zinc-300 mt-0.5">{esc(intro["text"])}</p></div>')
    page = replace_marked(page, "TOWNS", "")
    preset_json = json.dumps({"base": "../", "images": True, "intro": TEST_INTRO}, ensure_ascii=False).replace("</", "<\\/")
    page = replace_once(page, '<script src="app.js"></script>',
                        f'<script type="application/json" id="br-page">{preset_json}</script>\n  <script src="../app.js"></script>')
    page = replace_once(page, '<link rel="stylesheet" href="assets/site.css" />', '<link rel="stylesheet" href="../assets/site.css" />')
    page = replace_once(page, '<a href="privacy/"', '<a href="../privacy/"')
    return page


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


def build(root=ROOT):
    root = Path(root)
    cinemas = json.loads((root / "data" / "cinemas.json").read_text())["cinemas"]
    schedule = json.loads((root / "data" / "schedule.json").read_text())
    covered = {row[1] for row in schedule.get("screenings", [])} | set(schedule.get("cinemaSources") or {})
    towns = build_towns(cinemas, app_city_centres((root / "app.js").read_text()))

    versions = asset_versions(root)
    index_path = root / "index.html"
    template = replace_marked(unversioned(index_path.read_text()), "TOWNS", home_section(towns))
    index_path.write_text(versioned(template, versions))

    out = root / PAGES_DIR
    wanted = {t["slug"] for t in towns}
    if out.exists():
        for d in out.iterdir():
            if d.is_dir() and d.name not in wanted:
                shutil.rmtree(d)
    for town in towns:
        target = out / town["slug"] / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        page = versioned(town_page(template, town, towns, cinemas, schedule, covered), versions)
        if not target.exists() or target.read_text() != page:
            target.write_text(page)

    test_target = root / TEST_DIR / "index.html"
    test_target.parent.mkdir(exist_ok=True)
    test_target.write_text(versioned(test_page(template), versions))
    privacy = root / "privacy" / "index.html"
    if privacy.exists():
        privacy.write_text(versioned(privacy.read_text(), versions))

    urls = [SITE_URL] + [f"{SITE_URL}{PAGES_DIR}/{t['slug']}/" for t in towns]
    (root / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n")
    (root / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\n")
    return towns


if __name__ == "__main__":
    towns = build()
    print(f"{len(towns)} town pages in {PAGES_DIR}/")
