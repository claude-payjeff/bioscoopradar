# Bioscoopradar

Find films playing near you, anywhere in the Netherlands. Enter a postcode or a town, or use your location, choose a radius, then filter by kids films, age, Dutch-spoken / original version, or your favourite cinemas.

The time-of-day buttons among the filters (morning, afternoon, evening from 17:00, late from 21:00) work on any day (`DAYPARTS` in `app.js`). "Kinderfilms" shows films that a cinema calls a children's film, or that are rated for children and have a family genre, rated Kijkwijzer 9 at most: a "family film" rated 12 or 16 isn't a children's film. Once it's on, chips right next to it ask "Hoe oud?": 2–5 shows AL films, 6–8 adds 6, 9–11 adds 9, 12+ adds 12. Kids films that no cinema rates stay in at every age. The age picked is kept in the browser (localStorage), so it's set the next time (`suitsAge` and `setKidsAge` in `app.js`).

It's a static page (`index.html` + `app.js`) plus JSON data files, hosted on GitHub Pages. There's no server and nothing to pay for.

Once a place is chosen, the default view is **Op tijd** (By time): every screening nearby from now on, earliest first, each one tap to tickets.

> Working title. Successor to [Mijn FilmLadder](https://github.com/jktmail/mijn-filmladder), which covered 14 cinemas near Weesp.

## Status

| Phase | What | State |
|---|---|---|
| 1 | Registry of every NL cinema with coordinates; postcode / town / GPS search with radius | **Done** |
| 2 | Own scrapers for the chains (Pathé, Vue, Kinepolis), daily workflow | **Partly done:** Vue live (20 cinemas), Pathé live through the [home relay](relay/README.md) (31; first complete run 19 Dec). Kinepolis paused: its firewall refuses plain requests even from a home connection (see below) |
| 3 | Film theatres: Cineville members, then the shared film-theatre feed (`/fk-feed/agenda`), GraphQL / WordPress sources | **Cineville live** (78 theatres) |
| 4 | Film details from TMDB (real Kijkwijzer, runtime, genres) and OMDb (IMDb / RT / Metacritic) | |
| 5 | Long tail of independent cinemas, busiest first | **Started:** 17 independents on six shared platforms, 22 more with a parser of their own |
| 6 | Per-day data files, health page | Daily run + `data/status.json` already in place |

**Showtimes:** every programme comes straight from the cinemas: Vue (20 cinemas) and Cineville's member theatres (78) from their own APIs, Pathé (31) through the home relay, and about 60 independents and small film theatres from their own websites (a site that is read counts as covered even in a week without films). No third-party listings are used. Where a cinema isn't covered yet, the app shows that it exists nearby and says honestly that its programme isn't included yet.

## Showtimes (`scraper/`)

A GitHub Actions workflow ([`update-showtimes.yml`](.github/workflows/update-showtimes.yml)) runs every night at about 05:20 Dutch time. It runs the parser tests, scrapes, and commits `data/schedule.json` and `data/status.json`. You can also start it by hand from the Actions tab.

The nightly start comes from a cron job on the owner's hosting ([`timer/`](timer/README.md)), because GitHub's own timer can be many hours late. That one is the backup: `.github/workflows/nightly.yml`, a few lines that only start `update-showtimes.yml`. The repository owner created it in GitHub's web editor, and automated pushes (Claude's included) must never change it: GitHub never fired the schedule while it sat in `update-showtimes.yml`, whose every change comes from the Claude app's pushes. A schedule seems to need a person as the last one to change it.

```bash
pip install -r requirements.txt
python -m scraper.run                 # all sources
python -m scraper.run --only vue      # one source
python -m scraper.run --skip pathe    # all but Pathé (its cinemas keep the previous times)
python -m scraper.run --again pathe   # only Pathé, after a scan that missed it; the rest stays as it was
python -m pytest -q                   # parser tests (offline, uses tests/fixtures)
```

**When the home board is offline** (unplugged, no internet) the scan waits 15 minutes for it, keeps Pathé's earlier times, which reach a week ahead, and goes red so that GitHub emails the owner. As soon as the board is back, the same day, Pathé alone is read again: the hosting's timer asks every hour, GitHub's late backup timer once (see [`timer/`](timer/README.md)).

