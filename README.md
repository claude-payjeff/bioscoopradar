# Bioscoopradar

Find films playing near you, anywhere in the Netherlands. Enter a postcode or a town, or use your location, choose a radius, then filter by kids films, Dutch-spoken / original version, or your favourite cinemas.

It's a single static page (`index.html`) plus JSON data files, hosted on GitHub Pages. There's no server and nothing to pay for.

> Working title. Successor to [Mijn FilmLadder](https://github.com/jktmail/mijn-filmladder), which covered 14 cinemas near Weesp.

## Status

| Phase | What | State |
|---|---|---|
| 1 | Registry of every NL cinema with coordinates; postcode / town / GPS search with radius | **Done** |
| 2 | Own scrapers for the chains (Pathé, Vue, Kinepolis), daily workflow | **Partly done:** Vue live (20 cinemas). Pathé runs through the [home relay](relay/README.md) (first full run 18 Dec). Kinepolis open (see below) |
| 3 | Film theatres: Cineville members, then the shared film-theatre feed (`/fk-feed/agenda`), GraphQL / WordPress sources | **Cineville live** (78 theatres) |
| 4 | Film details from TMDB (real Kijkwijzer, runtime, genres) and OMDb (IMDb / RT / Metacritic) | |
| 5 | Long tail of independent cinemas, busiest first | |
| 6 | Per-day data files, health page | Daily run + `data/status.json` already in place |

**Showtimes for now:** Vue (20 cinemas) and Cineville's member theatres (78) come straight from their own APIs, Pathé (31) through the home relay. The feed of the original Mijn FilmLadder project still fills in the few cinemas nothing else covers (Kinepolis Almere, and the Amsterdam Pathés while the relay is new); it is being retired. Everywhere else the app shows which cinemas exist nearby and says honestly that their programmes aren't covered yet.

## Showtimes (`scraper/`)

A GitHub Actions workflow ([`update-showtimes.yml`](.github/workflows/update-showtimes.yml)) runs daily at about 05:00. It runs the parser tests, scrapes, and commits `data/schedule.json` and `data/status.json`. You can also start it by hand from the Actions tab.

```bash
pip install -r requirements.txt
python -m scraper.run                 # all sources
python -m scraper.run --only vue      # one source
python -m scraper.run --skip pathe    # all but Pathé (its cinemas keep the previous times)
python -m pytest -q                   # parser tests (offline, uses tests/fixtures)
```

| Source | How | Cinemas |
|---|---|---|
| `vue` | Vue's own JSON API (one token, then one request per cinema) | 20 |
| `pathe` | Pathé's JSON API: cinemas, then a title/day matrix per cinema, then one request per title, cinema and day (a few thousand requests, rate-limited). Goes through the [home relay](relay/README.md) when the `RELAY_URL` and `RELAY_CLIENT_KEY` secrets are set | 31 |
| `cineville` | Cineville's public API (`api.cineville.nl`): venues, then a search for every screening in the week (1,000 per page), then the films. About 10 requests in all. Theatres match the registry by their Cineville slug only | 78 |
| `rsb` | RSB Cinemas, five independents on one website platform (CineLounge Houten, Cine Twins Malden, Take Ten Uden, Cinema Gold Veldhoven, Cinema Roma Wijchen). Each site's `/filmprogramma` page carries the whole programme as embedded data, so one request per cinema. Cinemas are listed by registry id in `scraper/adapters/rsb.py` | 5 |
| `luxor` | Luxor Hoogeveen, Meppel and Steenwijk: one server-rendered programme page on luxor.nl with all three cinemas and every day. One request. A title listed both bare and with "(NL)" makes the bare one OV | 3 |
| `ccinema` | C-Cinema Bergen op Zoom, Etten-Leur and Roosendaal: the public JSON API behind c-cinema.nl. One request for every film with its shows (slow to answer, about a minute). 2D and 3D listings of a film become one film with a 3D mark | 3 |
| `kok` | Kok CinemaxX Harderwijk and Lelystad: each cinema's programme page carries every coming show as schema.org `ScreeningEvent` data (JSON-LD). One request per cinema | 2 |
| `tricket` | Cinemas on the Tricket platform (Movieskoop Emmeloord, Bios Hardenberg): the home page's schedule grid is an Astro island whose props hold every production and screening. One request per cinema | 2 |
| `pauly` | Webflow sites with Pauly ticketing (Industry Cuijk, Cinema Floralis Lisse): the home page lists films and showtimes as `data-cin-*` collection items. One request per cinema | 2 |
| `interim` | The Mijn FilmLadder feed, only for cinemas no other source covers. Turn it off with `INTERIM_FEED_URL = ""` in `scraper/adapters/interim.py` | 14 |

How sources are merged ([`scraper/run.py`](scraper/run.py)):
- Each source's cinemas are matched to the registry by registry id (the smaller adapters), by feed alias, by Cineville slug, by GPS position (Pathé), or by town name within the chain (Vue).
- Films are matched across sources by title and original title. Chain data (Kijkwijzer, runtime, genres, synopsis) wins over the interim feed.
- **Version per screening:** `NL` means Dutch spoken (dubbed, or a Dutch film); `OV` means original version with Dutch subtitles. The app filters per screening. When a film plays in both versions, each time is marked.
- **When a source fails** (blocked, down, changed format), its still-future screenings from the previous run are kept, and the failure shows in `data/status.json` and the workflow summary. After publishing, the workflow is marked failed if any source produced nothing, so GitHub emails the owner. Starting the workflow by hand takes a `skip` input (e.g. `pathe`) to leave a source out of a test run.

`data/schedule.json` (schema 2) is compact:

```json
{
  "schemaVersion": 2,
  "updatedAt": "2026-12-18T20:45:00Z",
  "days": ["2026-12-18", "…"],
  "fields": ["film", "cinema", "start", "version", "url", "flags"],
  "cinemaSources": {"vue-hilversum": "vue", "filmhuis-bussum": "interim"},
  "films": {"hexed": {"title": "Disney's Hexed", "kijkwijzer": "6", "runtime": 109, "genres": ["Animation", "Family"], "isKids": true, "url": "…"}},
  "screenings": [["hexed", "vue-hilversum", "2026-12-19T14:00", "NL", "https://www.vuecinemas.nl/kopen/…", ""]]
}
```

The app still reads the old Mijn FilmLadder format too, as a fallback if `schedule.json` is empty.

### Blocked sites and Kinepolis

Pathé and Kinepolis refuse requests from cloud networks. The first runs confirmed that Pathé answers GitHub's runners with `403 Forbidden` (see `data/status.json`). Until that changes, the four Amsterdam Pathé cinemas still come from the interim feed, and the other 27 Pathé cinemas have no times. The options are:
1. Ask the chain for a feed (cinemas generally *want* their showtimes listed; Filmladder works this way).
2. Fetch through a home connection. This is what [`relay/`](relay/README.md) does: an ESP32-C3 at home relays allow-listed Pathé requests through a small mailbox on a website, and the GitHub workflow does all the processing. (Ordinary web hosting is blocked too; it was tested.)

The Kinepolis API is known (`kinepolisweb-programmation.kinepolis.com/api/Programmation/NL/NL/WWW/Cinema/{code}`), but only Cinerama's cinema code is known so far. The other 16 Dutch Kinepolis codes are still needed, so there's no Kinepolis adapter yet; Kinepolis Almere is covered by the interim feed meanwhile.

## How location search works

- **Postcode or town:** the Dutch government's free [PDOK Locatieserver](https://api.pdok.nl/bzk/locatieserver/search/v3_1/) turns what you type into coordinates. No API key is needed, and it's called straight from the browser.
- **My location:** the browser's own geolocation. Only the town name is looked up (PDOK reverse geocoding). Coordinates are never put in the URL.
- **Distance:** straight-line distance (haversine), calculated in the browser. The radius can be 5, 10, 15, 25, 50 or 100 km, or all of NL.
- The chosen place and radius are remembered in `localStorage` and kept in the URL (`?plaats=Weesp&km=15`), so a link can be shared.

## The cinema registry (`data/cinemas.json`)

215 cinemas: 67 chain cinemas, 93 film theatres and 55 independents. Each record looks like this:

```json
{
  "id": "filmhuis-bussum",
  "name": "Filmhuis Bussum",
  "city": "Bussum",
  "address": "Brediusweg 1",
  "postcode": "1401AA",
  "lat": 52.280134,
  "lon": 5.163164,
  "website": "https://www.filmhuisbussum.nl",
  "kind": "filmtheater",
  "source": null,
  "aliases": ["filmhuis-bussum"],
  "osm": "node/2261866520",
  "cineville": "filmhuis-bussum"
}
```

- `source` says which scraper or feed will provide showtimes (`pathe`, `vue`, `kinepolis`, `fk-feed`, or `null` if not known yet). 77 cinemas have one so far.
- `aliases` are the ids that showtime feeds use for a cinema. The app maps feed ids to registry ids through them.

### Rebuilding it

Run these now and then, not daily. Cinemas rarely open or close.

```bash
pip install requests
python tools/fetch_osm_cinemas.py   # every amenity=cinema in NL from OpenStreetMap (Nominatim, ~4 min)
python tools/fetch_cineville.py     # Cineville's member theatres, to fill gaps
python tools/build_registry.py      # merge + curate -> data/cinemas.json and registry/REVIEW.md
python tools/detect_platforms.py    # which cinema sites publish the shared JSON feed
python tools/build_registry.py      # again, to pick up the feed info
```

`build_registry.py` automatically drops adult venues and private cinemas (inside hotels or theme parks). Hand corrections live in [`registry/overrides.json`](registry/overrides.json): exclusions, renames, feed aliases and additions. After each build, check [`registry/REVIEW.md`](registry/REVIEW.md), which lists everything excluded, merged and added.

**Missing or wrong cinema?** The best fix is in OpenStreetMap itself, which helps everyone. For a quick fix, add an entry to `registry/overrides.json`.

## Running locally

```bash
python -m http.server 8000
```

Then open http://localhost:8000. Opening the file directly (`file://`) won't work, because the browser blocks loading the JSON files.

## Data and licences

- Code: GPL-3.0 (see `LICENSE`).
- Cinema locations: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0, with gaps filled from Cineville's public theatre list. `data/cinemas.json` is a derived database and is likewise available under the ODbL.
- Postcode and place lookup: [PDOK](https://www.pdok.nl), CC BY 4.0.
- Showtimes and film details are © the cinemas. They're shown with a link back to each cinema's own booking page.
- Pathé API notes and test fixtures come from [pathe-cli](https://github.com/o-x-e-y/pathe-cli) (MIT).
- **About filmladder.nl:** the interim showtime feed comes from the original personal project, which scrapes filmladder.nl. Filmladder's terms don't allow that kind of reuse, so phase 2 replaces it with data taken straight from the cinemas. The interim feed should be switched off before this site is promoted publicly.
