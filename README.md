# Bioscoopradar

Find films playing near you, anywhere in the Netherlands. Enter a postcode or a town, or use your location, choose a radius, then filter by kids films, NL dubbed / original version, or your favourite cinemas.

It's a single static page (`index.html`) plus JSON data files, hosted on GitHub Pages. There's no server and nothing to pay for.

> Working title. Successor to [Mijn FilmLadder](https://github.com/jktmail/mijn-filmladder), which covered 14 cinemas near Weesp.

## Status

| Phase | What | State |
|---|---|---|
| 1 | Registry of every NL cinema with coordinates; postcode / town / GPS search with radius | **Done** |
| 2 | Own scrapers for the chains (Pathé, Vue, Kinepolis), incl. a runner on a home connection for sites that block cloud servers | Next |
| 3 | Shared film-theatre feed (`/fk-feed/agenda`), plus GraphQL / WordPress sources | |
| 4 | Film details from TMDB (real Kijkwijzer, runtime, genres) and OMDb (IMDb / RT / Metacritic) | |
| 5 | Long tail of independent cinemas, busiest first | |
| 6 | Daily data files, scraper health report | |

**Showtimes for now:** until phase 2 lands, the app reads the daily feed of the original Mijn FilmLadder project (14 cinemas in Amsterdam, Weesp, Gooi and Almere). Everywhere else it shows which cinemas exist nearby and says honestly that their programmes aren't covered yet.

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
- **About filmladder.nl:** the interim showtime feed comes from the original personal project, which scrapes filmladder.nl. Filmladder's terms don't allow that kind of reuse, so phase 2 replaces it with data taken straight from the cinemas. The interim feed should be switched off before this site is promoted publicly.