| Source | How | Cinemas |
|---|---|---|
| `vue` | Vue's own JSON API (one token, then one request per cinema) | 20 |
| `pathe` | Pathé's JSON API: cinemas, then a title/day matrix per cinema, then one request per title, cinema and day (a few thousand requests, rate-limited). Goes through the [home relay](relay/README.md) when the `RELAY_URL` and `RELAY_CLIENT_KEY` secrets are set | 31 |
| `cineville` | Cineville's public API (`api.cineville.nl`): venues, then a search for every screening in the week (1,000 per page), then the films. About 10 requests in all. Theatres match the registry by their Cineville slug only. Where Cineville has no ticket link for a screening (Cinerama Rotterdam, for one), the time links the cinema's own website and the page says "Website", not "Tickets": Cineville's film page sells no tickets. For four of them (`ticketlinks.py`: 't Beest Goes and WORM Rotterdam on Stager, Ledeltheater Oostburg, Theater Dakota Den Haag) one more request per cinema reads its own ticket shop or agenda, and each screening gets its own booking link, matched on start time (and title when two start together); the programme itself still comes from Cineville | 78 |
| `rsb` | RSB Cinemas, five independents on one website platform (CineLounge Houten, Cine Twins Malden, Take Ten Uden, Cinema Gold Veldhoven, Cinema Roma Wijchen). Each site's `/filmprogramma` page carries the whole programme as embedded data, so one request per cinema. Cinemas are listed by registry id in `scraper/adapters/rsb.py` | 5 |
| `luxor` | Luxor Hoogeveen, Meppel and Steenwijk: one server-rendered programme page on luxor.nl with all three cinemas and every day. One request. A title listed both bare and with "(NL)" makes the bare one OV | 3 |
| `ccinema` | C-Cinema Bergen op Zoom, Etten-Leur and Roosendaal: the public JSON API behind c-cinema.nl. One request for every film with its shows (slow to answer, about a minute). 2D and 3D listings of a film become one film with a 3D mark | 3 |
| `jsonld` | Kok CinemaxX Harderwijk and Lelystad, Cineworld Beverwijk: each cinema's programme page carries every coming show as schema.org `ScreeningEvent` data (JSON-LD). One request per cinema | 3 |
| `tricket` | Cinemas on the Tricket platform (Movieskoop Emmeloord, Bios Hardenberg): the home page's schedule grid is an Astro island whose props hold every production and screening. One request per cinema | 2 |
| `pauly` | Webflow sites with Pauly ticketing (Industry Cuijk and Veghel, Cinema Floralis Lisse): the home page lists films and showtimes as `data-cin-*` collection items. One request per cinema | 3 |
| `vista` | Foroxity Roermond and Sittard (Vista web ticketing): each cinema's Browsing page lists every film and coming session with language, 2D/3D and a ticket link. One request per cinema | 2 |
| `cinemagouda` | Cinema Gouda: the film agenda page has a block per day (today + 8) with times, 2D/3D, NL/OV and ticket links. One request | 1 |
| `indie` | Small independents, one parser each (`scraper/adapters/indie/`): Quatro Heerlen, Forum Sittard, Filmhuis Gouda, LingeFilm, Zevenskoop Den Helder, Castellum Alphen, De Nieuwe Kolk Assen, Winsinghhof Roden, De Cirkel Heemskerk (Events Calendar API), CinemaTexel, De Muze Noordwijk, RKZ Bios Groningen, De Meerpaal Dronten, Omniversum Den Haag (agenda API, one request per day), Filmhuis De Spiegel Heerlen (PLT Theater programme tiles), Filmhuis Oosterbeek (WooCommerce products with a category), Filmhuis Nienoord Leek (WordPress posts with the dates in the text), Melkweg Amsterdam (`__NEXT_DATA__` on its film page; Cineville skips it), De Zwarte Doos Eindhoven (Studium Generale programme, film tiles located in the filmhuis), Ventilator Amsterdam (Amsterdam Alternative's events feed, room "Ventilator Cinema" and type Film; Cineville skips it), two venues on the TicketUnie widget: City of Wesopa Weesp and Calypso Wijk bij Duurstede (films are the events with a genre containing "film" or a country-and-year subtitle), five theatres on Peppered (`peppered.py`: De Leest Waalwijk, Westland Theater De Naald, De Lawei Drachten, Het Kruispunt Barendrecht, Veluvine Nunspeet; the agenda's single performances between two dates, films only) two on itix (`itix.py`: Hof 88 Almelo, De Reggehof Goor; the `shows.php?type=film` feed), Filmhuis Cameo Zoetermeer (screening modals on the home page), De Hofnar Valkenswaard (`/feed/movies.json`, then the page of each film playing this week), Scagon De Luxe Schagen (schema.org microdata in its ZIBER agenda), Het Veur Leidschendam (one film a month, JSON-LD events named "Film: …"), ECI Cultuurfabriek Roermond, Filmhuis Dieren, Filmhuis Hoofddorp (C-punt's film agenda, Hoofddorp screenings only) Het Doek Lichtenvoorde (reservation links on the home page), Amphion Doetinchem (one day page per day) Filmhuis Oldenzaal (JetEngine listing on its home page, dates without a year) and Cinecittà Tilburg (the JSON feeds behind its agenda, with a ticket link per screening; Cineville skips it because Cineville has no ticket links for it); Fransche School Culemborg is a third TicketUnie venue. Added from MovieMeter's list of venues: three on Stager (`stager.py`: Filmhuis Doesburg, Vera's Zienema Groningen, Cinema Islemunda Rotterdam; the shop's JSON-LD events, films picked out by name), two on Active Tickets (`activetickets.py`: Theaterkerk Bemmel, Arto Theater Schoonhoven; events with a film genre), De Weijer Boxmeer (its own agenda: on Active Tickets its films are only called "Filmhuis 26\|27"), Fulcotheater IJsselstein (cinema and filmhuis pages), Het Postkantoor Bovenkarspel, De Koornbeurs Franeker (its film page), De Ruchte Someren, Theater De Kappen Haaksbergen (the FilmHuis events in its agenda), Theater De Kattendans Bergeijk, and four where the start time is only on each film's page, so only the coming week's films get a request: Filmhuis De Pul Uden, De Molenberg Delfzijl, DRU Cultuurfabriek Ulft and Filmhuis Denekamp (their films further ahead are counted for the health check, not listed). About 150 requests a night, a second apart; a failing site keeps its previous screenings | 57 |

How sources are merged ([`scraper/run.py`](scraper/run.py)):
- Each source's cinemas are matched to the registry by registry id (the smaller adapters), by feed alias, by Cineville slug, by GPS position (Pathé), or by town name within the chain (Vue).
- Films are matched across sources by title and original title. Details from earlier sources in the list win; later ones only fill gaps.
- **Version per screening:** `NL` means Dutch spoken (dubbed, or a Dutch film); `OV` means original version with Dutch subtitles. The app filters per screening. When a film plays in both versions, each time is marked.
- **When a source fails** (blocked, down, changed format), its still-future screenings from the previous run are kept, and the failure shows in `data/status.json` and the workflow summary. After publishing, the workflow is marked failed if any source produced nothing, so GitHub emails the owner. Starting the workflow by hand takes a `skip` input (e.g. `pathe`) to leave a source out of a test run.

`data/schedule.json` (schema 2) is compact:

```json
{
  "schemaVersion": 2,
  "updatedAt": "2026-12-18T20:45:00Z",
  "days": ["2026-12-18", "…"],
  "fields": ["film", "cinema", "start", "version", "url", "flags"],
  "cinemaSources": {"vue-hilversum": "vue", "filmhuis-bussum": "cineville"},
  "films": {"hexed": {"title": "Disney's Hexed", "kijkwijzer": "6", "runtime": 109, "genres": ["Animation", "Family"], "isKids": true, "url": "…"}},
  "screenings": [["hexed", "vue-hilversum", "2026-12-19T14:00", "NL", "https://www.vuecinemas.nl/kopen/…", ""]]
}
```

### One film, one page

Cinemas name the same film differently: "Fanny & Alexander", "Fanny and Alexander (re-release)",
"La La Land (10th Anniversary)", "Kleuterbios: Dikkie Dik 3", "2 Aile Arasında" and "Aile Arasında 2".
`scraper/run.py` makes them one film, with one page:

- **Rules** (`title_keys` in `scraper/common.py`): edition and screen labels (re-release, anniversary,
  restored, 4K, Atmos, IMAX) are ignored, and so are "Disney('s)", a leading "The", `&` versus "and",
  letters like `ı`, word order, and plain series names (Kleuterbios, Filmclub, Classics). A longer cut
  (Extended Edition, Director's Cut) and a special kind of screening (Prikkelarm, Ladies Night) stay apart.
- **IMDb numbers:** two titles that got the same IMDb number in last night's scores become one film.
- **By hand:** `registry/film_aliases.json` merges what the rules miss (`merge`), keeps apart what they
  wrongly join (`separate`), and silences look-alikes that are different films (`different`).
- **Old addresses keep working:** a merged film's other ids (`aliases`) get a page that redirects to it,
  listed in `data/film_redirects.json`, for as long as the film plays.
- **Nightly check:** pairs that still look alike, or where one title is part of the other ("Amélie" and
  "Le fabuleux destin d'Amélie Poulain"), are listed in `data/status.json` (`possibleDuplicateFilms`). After
  the scan `scraper/duplicates.py` (workflow `film-duplicates.yml`) asks a small Claude model about the ones
  it hasn't judged before: same film, different films, or unsure. The answers are kept in
  `registry/film_matches.json`. *Same* merges them from the next scan on, unless the years, running times or
  IMDb numbers contradict it; *different* is never listed again; *unsure* goes in one GitHub issue, "Possible
  duplicate films", for a person, which closes itself when nothing is left. `film_aliases.json` always wins. An
  answer is forgotten a month after its films stop playing. Only titles and film facts are sent, and it signs in
  like the repair job (below), without a stored key.
- **Cost and quality of that check:** every request's tokens and dollars are in the same file;
  `python -m scraper.duplicates cost` adds them up per week, month and year. Run the workflow by hand with
  **check** to test the model on pairs with a known answer (`tests/fixtures/film_pairs.json`).

### Special screenings

Cinemas often put the occasion in the title: "Sneak Preview", "Film X - voorpremière",
"Film X + nagesprek met de regisseur", "Q&A: Film X". `special_label` in `scraper/common.py` takes that
label off the title, so the screening joins the film's own page, and keeps it as a flag on that one
screening: `sneak`, `voorpremiere`, `premiere`, `qa` or `intro`. The site shows them as small amber
badges, and the format menu has a "Bijzondere voorstellingen" group to list only those.

Only the cinema's own title counts, never a film's synopsis: a national synopsis that mentions a
premiere would otherwise mark every cinema's screenings. And only public screenings are listed: a
closed screening (besloten, by invitation, members only) stays off the site even when it is announced.

### Blocked sites and Kinepolis

Pathé and Kinepolis refuse requests from cloud networks: Pathé answers GitHub's runners with `403 Forbidden`. The options are:
1. Ask the chain for a feed (cinemas generally *want* their showtimes listed; Filmladder works this way).
2. Fetch through a home connection. This is what [`relay/`](relay/README.md) does: an ESP32-C3 at home relays allow-listed Pathé requests through a small mailbox on a website, and the GitHub workflow does all the processing. (Ordinary web hosting is blocked too; it was tested.)

Kinepolis goes through the same relay (`scraper/adapters/kinepolis.py`). One request a night, `…/api/Programmation/NL/NL/WWW/Cinema/KinepolisNetherlands`, returns the programme of every Dutch Kinepolis; each screening carries the cinema's code (`DORD` is Dordrecht) and links to its booking page. Codes not yet in the adapter's `CODES` table are matched to a cinema only when they uniquely match its town or name; any other code is listed in `data/status.json` to be added by hand.

**Paused (20 Dec 2026):** the first relay run got `403` from Kinepolis, and so did plain requests from a home Mac, both to the API and to kinepolis.nl's own pages. A browser gets through, and kinepolis.nl no longer calls that API itself; its pages are built on the server. Getting in would mean passing a bot check, which this project doesn't do. A browser on the same home connection is let through, but the API then answers `{"sessions":[],"films":[]}` for both `KinepolisNetherlands` and `DORD`, and `api/Cinema/NL/NL/WWW` is a 404: the API looks retired for the Netherlands, so the adapter would need a new source anyway. `kinepolis` is in `PAUSED` in `scraper/run.py` until Kinepolis gives permission or a feed. `--only kinepolis` still runs it.

**Asked Kinepolis (20 Dec 2026):** an email to their press office asks for permission or a feed. When they reply, also ask about **Cinerama Rotterdam**, which is a Kinepolis cinema. We read it through Cineville, which has no ticket links for it, so its times link the cinema's website. Direct links need Kinepolis' numbers, which Cineville doesn't have: a screening's purchase page is `cineramabios.nl/direct-vista-redirect/<Vista session id>/0/WCIN/0`, and a film's page is `cineramabios.nl/movies/detail/<Kinepolis film number>/<HO code>/0000000029/<name>`. Cineville gives only the HO code, and the page doesn't open without the film number.

### When a cinema site changes (self-healing)

Each small-venue parser keeps a short history in `data/health.json`: how many screenings it usually finds and when it last worked (`scraper/health.py`, run every night). A site is a problem when:

- **changed:** the page loads but the parser fails, finds nothing, or less than a quarter of its usual count. A parser error counts at once; an empty or thin result only once it lasts into a second day. A site that is quiet by nature (a film a month) has a low usual count and is never flagged.
- **down:** timeouts, connection errors, 5xx. Reported only when it lasts into a second day.
- **blocked:** 403/429 or a bot check. Labelled `needs-human`: we don't get past bot checks.

The cinemas of the other sources (chains and shared platforms) are watched one by one as well, under `cinemas` in the same file:

- **empty:** its source worked, but a cinema that usually has 8 or more showings has none, or less than a quarter of its usual count. Reported at once, the first morning: Cineworld Beverwijk once disappeared this way when its site changed how it writes dates. A cinema that moved to another source, or got yesterday's times because it failed, isn't counted. If more than four cinemas of one source drop at once, the source gets one issue instead. When the source is one of the shared readers we wrote ourselves (RSB, Luxor, C-Cinema, JSON-LD, Tricket, Pauly, Vista, Cinema Gouda: `REPAIRABLE` in `scraper/repair.py`), the issue goes to the repair job below, which may then change only that reader, `tests/test_<source>.py` and `tests/fixtures/<source>/`, and must keep every cinema of the reader at 30% or more of its usual count. Vue, Pathé, Cineville and Kinepolis are left to a person.

The nightly run opens one GitHub issue per problem site (label `scraper-broken`, so GitHub emails the owner) and closes it when the site works again. Meanwhile the site's earlier screenings stay listed until they have passed.

For **changed** sites and **empty** cinemas of a shared reader (at most two a night) the `repair` job tries to fix the parser:

1. `python -m scraper.repair record <id>` saves tonight's responses from the site in `.repair/<id>/`.
2. Claude Code edits the parser offline, on those saved pages: Claude Haiku first, then Sonnet, then Opus if the cheaper model's fix isn't accepted. Each attempt has a spending cap ($0.25, $1.50, $3.00). It may only read files, edit the parser, its test and its fixture, and run `python -m scraper.repair parse <id>` (the parser on the saved pages) and the tests. It has no web access, no git and no other commands.
3. `python -m scraper.repair verify <id>` decides, in code, whether the change may be pushed: only the parser, `tests/test_indie.py` and fixture files changed; the parser imports only text and date modules and uses no `open`, `eval`, `getattr` or `__dunder__` attributes; new test lines import nothing; all tests pass; and a live fetch finds sensible screenings (dates near today, plain titles, http links, at least 30% of the usual count; other venues on a shared module still work).
   If a model changed nothing and ends with `VERDICT: NO PROGRAMME` (the cinema's own site lists nothing: closed, on holiday, nothing scheduled), the stronger models aren't tried: the issue gets `needs-human` with the model's reading of the page, and closes itself once the cinema has showings again.
4. An accepted fix is committed to `main` with the model's summary and noted on the issue; the next nightly run confirms it and closes the issue. If no model's fix is accepted, the issue gets `needs-human` and the last check's output, and isn't tried again.

The scraper jobs check out the repository without stored git credentials; only the steps that push get the token, with git hooks switched off. The model's credential exists only in its own process: with federation a token that expires within minutes, with an API key the key itself (so give that a low spending limit).

**Setup (recommended, no stored key):** in the Claude Console, Settings → Workload identity → **Connect workload** → **GitHub Actions**, for repository `claude-payjeff/bioscoopradar` (subject prefix `repo:claude-payjeff/bioscoopradar:ref:refs/heads/`, audience `https://api.anthropic.com`). The rule's ids are in the workflow (`env` of the repair job); they are identifiers, not secrets, and repository variables with the same names (`ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_WORKSPACE_ID`) override them. The rule only accepts runs on `main`. At each attempt the repair job asks GitHub for a signed token and exchanges it at `api.anthropic.com/v1/oauth/token` for a short-lived Claude API token; nothing needs renewing. Set a monthly spend limit (e.g. $10) on the organization or the rule's workspace. **Alternative:** an API key as the repository secret `ANTHROPIC_API_KEY`. Without either, issues are still opened and closed; only the repair is off.

**Ticket links:** a parser can work while its links don't: the shop moved its pages, or a page only opens inside the cinema's own site. Each night `python -m scraper.linkcheck` opens the next screening's link of every cinema, as a visitor's browser would, and writes `data/linkcheck.json`. A link is broken when it ends on a 404, 410 or 5xx, or on an error page (`500.html`, `aspxerrorpath=`, `/404`). A bot check counts as unchecked, not broken. A cinema whose link failed two nights in a row goes in one GitHub issue, "Broken ticket links" (label `broken-ticket-links`), which updates itself and closes when every link opens again. Pathé links aren't checked: Pathé doesn't answer GitHub's servers. Neither are one-page shops (`…/#/book/3`), which answer 200 to any address.

TicketUnie's event pages (City of Wesopa, Calypso, De Fransche School) open only with a session number, which the theatre's own site makes up in the visitor's browser. Without one TicketUnie shows an error page. `app.js` (`withShopSession`) does the same: one random number per visit, sent only to TicketUnie and only when the visitor opens the link. The link check adds one too.

**Testing:** run the workflow by hand with **repair_test** set to a cinema id (e.g. `amphion-doetinchem`). The repair job then breaks that parser on purpose in its own copy (`python -m scraper.repair sabotage <id>` renames the HTML classes it looks for), lets the models fix it, runs all checks and shows the result, the cost and the diff in the run's summary. It pushes nothing and touches no issue. **repair** (a cinema id) runs a real repair on a site that isn't flagged.

## How location search works

- **Postcode or town:** the Dutch government's free [PDOK Locatieserver](https://api.pdok.nl/bzk/locatieserver/search/v3_1/) turns what you type into coordinates. No API key is needed, and it's called straight from the browser.
- **My location:** the browser's own geolocation. Only the town name is looked up (PDOK reverse geocoding). Coordinates are never put in the URL.
- **Distance:** straight-line distance (haversine), calculated in the browser. The radius can be 1, 3, 5, 10, 15, 25, 50 or 100 km, or all of NL (1 and 3 km are for people in a city). For a town that has a cinema, the first choice is that town alone ("Alleen Utrecht", `TOWN_ONLY` in `app.js`): it goes by the town in the cinema's address, not by distance, and is `km=alleen` in the URL.
- The chosen place and radius are remembered in `localStorage` and kept in the URL (`?plaats=Weesp&km=25`), so a link can be shared.
- The location is only asked for when someone taps "Gebruik mijn locatie". The city buttons on the start card use fixed centre points, so they need no lookup.

## How searching works

Typing filters the list, by title, genre, description, cinema and town. Capitals, accents and punctuation don't matter; when nothing fits, titles that differ by a letter or two do (`typoFilms`). Meanwhile a list under the field suggests films, each with its next showing near the visitor, and cinemas. A choice opens that film's or cinema's page, and choosing is never needed. When the chosen day has nothing, the page shows the next days and cinemas that do (`nextShowingsHtml`), as on a film page.

## Town, cinema and film pages

`python tools/build_pages.py` writes three kinds of page. Each is the full app opened on that town, cinema or film, plus plain HTML that search engines read without running scripts (a Dutch title and description, a canonical link, structured data, and the facts with links between the pages). The times themselves come from the app, live, so a page is never out of date.

- **Town pages**, one per town with a cinema (142 now), for example `bioscoop/utrecht/`: the town's cinemas with addresses, the films playing within 15 km this week, and nearby towns.
- **Cinema pages**, one per cinema we have times for (191 now), for example `bioscoop/utrecht/louis-hartloopercomplex-utrecht/`: the app shows only that cinema's programme, whatever the visitor's place or radius (`{ cinema: id }` in the page's preset). The HTML gives the address, the cinema's own website, this week's films and the town's other cinemas.
- **Children's films**, `kinderfilms/`: the home page with only children's films, the ages under the title, and opening on tomorrow from 18:00 (`{ kids: true }`). The HTML lists this week's films by Kijkwijzer age and by town (`kinderfilms/?plaats=Weesp` opens it on a town; share that link). `is_kids_film` in `tools/build_pages.py` follows the app's own filter; `tools/check_kids_page.js` compares them. The page names the school holiday from a week before it starts: add the next school year's dates (rijksoverheid.nl) to `HOLIDAYS`; without them it says "deze week".
- **English subtitles**, `english-subtitles/`: the home page with only showings that have English subtitles, in English unless the visitor chose Dutch (`{ subs: true, lang: 'en' }`). A showing gets the flag `ensub` only when the cinema says so: Cineville's subtitle languages, C-Cinema's and Cinecittà's own fields, or the title ("English subs"; `english_subs_label` in `scraper/common.py`). The same flag gives the "Engels ondertiteld" label and filter everywhere. The spoken language is Cineville's, not TMDB's, which names the producer's.
- **The film week in numbers**, `filmweek/`: today and the six days after it, for reading, sharing and quoting: the most shown films, the films only one cinema shows, the towns with the most choice (`week_figures` and `week_page`). A light page without the app, so `assets/count.js` counts its visits. Totals only: we don't offer the showtimes themselves as a download. Two titles of the same film show up here as "only in one cinema": add them to `registry/film_aliases.json`.
- **Town page titles** name the cinemas when a town has one or two ("Bioscoop Hoogeveen (Luxor): …", `town_title`), so a search for the cinema itself matches. Long titles drop "vandaag".
- **Film pages**, one per film playing this week (about 330), for example `film/avengers-doomsday/`: the app shows only that film, nearest cinema first (`{ film: id }`). The HTML gives the film's details, poster, scores and every town and cinema where it plays this week. The poster is also the link preview when the page is shared. These answer searches like "waar draait …". With nothing on the chosen day within the visitor's distance, the page lists the next showings instead: nearby on another day, or else at the nearest cinemas further away (`nextShowingsHtml` in `app.js`).

Film and cinema pages open on the first day with screenings when today has none. Pages for films that stopped playing, and cinemas without times, are removed. The script also writes the "Bioscopen per plaats" list at the bottom of the home page, `sitemap.xml` and `robots.txt`. The daily workflow runs it after the scrape. The output contains no dates, so pages only change when their content does.

The site lives at https://bioscoopradar.nl (the `CNAME` file connects it to GitHub Pages; DNS is at mijn.host). `SITE_URL` in `tools/build_pages.py` must match it. The sitemap is submitted in Google Search Console and Bing Webmaster Tools.

### Moving settings to another device

`assets/transfer.js` puts favourites, saved films and the film pass in a link (`/#overzetten=…`) or QR code. Everything is behind the `#`, so it never reaches a server; the place is left out. It is loaded only when opened, together with `assets/vendor/qrcode.js` ([qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) 2.0.4 by Kazuhiko Arase, MIT, unchanged).

## Film posters

The sources give a poster URL for about two-thirds of the films (those cover 99% of the screenings). The site loads nothing from other servers (see the privacy page), so `python tools/fetch_posters.py` keeps small copies on our own site:
- every night, after the scrape, it looks at the poster URL of each film that is playing;
- a poster it hasn't got yet is downloaded once, shrunk to 360 px wide WebP (about 25 kB) and saved as `posters/<hash>.webp`; `data/posters.json` maps film ids to those files;
- the file name comes from the poster's URL, so when a source switches to new artwork, the new poster is fetched the next night;
- posters of films that are no longer listed are deleted, and a failed download is retried after a week.

So a new film gets its poster the night after it first appears in a cinema's programme, usually when presale opens, a week or more before release. A film whose sources give no poster gets a plain tile with a film icon.

Every page shows the posters: a large poster card per film on computers, a smaller one beside the title on phones, and thumbnails in the "by time" and "by cinema" views. (`showImages` in `CONFIG` in `app.js` can turn them off.) The former test page https://bioscoopradar.nl/proef/ now forwards to the home page.

On a computer each film gets a large card: the poster on the left, a softly blurred copy of it as the card's background, the title, scores and a three-line summary beside it, and the times below. Phones keep a compact layout.

## Review scores (OMDb)

`python tools/fetch_languages.py` looks up each film's original language on TMDB (once per film, `data/languages.json`). The same answer has the film's genres. Together with the cinemas' own they fill the genre filter (`KINDS` in `tools/build_web_data.py`: ten choices; a visitor can pick several and sees films of any of them; a film can be in several, and one without a known genre is in none). `tools/build_web_data.py` combines it with what each cinema says about each showing: a Dutch film is Dutch spoken everywhere, a cinema's own "NL" or "OV" is kept, and when nobody really knows, the page shows no language.

`python tools/fetch_ratings.py` looks up each film on [OMDb](https://www.omdbapi.com/) and writes `data/ratings.json` (Metascore, IMDb rating and Rotten Tomatoes). It needs the free API key in the `OMDB_API_KEY` repository secret (1,000 requests a day; the script stops at 700); without a key it does nothing. A film only gets scores when OMDb has a film with exactly the same title, from the same year or one year off (the year comes from Cineville's `releaseYear`), so a new film is never given the scores of an older one with the same name. Scores are refreshed every 14 days; a film that wasn't found is tried again after 7 days. OMDb's data is licensed CC BY-NC 4.0, so the footer credits it whenever scores are shown. OMDb's search returns only ten results, so a common title is searched in the film's own year first.

A Metascore of 81 or more (Metacritic's "universal acclaim" band) gets a thin gold ring, and "Lovend" / "Acclaimed" under the large score on film pages (`ACCLAIM` in `app.js`). It isn't Metacritic's "Must-See" badge, which also needs at least 15 reviews: OMDb doesn't give that number, so we don't use the name.

OMDb only knows a film by its English title, so foreign films at film houses ('Le fabuleux destin d'Amélie Poulain') aren't found there. With a free [TMDB](https://www.themoviedb.org/settings/api) key in the `TMDB_API_KEY` secret (the "API Key" or the longer "API Read Access Token", either works), a film OMDb misses is looked up on TMDB by its original or Dutch title, under the same title-and-year rule, and TMDB's IMDb number is used to get the scores from OMDb. Films found this way add TMDB's required notice to the footer. Without the key this step is skipped. Like the posters, the scores appear on every page.

## Trailers

`tools/fetch_trailers.py` finds a YouTube trailer per film after the scores: the cinema's own link first
(C-Cinema and Pauly sites list one), else TMDB with the `TMDB_API_KEY` secret, by the film's IMDb number
or exactly the same title and year. An official Dutch trailer is preferred, then English. The film's
page links to it on YouTube; nothing from YouTube loads on our pages. Cineville has trailers too, but
as large video files on its own paid image service, so we don't play them from our pages.
`data/trailers.json` keeps the result; misses are retried after 7 days, finds checked after 30.

## The cinema registry (`data/cinemas.json`)

250 cinemas: 67 chain cinemas, 100 film theatres and 83 independents. Each record looks like this:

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

## Visitor counts (GoatCounter)

`countVisit()` in `app.js` sends one count per page view to https://bioscoopradar.goatcounter.com (the dashboard, behind the account's login): the page's path without its query (so never the place someone searched), the page title, the screen size and the referring site's address only. There's no outside script (the few lines are our own) and no cookies; GoatCounter keeps only totals. It counts only on bioscoopradar.nl itself and never in automated browsers, so tests and local copies don't count. To leave your own browser out, open https://bioscoopradar.nl/#toggle-goatcounter once in it (on each device); it stores `skipgc` in that browser's localStorage, like GoatCounter's own script. The same link switches it back on. This works whatever the IP address, unlike GoatCounter's "Ignore IPs" setting, which needs exact matches and IPv6 addresses change often. To switch it off, empty `statsUrl` in `CONFIG`, take its host out of the CSP and update the privacy page.

**Ticket clicks.** `countClick()` counts a click on any link to a cinema's ticket page or website as a GoatCounter *event*, named `kaartjes/<cinema>/<film>` (or `website/<cinema>[/<film>]` where a cinema sells no tickets online) and titled "film · cinema". Links get their name from `goAttr()` as `data-go`; a middle click (new tab) counts too. Same request, same rules (bioscoopradar.nl only, no automated browsers, not with `skipgc`), no referrer or screen size. In the dashboard, filter on `kaartjes/` for all ticket clicks, or on `kaartjes/<cinema-id>` for one cinema: the evidence of how many visitors each cinema gets from here. `tools/check_click_counts.js` (run by `tests/test_click_counts.py`) checks it with GoatCounter's requests caught, never sent.

## Running locally

```bash
python -m http.server 8000
```

Then open http://localhost:8000. Opening the file directly (`file://`) won't work, because the browser blocks loading the JSON files.

## Styling, security and privacy

- **CSS is built, not loaded from a CDN.** `assets/site.css` comes from `assets/tailwind.in.css` and `tailwind.config.js`. After adding or changing Tailwind classes in `index.html`, `app.js`, `privacy/` or `tools/build_pages.py`, run `python tools/build_css.py` (needs Node; the daily workflow runs it too). The Inter font is served from `assets/fonts/` (SIL Open Font License).
- **Content-Security-Policy.** Every page carries a CSP meta tag: scripts, styles and fonts only from this site, and network requests only to this site, PDOK and GoatCounter. So: no inline `<script>` code, no `onclick=` attributes and no `style=` attributes. Buttons use `data-action="name"` (handled by `ACTIONS` at the end of `app.js`), and town pages pass their settings as a JSON block (`<script type="application/json" id="br-page">`). If you add an outside service, add its host to the CSP in `index.html` and mention it on the privacy page.
- **Text size.** The two sizes most of the site is set in are a step larger than Tailwind's (`tailwind.config.js`: 13 and 15 px). A+ in the header makes everything a quarter larger (a fifth on phones) by raising the root font size, so give sizes in `rem`, not `px`. The choice is in localStorage; `assets/text-size.js` applies it before the page is drawn.
- **Times are ticket buttons.** Amber means the time opens the cinema's ticket page, grey that it only opens the cinema's website. Each card says so once above its times (`pickTimeHtml`); a row in the list by time has its own "Kaartjes".
- **Privacy page** (`privacy/`, Dutch and English): no cookies, no tracking, anonymous visit counts through GoatCounter, settings kept in the browser's localStorage, location only on click, lookups through PDOK, hosting on GitHub Pages. Keep it accurate when anything changes. It gives info@bioscoopradar.nl as the contact address.
- **Language:** the site is in Dutch for everyone until a visitor picks English, which is remembered. `?lang=en` also works.

## About and privacy pages

`over/` and `privacy/` are written by hand, in Dutch and English on one page. `over/` says who makes the site and why, where to send corrections or removal requests, and credits the sources (TMDB's terms ask for their logo: `assets/credits/tmdb.svg`, unchanged). `privacy/` names who is responsible, the legal basis for the visitor counts and the switch to turn them off (`#toggle-goatcounter`). Update both when the data or its sources change.

## Data and licences

- Code: AGPL-3.0 (see `LICENSE`). Anyone may reuse and change it; whoever runs a changed version as a public website must offer its visitors the source code of that version, as this site does with the "Broncode" link in its footer. (Until 21 Dec 2026 the code was GPL-3.0.) The licence covers the code only, not the data and images below.
- Cinema locations: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0, with gaps filled from Cineville's public theatre list. `data/cinemas.json` is a derived database and is likewise available under the ODbL.
- Postcode and place lookup: [PDOK](https://www.pdok.nl), CC BY 4.0.
- Showtimes and film details are © the cinemas. They're shown with a link back to each cinema's own booking page.
- Film posters are © their studios and distributors. The site keeps small copies (`posters/`) only to show which film is meant, next to the film's showtimes; they are not covered by this repository's licence.
- Scores: Metascore, IMDb rating and Rotten Tomatoes come through the [OMDb API](https://www.omdbapi.com/) under CC BY-NC 4.0, which allows **non-commercial** use only. Some films are found through [TMDB](https://www.themoviedb.org/) ("This product uses the TMDB API but is not endorsed or certified by TMDB."). Both are credited in the site's footer. Check OMDb's terms again before the site earns money in any way (ads, sponsors, paid features); donations to cover costs are worth checking too.
- Pathé API notes and test fixtures come from [pathe-cli](https://github.com/o-x-e-y/pathe-cli) (MIT).
- No data from filmladder.nl or other listing sites is used. (An early test version borrowed the original Mijn FilmLadder feed; it was removed on 19 Dec 2026.)
