// =========================================================================
// CONFIG
// =========================================================================
// Town pages (bioscoop/<town>/, written by tools/build_pages.py) carry a JSON block
// <script type="application/json" id="br-page">: { base: '../../', slug, place: { label, lat, lon }, intro: { nl, en } }.
// Posters and review scores show on every page; a page with { images: false } would leave them out.
// Film pages (film/<id>/) carry { film: id } and show only that film; cinema pages
// (bioscoop/<town>/<cinema>/) carry { cinema: id } and show only that cinema, whatever the radius.
// kinderfilms/ carries { kids: true }: the home page with only children's films; english-subtitles/ { subs: true },
// only showings with English subtitles, in English ({ lang: 'en' }) unless the visitor chose Dutch.
// It is data, not code, so the Content-Security-Policy can forbid inline scripts.
const PAGE = (() => {
  const el = document.getElementById('br-page');
  if (!el) return null;
  try { return JSON.parse(el.textContent); } catch (e) { console.error(e); return null; }
})();
const BASE = (PAGE && PAGE.base) || './';
const APP_VERSION = new URL(document.currentScript.src).search;   // '?v=…', for the scripts loaded later
const FOCUS_FILM = (PAGE && PAGE.film) || null;
const FOCUS_CINEMA = (PAGE && PAGE.cinema) || null;
const KIDS_PAGE = !!(PAGE && PAGE.kids);
const SUBS_PAGE = !!(PAGE && PAGE.subs);

const CONFIG = {
  cinemasUrl: BASE + 'data/cinemas.json',
  // Written daily by tools/build_web_data.py (schema 3): the films, and one file per day.
  filmsUrl: BASE + 'data/films.json',
  daysUrl: BASE + 'data/days/',
  pdok: 'https://api.pdok.nl/bzk/locatieserver/search/v3_1',
  defaultRadiusKm: 15,
  radiusSteps: [1, 3, 5, 10, 15, 25, 50, 100, 0],
  // Posters (tools/fetch_posters.py) and scores (tools/fetch_ratings.py) come with the films.
  showImages: !(PAGE && PAGE.images === false),
  // Anonymous visit counts (GoatCounter). Empty = off. When set, its host must also be in the
  // Content-Security-Policy (connect-src) and the privacy page must say so.
  statsUrl: 'https://bioscoopradar.goatcounter.com/count',
};

const STORAGE_KEY_FAVS = 'bioscoopradar_favorites_v1';
const STORAGE_KEY_LOC = 'bioscoopradar_location_v1';
const STORAGE_KEY_VIEW = 'bioscoopradar_view_v1';
const STORAGE_KEY_PASS = 'bioscoopradar_pass_v1';
const STORAGE_KEY_KIDS_AGE = 'bioscoopradar_kids_age_v1';
const STORAGE_KEY_SAVED = 'bioscoopradar_saved_films_v1';

// Film passes: a visitor with one only wants the cinemas where it works.
const PASSES = {
  cineville: { name: 'Cineville', short: 'Cineville', test: c => !!c.cineville },
  pathe: { name: 'Pathé Unlimited', short: 'Pathé', test: c => c.chain === 'Pathé' },
};
// Screen formats in the order the format menu lists them; any others follow alphabetically.
const FORMAT_ORDER = ['IMAX', 'Dolby Cinema', '4DX', 'ScreenX', 'Infinity Vision', '70mm', '3D', 'Dolby Atmos'];

// One-tap shortcuts on the start card. Fixed centre points, so a tap needs no lookup
// and never asks the browser for the visitor's position.
// tools/build_pages.py reads this list too: its town pages use the same centre points.
const CITIES = [
  ['Amsterdam', 52.3728, 4.8936], ['Rotterdam', 51.9225, 4.4792], ['Den Haag', 52.0786, 4.2887],
  ['Utrecht', 52.0907, 5.1214], ['Eindhoven', 51.4416, 5.4697], ['Groningen', 53.2194, 6.5665],
  ['Tilburg', 51.5555, 5.0913], ['Almere', 52.3508, 5.2647], ['Breda', 51.5719, 4.7683],
  ['Nijmegen', 51.8126, 5.8372], ['Arnhem', 51.9851, 5.8987], ['Haarlem', 52.3874, 4.6462],
  ['Enschede', 52.2215, 6.8937], ['Zwolle', 52.5168, 6.0830], ['Maastricht', 50.8514, 5.6910],
  ['Leiden', 52.1601, 4.4970], ['Den Bosch', 51.6978, 5.3037], ['Amersfoort', 52.1561, 5.3878],
  ['Apeldoorn', 52.2112, 5.9699], ['Leeuwarden', 53.2012, 5.7999],
];

// Same rule as slugify() in tools/build_pages.py.
function townSlug(name) {
  return name.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/'/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

// =========================================================================
// HELPERS
// =========================================================================
const ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => ESC_MAP[ch]);
}

function safeUrl(url) {
  try {
    const u = new URL(url, location.href);
    return (u.protocol === 'https:' || u.protocol === 'http:') ? u.href : '#';
  } catch (e) { return '#'; }
}

function toLocalIsoDate(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function haversineKm(lat1, lon1, lat2, lon2) {
  const R = 6371;
  const toRad = d => d * Math.PI / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

function formatKm(km) {
  if (km == null) return '';
  return km < 10 ? `${km.toFixed(1)} km` : `${Math.round(km)} km`;
}

function parsePoint(wkt) {
  const m = /POINT\(([-\d.]+) ([-\d.]+)\)/.exec(wkt || '');
  return m ? { lon: parseFloat(m[1]), lat: parseFloat(m[2]) } : null;
}

// Shorten PDOK display names: "Weesp, Amsterdam, Noord-Holland" -> "Weesp"
function shortPlaceLabel(doc) {
  const name = doc.weergavenaam || '';
  if (doc.type === 'postcode') {
    const m = /(\d{4}\s?[A-Z]{2})\s+(.+)$/.exec(name);
    return m ? `${m[1]} ${m[2]}` : name;
  }
  if (doc.type === 'gemeente') return name.replace(/^Gemeente\s+/, '');
  return name.split(',')[0];
}

// =========================================================================
// STORAGE (falls back to memory inside sandboxed iframes)
// =========================================================================
const memoryStorage = {};
let usingMemoryStorage = false;
const safeStorage = {
  getItem(key) {
    if (!usingMemoryStorage) {
      try { return window.localStorage.getItem(key); } catch (e) { usingMemoryStorage = true; }
    }
    return Object.prototype.hasOwnProperty.call(memoryStorage, key) ? memoryStorage[key] : null;
  },
  setItem(key, value) {
    if (!usingMemoryStorage) {
      try { window.localStorage.setItem(key, value); return; } catch (e) { usingMemoryStorage = true; }
    }
    memoryStorage[key] = String(value);
  },
  removeItem(key) {
    if (!usingMemoryStorage) {
      try { window.localStorage.removeItem(key); return; } catch (e) { usingMemoryStorage = true; }
    }
    delete memoryStorage[key];
  },
};

// =========================================================================
// LANGUAGE (Dutch / English)
// =========================================================================
// Strings are plain text unless used with data-i18n-html (our own markup only).
// Functions take an object of values; plurals are handled inside them.
const STRINGS = {
  en: {
    pageTitle: 'Bioscoopradar — Films playing near you',
    pageDescription: 'Find films playing at cinemas near you anywhere in the Netherlands. Filter by distance, kids films, NL dubbed or original version.',
    tagline: 'Films playing near you, anywhere in the Netherlands',
    searchLabel: 'Search films, cinemas, genres',
    searchPlaceholder: 'Search a film or cinema',
    clearSearch: 'Clear search',
    locationLabel: 'Postcode or city',
    locationPlaceholder: 'Postcode or city (e.g. 1381 or Weesp)',
    clearLocation: 'Clear location',
    myLocation: 'My location',
    myLocationSuffix: 'my location',
    locating: 'Locating…',
    within: 'Distance', onlyTown: v => `Only ${v.place}`,
    allOfNL: 'All of NL',
    kidsOnly: 'Kids Films Only', kidsShort: 'Kids films',
    langAll: 'All',
    enSubs: 'English subs', enSubsTitle: 'With English subtitles', subsLink: 'Films with English subtitles', weekLink: 'The film week in numbers (in Dutch)',
    nlSpoken: 'Dutch spoken',
    nlSpokenTitle: 'Dutch spoken: dubbed, or a Dutch film',
    ovSubtitled: 'Original language (OV)',
    ovSubtitledTitle: 'Original version (OV): in its own language, usually with Dutch subtitles',
    bothVersions: 'Dutch spoken and original language', versionUnknown: 'Language not stated',
    noDialogue: 'No Dialogue',
    favsOnly: 'Favourites Only', favsShort: 'Favourites',
    cinemas: 'Cinemas',
    sortLabel: 'Sort films by',
    sortDistance: 'Sort: nearest first',
    sortRating: 'Sort: best score',
    sortShowtimes: 'Sort: most times',
    sortTitle: 'Sort: title (A–Z)',
    byFilm: 'By Film',
    byCinema: 'By Cinema',
    sessionOnly: '<strong>Session-only mode:</strong> this browser blocks storage here, so your location and favourites last for this visit only.',
    dismiss: 'Dismiss',
    loading: 'Loading cinemas and showtimes…',
    loadFailed: 'Sorry — the cinema list could not be loaded. Please refresh the page.',
    dayLoadFailed: 'This day could not be loaded. Tap the day again, or reload the page.',
    whereTitle: "What's on near you?",
    whereText: "Tap your city, use your location or type your postcode. You'll see straight away what starts next.",
    useMyLocation: 'Use my location',
    typePostcode: 'Type postcode or town',
    orPickCity: 'Or pick a city',
    byTime: 'By Time',
    byTimeNeedsLocation: 'Choose a place first to see screenings by start time',
    upNext: 'Starting soon',
    upNextText: v => `Every screening ${v.where}, from now on. Tap one for tickets.`,
    dayByTime: v => `${v.day}, by start time`,
    dayByTimeText: v => `Every screening ${v.where}. Tap one for tickets.`,
    nearPlace: v => v.town ? `in ${v.town}` : `within ${v.km} km of ${v.place}`, inRange: v => v.town ? `in ${v.town}` : `within ${v.km} km`,
    startsNow: 'starting now',
    inMinutes: v => v.n < 60 ? `in ${v.n} min` : `in ${Math.floor(v.n / 60)} h${v.n % 60 ? ' ' + (v.n % 60) : ''}`,
    tickets: 'Tickets', timeForTickets: 'Choose a time to get tickets',
    textLarger: 'Larger text', textNormal: 'Normal text',
    website: 'Website',
    showMore: v => `Show ${v.n} more`,
    moreCinemas: v => `${v.n} more cinemas`,
    nShowtimes: v => `${v.n} showtime${v.n === 1 ? '' : 's'}`,
    tomorrowFrom: 'Tomorrow',
    nothingLeftToday: "That's it for today nearby. Here's tomorrow.", noMatchToday: "Nothing found for the rest of today. Here's tomorrow.",
    townsTitle: 'Cinemas by town',
    townsText: 'Every cinema and showtime in a town, on one page.',
    show: 'Show',
    resetFilters: 'Reset filters',
    searchWider: 'Search wider',
    countingOff: 'Your visits are no longer counted in this browser.', countingBackOn: 'Your visits are counted again in this browser.',
    aboutLink: 'About this site',
    kidsLink: 'Kids films in cinemas', kidsPromo: 'Going with children? See all kids films, by age and by town',
    privacyLink: 'Privacy & cookies', transferLink: 'Move settings to another device', transferFailed: 'Could not open this. Please try again.', sourceLink: 'Source code (AGPL)',
    credits: 'Cinema locations © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener" class="text-amber-400 hover:underline">OpenStreetMap contributors</a> (ODbL). Postcode lookup by <a href="https://www.pdok.nl" target="_blank" rel="noopener" class="text-amber-400 hover:underline">PDOK</a>. Your location is not stored by us.',
    starHint: 'Star the cinemas you visit most. Saved in this browser.',
    close: 'Close',
    enlargePoster: v => `Larger poster of ${v.title}`, aboutFilm: 'More about this film',
    trailer: 'Watch the trailer', trailerTitle: 'Opens the trailer on YouTube, in a new window',
    filterCinemas: 'Filter cinemas',
    filterPlaceholder: 'Filter by name or city...',
    onlyInRadius: 'Only within radius',
    clearStars: 'Clear stars',
    done: 'Done',
    today: 'Today',
    tomorrow: 'Tomorrow',
    place: 'place', municipality: 'municipality', postcode: 'postcode',
    noGeolocation: 'Location is not available in this browser — type your postcode instead',
    showingNear: v => `Showing cinemas near ${v.place}`,
    permissionDenied: 'Location permission was denied — type your postcode or city instead',
    noPosition: 'Could not get your location — type your postcode or city instead',
    lookupFailed: 'Location lookup failed — please try again',
    notFound: v => `Couldn't find "${v.q}" — try a postcode or town name`,
    kijkwijzer: 'Kijkwijzer',
    allAges: 'All ages',
    ageTitle: v => v.n ? `Kijkwijzer age rating: suitable from ${v.n} years` : 'Kijkwijzer age rating: suitable for all ages',
    imdbRating: 'IMDb rating', audienceRating: 'Audience rating', moviemeterRating: 'MovieMeter rating',
    metascoreTitle: v => `Metascore ${v.n}/100: the average of critics' reviews (Metacritic)`,
    acclaimTitle: '81 or higher: acclaimed by nearly all critics',
    acclaim: 'Acclaimed',
    imdbTitle: v => `IMDb rating ${v.n}/10: the average of IMDb users' votes`,
    rtTitle: v => `Rotten Tomatoes: ${v.n}% of critics' reviews are positive`,
    scoresCredit: 'Review scores (Metacritic, IMDb, Rotten Tomatoes) via',
    tmdbCredit: 'This website uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by',
    addFav: 'Add to favourites', removeFav: 'Remove from favourites',
    bookScreening: 'Book this screening', cinemaWebsite: 'Cinema website',
    cinemasNationwide: v => `${v.n} cinemas across the Netherlands`,
    nCinemas: v => `${v.n} cinema${v.n === 1 ? '' : 's'}`,
    inNL: 'in the Netherlands',
    withShowtimes: v => `${v.n} with programme`,
    notCovered: v => `${v.n} cinema${v.n === 1 ? '' : 's'} in this area ${v.n === 1 ? "isn't" : "aren't"} covered yet — check their own websites for now.`,
    kids: 'Kids',
    nearest: 'nearest',
    minutes: v => `${v.n} min`,
    noDataNear: v => `We don't have showtimes for cinemas near ${v.place} yet`,
    noCinemasWithin: v => `No cinemas ${v.range}`,
    stillAdding: v => `There ${v.n === 1 ? 'is 1 cinema' : `are ${v.n} cinemas`} ${v.range}, but we're still adding their programmes. Try a wider radius in the meantime.`,
    tryWider: 'Try a wider radius.',
    dayparts: 'Time of day', part_: 'All day', part_morning: 'Morning', part_afternoon: 'Afternoon', part_evening: 'Evening', part_late: 'Late',
    partTitle_: 'At any time', partTitle_morning: 'Before 12:00', partTitle_afternoon: '12:00 to 17:00', partTitle_evening: 'From 17:00', partTitle_late: 'From 21:00',
    promise: 'Arthouse and small cinemas too · No ads · No account',
    cinemasHidden: v => `${v.n} cinema${v.n === 1 ? '' : 's'} hidden`,
    noneThisDay: 'No showtimes on this day', noneThisDayText: 'Pick another day.', noneThisDayWider: 'Pick another day, or search wider.',
    filmOver: 'No more showtimes known', filmOverText: 'No cinema has this film in its programme for the coming days.',
    nextToday: 'Nothing more today, but on these days:', nextFarSearch: v => `Not ${v.near} in the coming days. Further away:`,
    allShowings: v => `All days and cinemas for ${v.title}`, checkingDays: 'Looking at the other days…',
    nothingFound: v => `Nothing found for “${v.q}”`, nothingFoundText: 'Check the spelling, or search for part of the title. We only list films showing in the coming week.',
    suggestions: 'Films and cinemas', cinemaLabel: 'Cinema', suggOver: 'No more showings this week', suggCinemas: v => v.n === 1 ? 'In 1 cinema' : `In ${v.n} cinemas`,
    suggFar: v => `Not ${v.range}, but in ${v.city} (${v.dist})`,
    nextNear: v => `Not on ${v.day}. Next showings:`,
    nextFar: v => `Not ${v.near} in the coming days. It is on here:`,
    noMatch: 'No showtimes match your filters',
    noMatchText: 'Try turning off the Kids, Language or Favourites filter, searching wider, or picking another day.',
    hintKids: 'Kids films only', hintNL: 'Dutch spoken', hintOV: 'Original language (OV)',
    hintFavs: v => `Favourites (${v.n})`,
    onlyOwn: v => v.name ? `Only ${v.name}` : `Only your ${v.n} favourites`,
    noneAtOwn: v => v.name ? `No showtimes at ${v.name} on this day` : 'No showtimes at your favourite cinemas on this day',
    noneAtOwnText: 'You haven’t chosen a place, so this list has only the cinemas you starred.',
    toDay: v => `Go to ${v.day}`, chooseAPlace: 'Choose a place', allFilmsNL: 'All films in the Netherlands',
    hintPass: v => `${v.name} cinemas`, hintFormat: v => `${v.name} only`,
    myCinemas: 'My cinemas', chooseCinemas: 'Choose cinemas', passLabel: 'Your film pass', passNone: 'All cinemas',
    passHint: 'Only show cinemas where your pass works. Saved in this browser.',
    formatLabel: 'Screen or special showing', formatAll: 'All formats',
    genreLabel: 'Genre', genrePick: 'choose one or more', genreAll: 'All genres',
    genre_action: 'Action & adventure', genre_comedy: 'Comedy', genre_romance: 'Romance', genre_drama: 'Drama', genre_scifi: 'Sci-fi & fantasy',
    genre_thriller: 'Thriller & crime', genre_horror: 'Horror', genre_animation: 'Animation', genre_documentary: 'Documentary', genre_music: 'Music & musical',
    kidsAgeAsk: 'How old?', kidsAgeAll: 'All', kidsAgeHint: v => `age ${v.r}`,
    kidsAgeTitle: v => v.k ? `Kids films rated Kijkwijzer ${v.k}, and those without a rating` : 'Kids films up to Kijkwijzer 9, and those without a rating',
    specialGroup: 'Special screenings', specialAll: 'All special screenings',
    special_sneak: 'Sneak preview', special_voorpremiere: 'Preview', special_premiere: 'Premiere',
    special_qa: 'With Q&A', special_intro: 'With introduction',
    specialShort_sneak: 'Sneak', specialShort_voorpremiere: 'Preview', specialShort_premiere: 'Premiere',
    specialShort_qa: 'Q&A', specialShort_intro: 'Intro',
    filmPageLink: v => `All showtimes of ${v.title}`,
    yourCinemas: 'Your cinemas', alsoNearby: 'Also nearby', otherCinemas: 'Other cinemas',
    inYourCinemas: 'In your cinemas', elsewhere: 'Elsewhere in the Netherlands', atYours: 'in your cinemas',
    choosePlace: 'Choose a place for films nearby',
    favTip: "Star the cinemas you go to most: they'll be shown first from now on.", favTipBtn: 'Choose cinemas',
    shareShowing: v => `Share or add to calendar: ${v.title} ${v.time}`, share: 'Share', addToCalendar: 'Calendar',
    linkCopied: 'Link copied', pickTime: 'Time',
    shareText: v => `Fancy ${v.title}? ${v.day} at ${v.time}, ${v.cinema}.`,
    sharedShowing: 'Shared with you', sharedGone: 'This screening is no longer listed. Other times are below.',
    calendarTickets: 'Tickets', calendarVia: 'Via bioscoopradar.nl. The film starts after about 15 minutes of ads and trailers.',
    filters: 'Filters', change: 'Change', searchToggle: 'Search', filmLanguage: 'Film language',
    showResults: v => `Show ${v.what}`, removeFilter: v => `Remove filter: ${v.name}`,
    zeroResults: '0 results',
    nFilms: v => `${v.n} film${v.n === 1 ? '' : 's'}`,
    coverageFooter: v => `Showtimes currently available for ${v.covered} of ${v.total} cinemas in the Netherlands — more are being added.`,
    updated: v => `Showtimes updated ${v.when}`,
    cinemaFallback: 'cinema',
    addedFav: v => `Added ${v.name} to favourites`,
    removedFav: v => `Removed ${v.name} from favourites`,
    save: 'Save', saved: 'Saved',
    saveFilm: v => `Save ${v.title}`, unsaveFilm: v => `Remove ${v.title} from your saved films`,
    savedToast: v => `${v.title} saved. Your saved films are above the list.`, unsavedToast: v => `${v.title} removed from your saved films`,
    savedFilms: v => `Saved films (${v.n})`, savedNear: v => `${v.n} near you`,
    savedNone: 'Not showing anywhere this week. It stays here in case it comes back.',
    savedFar: v => `Not ${v.range}. Nearest: ${v.cinema} (${v.where}), ${v.when}`,
    savedMore: v => v.n === 1 ? '1 more showing this week' : `${v.n} more showings this week`,
    savedPlaces: v => `This week in ${v.n === 1 ? '1 cinema' : `${v.n} cinemas`}. Choose a place to see what is near you.`,
    hasShowtimes: '● Programme available', notCoveredYet: '○ Not covered yet',
    nMore: v => `${v.n} more — type to filter.`,
    noCinemasMatch: 'No cinemas match.',
    nFavourites: v => `${v.n} favourite${v.n === 1 ? '' : 's'}`,
    clearedFavs: 'Cleared favourite cinemas',
    map: 'Map',
    genres: {},
  },
  nl: {
    pageTitle: 'Bioscoopradar — Films bij jou in de buurt',
    pageDescription: 'Vind films in bioscopen bij jou in de buurt, overal in Nederland. Filter op afstand, kinderfilms, Nederlands gesproken of originele versie.',
    tagline: 'Films bij jou in de buurt, overal in Nederland',
    searchLabel: 'Zoek films, bioscopen, genres',
    searchPlaceholder: 'Zoek een film of bioscoop',
    clearSearch: 'Zoekopdracht wissen',
    locationLabel: 'Postcode of plaats',
    locationPlaceholder: 'Postcode of plaats (bijv. 1381 of Weesp)',
    clearLocation: 'Locatie wissen',
    myLocation: 'Mijn locatie',
    myLocationSuffix: 'mijn locatie',
    locating: 'Locatie zoeken…',
    within: 'Afstand', onlyTown: v => `Alleen ${v.place}`,
    allOfNL: 'Heel Nederland',
    kidsOnly: 'Alleen kinderfilms', kidsShort: 'Kinderfilms',
    langAll: 'Alle',
    enSubs: 'Engels ondertiteld', enSubsTitle: 'Met Engelse ondertiteling', subsLink: 'Films met Engelse ondertiteling', weekLink: 'De filmweek in cijfers',
    nlSpoken: 'Nederlands gesproken',
    nlSpokenTitle: 'Nederlands gesproken: nagesynchroniseerd, of een Nederlandse film',
    ovSubtitled: 'Ondertiteld (OV)',
    ovSubtitledTitle: 'Originele versie (OV): in de eigen taal van de film, meestal met Nederlandse ondertiteling',
    bothVersions: 'Nederlands gesproken en ondertiteld', versionUnknown: 'Taal niet vermeld',
    noDialogue: 'Zonder dialoog',
    favsOnly: 'Alleen favorieten', favsShort: 'Favorieten',
    cinemas: 'Bioscopen',
    sortLabel: 'Sorteer films op',
    sortDistance: 'Sorteer: dichtstbij',
    sortRating: 'Sorteer: beste score',
    sortShowtimes: 'Sorteer: meeste tijden',
    sortTitle: 'Sorteer: titel (A–Z)',
    byFilm: 'Per film',
    byCinema: 'Per bioscoop',
    sessionOnly: '<strong>Alleen voor dit bezoek:</strong> deze browser blokkeert opslag hier, dus je locatie en favorieten worden niet bewaard.',
    dismiss: 'Sluiten',
    loading: 'Bioscopen en voorstellingen laden…',
    loadFailed: 'Sorry, de lijst met bioscopen kon niet worden geladen. Ververs de pagina.',
    dayLoadFailed: 'Deze dag kon niet worden geladen. Tik nog eens op de dag of ververs de pagina.',
    whereTitle: 'Wat draait er bij jou in de buurt?',
    whereText: 'Tik op je stad, gebruik je locatie of typ je postcode. Dan zie je meteen wat er straks begint.',
    useMyLocation: 'Gebruik mijn locatie',
    typePostcode: 'Postcode of plaats typen',
    orPickCity: 'Of kies een stad',
    byTime: 'Op tijd',
    byTimeNeedsLocation: 'Kies eerst een plaats om voorstellingen op begintijd te zien',
    upNext: 'Straks te zien',
    upNextText: v => `Alle voorstellingen ${v.where}, vanaf nu. Tik erop voor kaartjes.`,
    dayByTime: v => `${v.day}, op begintijd`,
    dayByTimeText: v => `Alle voorstellingen ${v.where}. Tik erop voor kaartjes.`,
    nearPlace: v => v.town ? `in ${v.town}` : `binnen ${v.km} km van ${v.place}`, inRange: v => v.town ? `in ${v.town}` : `binnen ${v.km} km`,
    startsNow: 'begint nu',
    inMinutes: v => v.n < 60 ? `over ${v.n} min` : `over ${Math.floor(v.n / 60)} u${v.n % 60 ? ' ' + (v.n % 60) : ''}`,
    tickets: 'Kaartjes', timeForTickets: 'Kies een tijd voor kaartjes',
    textLarger: 'Grotere tekst', textNormal: 'Normale tekst',
    website: 'Website',
    showMore: v => `Nog ${v.n} tonen`,
    moreCinemas: v => `Nog ${v.n} bioscopen`,
    nShowtimes: v => `${v.n} ${v.n === 1 ? 'voorstelling' : 'voorstellingen'}`,
    tomorrowFrom: 'Morgen',
    nothingLeftToday: 'Vandaag draait er in de buurt niets meer. Dit is morgen.', noMatchToday: 'Voor vandaag niets meer gevonden. Dit is morgen.',
    townsTitle: 'Bioscopen per plaats',
    townsText: 'Alle bioscopen en filmtijden in een plaats, op één pagina.',
    show: 'Toon',
    resetFilters: 'Filters wissen',
    searchWider: 'Zoek verder weg',
    countingOff: 'Je bezoeken worden in deze browser niet meer geteld.', countingBackOn: 'Je bezoeken worden in deze browser weer geteld.',
    aboutLink: 'Over deze site',
    kidsLink: 'Kinderfilms in de bioscoop', kidsPromo: 'Met kinderen naar de film? Bekijk alle kinderfilms, per leeftijd en per plaats',
    privacyLink: 'Privacy en cookies', transferLink: 'Instellingen overzetten', transferFailed: 'Dit kon niet geopend worden. Probeer het nog eens.', sourceLink: 'Broncode (AGPL)',
    credits: 'Locaties van bioscopen © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener" class="text-amber-400 hover:underline">OpenStreetMap-bijdragers</a> (ODbL). Postcodes via <a href="https://www.pdok.nl" target="_blank" rel="noopener" class="text-amber-400 hover:underline">PDOK</a>. Je locatie wordt niet door ons opgeslagen.',
    starHint: 'Geef de bioscopen waar je het vaakst komt een ster. Wordt bewaard in deze browser.',
    close: 'Sluiten',
    enlargePoster: v => `Grotere poster van ${v.title}`, aboutFilm: 'Meer over deze film',
    trailer: 'Bekijk de trailer', trailerTitle: 'Opent de trailer op YouTube, in een nieuw venster',
    filterCinemas: 'Filter bioscopen',
    filterPlaceholder: 'Filter op naam of plaats...',
    onlyInRadius: 'Alleen binnen de straal',
    clearStars: 'Sterren wissen',
    done: 'Klaar',
    today: 'Vandaag',
    tomorrow: 'Morgen',
    place: 'plaats', municipality: 'gemeente', postcode: 'postcode',
    noGeolocation: 'Locatie is niet beschikbaar in deze browser. Typ je postcode.',
    showingNear: v => `Bioscopen bij ${v.place}`,
    permissionDenied: 'Geen toestemming voor je locatie. Typ je postcode of plaats.',
    noPosition: 'Je locatie kon niet worden bepaald. Typ je postcode of plaats.',
    lookupFailed: 'Locatie opzoeken mislukt. Probeer het opnieuw.',
    notFound: v => `"${v.q}" niet gevonden. Probeer een postcode of plaatsnaam.`,
    kijkwijzer: 'Kijkwijzer',
    allAges: 'Alle leeftijden',
    ageTitle: v => v.n ? `Kijkwijzer-leeftijd: geschikt vanaf ${v.n} jaar` : 'Kijkwijzer-leeftijd: geschikt voor alle leeftijden',
    imdbRating: 'IMDb-score', audienceRating: 'Publieksscore', moviemeterRating: 'MovieMeter-score',
    metascoreTitle: v => `Metascore ${v.n}/100: het gemiddelde van recensies door critici (Metacritic)`,
    acclaimTitle: '81 of hoger: vrijwel alle critici zijn lovend',
    acclaim: 'Lovend',
    imdbTitle: v => `IMDb-score ${v.n}/10: het gemiddelde van stemmen door IMDb-gebruikers`,
    rtTitle: v => `Rotten Tomatoes: ${v.n}% van de recensies door critici is positief`,
    scoresCredit: 'Recensiescores (Metacritic, IMDb, Rotten Tomatoes) via',
    tmdbCredit: 'Deze website gebruikt TMDB en de TMDB-API’s, maar is niet goedgekeurd of gecertificeerd door',
    addFav: 'Toevoegen aan favorieten', removeFav: 'Verwijderen uit favorieten',
    bookScreening: 'Reserveer deze voorstelling', cinemaWebsite: 'Website van de bioscoop',
    cinemasNationwide: v => `${v.n} bioscopen in heel Nederland`,
    nCinemas: v => `${v.n} ${v.n === 1 ? 'bioscoop' : 'bioscopen'}`,
    inNL: 'in Nederland',
    withShowtimes: v => `${v.n} met programma`,
    notCovered: v => `Van ${v.n === 1 ? '1 bioscoop' : `${v.n} bioscopen`} in deze buurt ${v.n === 1 ? 'hebben we het programma' : 'hebben we de programma’s'} nog niet. Kijk voorlopig op hun eigen website.`,
    kids: 'Kinderfilm',
    nearest: 'dichtstbij',
    minutes: v => `${v.n} min`,
    noDataNear: v => `We hebben nog geen voorstellingen van bioscopen bij ${v.place}`,
    noCinemasWithin: v => `Geen bioscopen ${v.range}`,
    stillAdding: v => `Er ${v.n === 1 ? 'is 1 bioscoop' : `zijn ${v.n} bioscopen`} ${v.range}, maar hun programma’s voegen we nog toe. Probeer intussen een grotere straal.`,
    tryWider: 'Probeer een grotere straal.',
    dayparts: 'Tijd van de dag', part_: 'Hele dag', part_morning: 'Ochtend', part_afternoon: 'Middag', part_evening: 'Avond', part_late: 'Laat',
    partTitle_: 'Op elk tijdstip', partTitle_morning: 'Voor 12:00', partTitle_afternoon: '12:00 tot 17:00', partTitle_evening: 'Vanaf 17:00', partTitle_late: 'Vanaf 21:00',
    promise: 'Ook filmhuizen en kleine bioscopen · Geen reclame · Geen account',
    cinemasHidden: v => `${v.n} ${v.n === 1 ? 'bioscoop' : 'bioscopen'} verborgen`,
    noneThisDay: 'Geen voorstellingen op deze dag', noneThisDayText: 'Kies een andere dag.', noneThisDayWider: 'Kies een andere dag, of zoek verder weg.',
    filmOver: 'Geen voorstellingen meer bekend', filmOverText: 'Geen bioscoop heeft deze film de komende dagen op het programma.',
    nextToday: 'Vandaag niets meer, wel op deze dagen:', nextFarSearch: v => `De komende dagen niet ${v.near}. Verder weg wel:`,
    allShowings: v => `Alle dagen en bioscopen voor ${v.title}`, checkingDays: 'Andere dagen bekijken…',
    nothingFound: v => `Niets gevonden voor “${v.q}”`, nothingFoundText: 'Controleer de spelling, of zoek op een deel van de titel. Hier staan alleen films die de komende week draaien.',
    suggestions: 'Films en bioscopen', cinemaLabel: 'Bioscoop', suggOver: 'Geen voorstellingen meer deze week', suggCinemas: v => v.n === 1 ? 'In 1 bioscoop' : `In ${v.n} bioscopen`,
    suggFar: v => `Niet ${v.range}, wel in ${v.city} (${v.dist})`,
    nextNear: v => `Niet op ${v.day}. Eerstvolgende voorstellingen:`,
    nextFar: v => `De komende dagen niet ${v.near}. Hier draait de film wel:`,
    noMatch: 'Geen voorstellingen met deze filters',
    noMatchText: 'Zet het kinder-, taal- of favorietenfilter uit, zoek verder weg, of kies een andere dag.',
    hintKids: 'Alleen kinderfilms', hintNL: 'Nederlands gesproken', hintOV: 'Ondertiteld (OV)',
    hintFavs: v => `Favorieten (${v.n})`,
    onlyOwn: v => v.name ? `Alleen ${v.name}` : `Alleen je ${v.n} favorieten`,
    noneAtOwn: v => v.name ? `Geen voorstellingen bij ${v.name} op deze dag` : 'Geen voorstellingen bij je favoriete bioscopen op deze dag',
    noneAtOwnText: 'Je hebt nog geen plaats gekozen. Daarom zie je hier alleen de bioscopen met jouw ster.',
    toDay: v => `Naar ${v.day}`, chooseAPlace: 'Kies een plaats', allFilmsNL: 'Alle films in Nederland',
    hintPass: v => `${v.name}-bioscopen`, hintFormat: v => `Alleen ${v.name}`,
    myCinemas: 'Mijn bioscopen', chooseCinemas: 'Bioscopen kiezen', passLabel: 'Jouw filmpas', passNone: 'Alle bioscopen',
    passHint: 'Toon alleen bioscopen waar je pas geldt. Wordt bewaard in deze browser.',
    formatLabel: 'Zaal of voorstelling', formatAll: 'Alle formaten',
    genreLabel: 'Genre', genrePick: 'kies er een of meer', genreAll: 'Alle genres',
    genre_action: 'Actie & avontuur', genre_comedy: 'Komedie', genre_romance: 'Romantiek', genre_drama: 'Drama', genre_scifi: 'Sci-fi & fantasy',
    genre_thriller: 'Thriller & misdaad', genre_horror: 'Horror', genre_animation: 'Animatie', genre_documentary: 'Documentaire', genre_music: 'Muziek & musical',
    kidsAgeAsk: 'Hoe oud?', kidsAgeAll: 'Alle', kidsAgeHint: v => `${v.r} jaar`,
    kidsAgeTitle: v => v.k ? `Kinderfilms met Kijkwijzer ${v.k}, en die zonder leeftijd` : 'Kinderfilms tot en met Kijkwijzer 9, en die zonder leeftijd',
    specialGroup: 'Bijzondere voorstellingen', specialAll: 'Alle bijzondere voorstellingen',
    special_sneak: 'Sneak preview', special_voorpremiere: 'Voorpremière', special_premiere: 'Première',
    special_qa: 'Met Q&A', special_intro: 'Met inleiding',
    specialShort_sneak: 'Sneak', specialShort_voorpremiere: 'Voorpremière', specialShort_premiere: 'Première',
    specialShort_qa: 'Q&A', specialShort_intro: 'Inleiding',
    filmPageLink: v => `Alle voorstellingen van ${v.title}`,
    yourCinemas: 'Jouw bioscopen', alsoNearby: 'Ook in de buurt', otherCinemas: 'Andere bioscopen',
    inYourCinemas: 'In jouw bioscopen', elsewhere: 'Elders in Nederland', atYours: 'in jouw bioscopen',
    choosePlace: 'Kies je plaats voor films in de buurt',
    favTip: 'Geef de bioscopen waar je vaak komt een ster: dan staan ze voortaan bovenaan.', favTipBtn: 'Kies bioscopen',
    shareShowing: v => `Delen of in je agenda zetten: ${v.title} ${v.time}`, share: 'Delen', addToCalendar: 'In agenda',
    linkCopied: 'Link gekopieerd', pickTime: 'Tijd',
    shareText: v => `Zin in ${v.title}? ${v.day} om ${v.time} in ${v.cinema}.`,
    sharedShowing: 'Doorgestuurd', sharedGone: 'Deze voorstelling staat niet meer in de agenda. Hieronder zie je wanneer de film nog draait.',
    calendarTickets: 'Kaartjes', calendarVia: 'Via bioscoopradar.nl. De film begint na zo’n 15 minuten reclame en trailers.',
    filters: 'Filters', change: 'Wijzigen', searchToggle: 'Zoeken', filmLanguage: 'Taal van de film',
    showResults: v => `Toon ${v.what}`, removeFilter: v => `Filter weghalen: ${v.name}`,
    zeroResults: '0 resultaten',
    nFilms: v => `${v.n} film${v.n === 1 ? '' : 's'}`,
    coverageFooter: v => `Voorstellingen nu beschikbaar voor ${v.covered} van de ${v.total} bioscopen in Nederland. Er komen er steeds meer bij.`,
    updated: v => `Voorstellingen bijgewerkt ${v.when}`,
    cinemaFallback: 'bioscoop',
    addedFav: v => `${v.name} toegevoegd aan favorieten`,
    removedFav: v => `${v.name} verwijderd uit favorieten`,
    save: 'Bewaar', saved: 'Bewaard',
    saveFilm: v => `Bewaar ${v.title}`, unsaveFilm: v => `Haal ${v.title} uit je bewaarde films`,
    savedToast: v => `${v.title} bewaard. Je bewaarde films staan boven de lijst.`, unsavedToast: v => `${v.title} uit je bewaarde films gehaald`,
    savedFilms: v => `Bewaarde films (${v.n})`, savedNear: v => `${v.n} bij jou in de buurt`,
    savedNone: 'Draait deze week nergens. Hij blijft hier staan, voor als hij terugkomt.',
    savedFar: v => `Niet ${v.range}. Dichtstbij: ${v.cinema} (${v.where}), ${v.when}`,
    savedMore: v => v.n === 1 ? 'nog 1 voorstelling deze week' : `nog ${v.n} voorstellingen deze week`,
    savedPlaces: v => `Deze week in ${v.n === 1 ? '1 bioscoop' : `${v.n} bioscopen`}. Kies een plaats om te zien wat er bij jou in de buurt draait.`,
    hasShowtimes: '● Programma beschikbaar', notCoveredYet: '○ Nog niet beschikbaar',
    nMore: v => `Nog ${v.n}. Typ om te filteren.`,
    noCinemasMatch: 'Geen bioscopen gevonden.',
    nFavourites: v => `${v.n} ${v.n === 1 ? 'favoriet' : 'favorieten'}`,
    clearedFavs: 'Favoriete bioscopen gewist',
    map: 'Kaart',
    genres: {
      Action: 'Actie', Adventure: 'Avontuur', Animation: 'Animatie', Biography: 'Biografie', Comedy: 'Komedie',
      Crime: 'Misdaad', Documentary: 'Documentaire', Drama: 'Drama', Family: 'Familie', Fantasy: 'Fantasy',
      History: 'Geschiedenis', Horror: 'Horror', Music: 'Muziek', Musical: 'Musical', Mystery: 'Mysterie',
      Romance: 'Romantiek', 'Sci-Fi': 'Sciencefiction', Sport: 'Sport', Thriller: 'Thriller', War: 'Oorlog',
      Western: 'Western', Children: 'Kinderen', Kids: 'Kinderfilm',
    },
  },
};
const STORAGE_KEY_UI_LANG = 'bioscoopradar_lang_v1';
const LOCALES = { nl: 'nl-NL', en: 'en-GB' };

function initialUiLang() {
  const fromUrl = new URLSearchParams(location.search).get('lang');
  if (fromUrl === 'nl' || fromUrl === 'en') return fromUrl;
  const saved = safeStorage.getItem(STORAGE_KEY_UI_LANG);
  if (saved === 'nl' || saved === 'en') return saved;
  // Dutch for everyone until they pick English: many Dutch people run their phone or
  // browser in English, so the browser language says little. Search engines get Dutch too.
  return PAGE && PAGE.lang === 'en' ? 'en' : 'nl';
}
let uiLang = initialUiLang();

function t(key, values) {
  const entry = STRINGS[uiLang][key] ?? STRINGS.en[key] ?? key;
  return typeof entry === 'function' ? entry(values || {}) : entry;
}
function genreLabel(g) { return STRINGS[uiLang].genres[g] || g; }
function locale() { return LOCALES[uiLang]; }

// "Weesp" or "Weesp (my location)"; a GPS fix without a place name is just "My location".
function placeName(loc) { return loc ? (loc.label || t('myLocation')) : ''; }
function displayLabel(loc) {
  if (!loc) return '';
  if (loc.source !== 'gps') return loc.label;
  return loc.label ? `${loc.label} (${t('myLocationSuffix')})` : t('myLocation');
}

function applyStaticText() {
  document.documentElement.lang = uiLang;
  if (PAGE) {
    // Town pages keep their own Dutch title and description; only the visible intro follows the language.
    const intro = (PAGE.intro || {})[uiLang] || (PAGE.intro || {}).nl;
    if (intro) {
      document.getElementById('pageIntroTitle').textContent = intro.title;
      document.getElementById('pageIntroText').textContent = intro.text;
    }
  } else {
    document.title = t('pageTitle');
    document.querySelector('meta[name="description"]').setAttribute('content', t('pageDescription'));
  }
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll('[data-i18n-html]').forEach(el => { el.innerHTML = t(el.dataset.i18nHtml); });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  document.querySelectorAll('[data-i18n-title]').forEach(el => { el.title = t(el.dataset.i18nTitle); });
  document.querySelectorAll('[data-i18n-aria]').forEach(el => { el.setAttribute('aria-label', t(el.dataset.i18nAria)); });
  renderTextSize();
  document.querySelectorAll('.ui-lang-btn').forEach(btn => {
    const active = btn.dataset.uiLang === uiLang;
    btn.setAttribute('aria-pressed', String(active));
    btn.className = `ui-lang-btn px-2.5 py-1 rounded-lg text-xs font-bold transition ${active ? 'bg-amber-500 text-zinc-950' : 'text-zinc-400 hover:text-white'}`;
  });
}

// Larger text: one button that says what it does next, A+ or back with A−. Remembered on this device.
const STORAGE_KEY_TEXT = 'bioscoopradar_text_v1';   // read by assets/text-size.js, before the page is drawn
function largeText() { return document.documentElement.classList.contains('large-text'); }
function toggleTextSize() {
  const large = document.documentElement.classList.toggle('large-text');
  if (large) safeStorage.setItem(STORAGE_KEY_TEXT, 'large');
  else safeStorage.removeItem(STORAGE_KEY_TEXT);
  renderTextSize();
}
function renderTextSize() {
  const btn = document.getElementById('textSizeBtn');
  btn.textContent = largeText() ? 'A−' : 'A+';
  btn.title = t(largeText() ? 'textNormal' : 'textLarger');
  btn.setAttribute('aria-label', btn.title);
}

function setUiLang(lang) {
  if (lang === uiLang || !STRINGS[lang]) return;
  uiLang = lang;
  safeStorage.setItem(STORAGE_KEY_UI_LANG, lang);
  const params = new URLSearchParams(location.search);
  if (params.has('lang')) { params.set('lang', lang); history.replaceState(null, '', location.pathname + '?' + params + location.hash); }
  applyStaticText();
  DATE_OPTIONS = buildDateOptions();
  renderDateButtons();
  document.getElementById('locationInput').value = displayLabel(state.location);
  if (!document.getElementById('loadingState').classList.contains('hidden')) return;
  renderAgeChips();
  renderFormatOptions();
  renderFooter();
  render();
  if (!document.getElementById('theaterModal').classList.contains('hidden')) renderTheaterModalList();
}

// =========================================================================
// DATES
// =========================================================================
function buildDateOptions() {
  const base = new Date();
  base.setHours(12, 0, 0, 0);
  const opts = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(base);
    d.setDate(base.getDate() + i);
    let label;
    if (i === 0) label = t('today');
    else if (i === 1) label = t('tomorrow');
    else label = d.toLocaleDateString(locale(), { weekday: 'short', day: 'numeric' });
    opts.push({ iso: toLocalIsoDate(d), label, fullLabel: d.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }) });
  }
  return opts;
}
let DATE_OPTIONS = buildDateOptions();

// A short cross-fade for a bigger change of what is shown (another day, another view): see
// "Page transitions" in assets/tailwind.in.css. Without support, or with less motion asked for,
// the change is made at once.
const LESS_MOTION = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
function withTransition(update) {
  if (!document.startViewTransition || (LESS_MOTION && LESS_MOTION.matches) || document.hidden) return update();
  // A quick second press skips the first animation; that is fine, not an error.
  document.startViewTransition(update).ready.catch(() => {});
}

function renderDateButtons() {
  const container = document.getElementById('dateSelector');
  container.innerHTML = DATE_OPTIONS.map(opt =>
    `<button data-date="${opt.iso}" title="${esc(opt.fullLabel)}" class="date-btn max-sm:flex-auto max-sm:px-0.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition whitespace-nowrap">${esc(opt.label)}</button>`
  ).join('');
  container.querySelectorAll('.date-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      state.date = btn.dataset.date;
      if (dayStatus.get(state.date) === 'failed') dayStatus.delete(state.date);   // try again
      withTransition(render);
    });
  });
}

// =========================================================================
// STATE & DATA
// =========================================================================
let cinemas = [];                 // registry: every cinema in NL
const cinemaById = new Map();
const aliasToCinemaId = new Map(); // legacy / feed ids -> registry id
let movies = [];                  // normalized showtime data
let cinemasWithData = new Set();  // registry ids we have the programme of (some may have nothing on this week)
let dataUpdatedAt = null;
let posterByFilm = {};            // film id -> 'posters/<hash>.webp'
let ratingByFilm = {};            // film id -> { metacritic, imdb, rt }
let ratingsViaTmdb = false;       // some films were found through TMDB: its notice goes in the footer
let favoriteTheaterIds = new Set();
let distanceCache = new Map();    // cinemaId -> km for the current location

const state = {
  search: '',
  date: DATE_OPTIONS[0].iso,
  daypart: '',                    // '' or a DAYPARTS key, on whatever day is chosen
  kidsOnly: KIDS_PAGE,
  age: '',          // with kidsOnly: '' (up to 9), 'AL', '6', '9' or '12': the oldest Kijkwijzer age shown
  language: SUBS_PAGE ? 'EN' : 'ALL',
  favsOnly: false,
  pass: '',                       // '' or a PASSES key; remembered
  format: '',                     // '' or a screen format such as 'IMAX'
  genres: [],                     // from GENRE_CHOICES; a film needs only one of them
  sortBy: 'distance',
  view: 'now',                    // 'now' (by start time), 'movie' or 'theater'; remembered once chosen
  location: null,                 // { label, lat, lon, source: 'search' | 'gps' }
  radiusKm: CONFIG.defaultRadiusKm,   // 0 = all of NL, TOWN_ONLY = the cinemas in the chosen town itself
};

// Times of day, from the first start time up to (not including) the second. "Late" is the end of
// "evening". Screenings just after midnight count as late.
const DAYPARTS = { morning: ['05:00', '12:00'], afternoon: ['12:00', '17:00'], evening: ['17:00', '29:00'], late: ['21:00', '29:00'] };
function inDaypart(time, part) {
  if (!part) return true;
  const at = time < '05:00' ? `${Number(time.slice(0, 2)) + 24}${time.slice(2)}` : time;
  return at >= DAYPARTS[part][0] && at < DAYPARTS[part][1];
}

function getCinema(id) { return cinemaById.get(id); }

function distanceTo(cinemaId) {
  if (!state.location) return null;
  if (distanceCache.has(cinemaId)) return distanceCache.get(cinemaId);
  const c = getCinema(cinemaId);
  const km = (c && typeof c.lat === 'number') ? haversineKm(state.location.lat, state.location.lon, c.lat, c.lon) : null;
  distanceCache.set(cinemaId, km);
  return km;
}

// "Only Utrecht": the cinemas whose address is in the chosen town, however large it is, and none of the
// towns around it. Offered only for a town that has a cinema. Two places can share a name (Hengelo),
// so a cinema must also be near.
const TOWN_ONLY = 'town';
const TOWN_MAX_KM = 25;
const TOWN_ALIASES = { 's-gravenhage': 'den-haag', 's-hertogenbosch': 'den-bosch' };   // as townSlug() writes them
const townKeys = new Map();   // asked for every showing
function townKey(name) {
  if (!townKeys.has(name)) { const slug = townSlug(name || ''); townKeys.set(name, TOWN_ALIASES[slug] || slug); }
  return townKeys.get(name);
}
function townName(loc) { return ((loc && loc.label) || '').replace(/^\d{4}(\s?[A-Z]{2})?\s+/, ''); }   // "3511 AB Utrecht"
function inOwnTown(cinemaId) {
  const km = distanceTo(cinemaId);
  return km != null && km <= TOWN_MAX_KM && townKey(getCinema(cinemaId).city) === townKey(townName(state.location));
}
function ownTown() { return state.location && cinemas.some(c => inOwnTown(c.id)) ? townName(state.location) : ''; }
// Another place, without a cinema of its own: back to a distance.
function settleRadius() {
  if (state.radiusKm === TOWN_ONLY && state.location && cinemas.length && !ownTown()) state.radiusKm = CONFIG.defaultRadiusKm;
}
function validRadius(value) { return value === TOWN_ONLY ? value : CONFIG.radiusSteps.includes(Number(value)) ? Number(value) : null; }
// For the texts: near = "within 15 km of Utrecht", range = "within 15 km"; or both "in Utrecht".
function rangeText() {
  const v = { km: state.radiusKm, place: placeName(state.location), town: state.radiusKm === TOWN_ONLY ? townName(state.location) : '' };
  return { near: t('nearPlace', v), range: t('inRange', v) };
}

function isInRange(cinemaId) {
  if (!state.location || !state.radiusKm) return true;
  if (state.radiusKm === TOWN_ONLY) return inOwnTown(cinemaId);
  const km = distanceTo(cinemaId);
  return km != null && km <= state.radiusKm;
}

// The home page (and kinderfilms/, english-subtitles/) is about the visitor's own cinemas too, however far away; a town page is about its town.
const HOME = !PAGE || KIDS_PAGE || SUBS_PAGE;

// Without a place, the home page opens on the starred cinemas instead of asking for one. Decided when
// the page opens or the place is cleared, so the first star does not turn the list upside down.
let openedOnFavorites = false;
let askedByTime = false;   // "Op tijd" pressed before a place was chosen
function decideOwnStart() {
  openedOnFavorites = HOME && !state.location && favoriteTheaterIds.size > 0;
}
function ownStart() {
  return openedOnFavorites && !state.location
    && (cinemaById.size ? [...favoriteTheaterIds].some(id => cinemaById.has(id)) : favoriteTheaterIds.size > 0);
}
// Whether the page has something to show without asking for a place first.
function placeSettled() { return !!state.location || ownStart(); }

// By start time without a place, the list has only the starred cinemas. The page says so with a chip
// that takes it away: otherwise a star given once looks like a filter nobody can find.
function onlyOwnCinemas() { return ownStart() && effectiveView() === 'now' && !state.search.trim() && !state.favsOnly; }
function ownCinemaName() {
  const own = [...favoriteTheaterIds].map(getCinema).filter(Boolean);
  return { n: own.length, name: own.length === 1 ? own[0].name : '' };
}
// The next day on which a starred cinema shows anything (known without loading the days themselves).
function nextOwnDay() {
  const days = new Set();
  for (const [ref, places] of Object.entries(cinemaDays)) if (favoriteTheaterIds.has(cinemaIdFor(ref))) for (const i of places) days.add(scheduleDays[i]);
  return DATE_OPTIONS.find(o => o.iso > state.date && days.has(o.iso));
}
function showAllFilms() {
  state.view = 'movie';
  safeStorage.setItem(STORAGE_KEY_VIEW, state.view);
  render();
}
function goToNextOwnDay() {
  const next = nextOwnDay();
  if (!next) return;
  state.date = next.iso;
  render();
}

// Whether a cinema belongs in the list: near the chosen place, or starred. By start time without a
// place only the starred ones (the whole country would be thousands of rows), unless searching.
function isListed(cinemaId) {
  if (HOME && favoriteTheaterIds.has(cinemaId)) return true;
  if (ownStart() && effectiveView() === 'now' && !state.search.trim()) return false;
  return isInRange(cinemaId);
}

function compareCinemas(a, b) {
  const favDiff = (favoriteTheaterIds.has(b.id) ? 1 : 0) - (favoriteTheaterIds.has(a.id) ? 1 : 0);
  if (favDiff !== 0) return favDiff;
  if (state.location) {
    const da = distanceTo(a.id) ?? Infinity;
    const db = distanceTo(b.id) ?? Infinity;
    if (da !== db) return da - db;
  }
  return a.name.localeCompare(b.name);
}

// Internal shape: movies [{ id, title, genres, kijkwijzer, isKids, language, duration, synopsis, url,
//   ratings, showtimes: [{ cinemaId, day, time, version, url, flags }] }]
// language is 'NL' / 'OV' / 'AL' when every screening of the week agrees, 'MIX' when they differ
// and '' when no cinema says; a screening's version is '' when its language isn't known
// (worked out by tools/build_web_data.py, since a page may not have loaded every day).

// Schema 3, written by tools/build_web_data.py:
//   data/films.json       { days, covered, formats, ratingsSource, films: {id: {title, runtime, poster, ratings, language, ...}} }
//   data/days/<day>.json  { day, urlPrefix: {cinema: prefix}, shows: {cinema: [[film, "HH:MM", version, url, flags]]} }
// A page loads the films and the day it shows, then the other days in the background (film and
// cinema pages, which open on their first day with screenings, load every day at once).
let filmMeta = {};                // film id -> its entry in films.json
let scheduleDays = [];            // days that have a day file
let knownFormats = [];            // screen formats this week (for the dropdown)
let knownSpecials = [];           // special screenings this week: sneak, voorpremiere, premiere, qa, intro
let cinemaDays = {};              // cinema (as the day files name it) -> places in scheduleDays
const movieById = new Map();
const dayLoads = new Map();       // day -> Promise, once asked for
const dayStatus = new Map();      // day -> 'loading' | 'loaded' | 'failed'
let cinemasLoaded = null;         // Promise: day files need the registry to place their cinemas

async function loadCinemas() {
  const res = await fetch(CONFIG.cinemasUrl, { cache: 'no-cache' });
  if (!res.ok) throw new Error(`Could not load cinema list (${res.status})`);
  const data = await res.json();
  cinemas = data.cinemas || [];
  cinemaById.clear();
  aliasToCinemaId.clear();
  for (const c of cinemas) {
    cinemaById.set(c.id, c);
    for (const alias of c.aliases || []) aliasToCinemaId.set(alias, c.id);
  }
}

function cinemaIdFor(ref) { return cinemaById.has(ref) ? ref : aliasToCinemaId.get(ref); }

// Only whole, plausible numbers from the scores reach the page.
function cleanRatings(r) {
  const clean = {};
  if (!r || typeof r !== 'object') return clean;
  if (Number.isInteger(r.metacritic) && r.metacritic >= 0 && r.metacritic <= 100) clean.metacritic = r.metacritic;
  if (typeof r.imdb === 'number' && r.imdb >= 0 && r.imdb <= 10) clean.imdb = r.imdb;
  if (Number.isInteger(r.rt) && r.rt >= 0 && r.rt <= 100) clean.rt = r.rt;
  return clean;
}

// The film as the page uses it, made when its first screening arrives.
function movieFor(fid) {
  if (movieById.has(fid)) return movieById.get(fid);
  const f = Object.prototype.hasOwnProperty.call(filmMeta, fid) ? filmMeta[fid] : null;
  if (!f || typeof f !== 'object') return null;
  const movie = {
    id: fid,
    title: f.title || fid,
    genres: Array.isArray(f.genres) ? f.genres : [],
    kinds: Array.isArray(f.kinds) ? f.kinds : [],   // GENRE_CHOICES, from the cinemas' genres and TMDB's
    kijkwijzer: f.kijkwijzer || null,
    isKids: !!f.isKids,
    language: ['NL', 'OV', 'AL', 'MIX'].includes(f.language) ? f.language : '',   // over the whole week
    duration: Number(f.runtime) || null,
    synopsis: f.synopsis || '',
    url: f.url || '',
    trailer: typeof f.trailer === 'string' && /^[A-Za-z0-9_-]{11}$/.test(f.trailer) ? f.trailer : '',   // a YouTube video id
    ratings: ratingByFilm[fid] || {},
    showtimes: [],
  };
  movieById.set(fid, movie);
  movies.push(movie);
  return movie;
}

async function loadFilms() {
  const res = await fetch(CONFIG.filmsUrl, { cache: 'no-cache' });
  if (!res.ok) throw new Error(`Could not load the films (${res.status})`);
  const data = await res.json();
  if (data.schemaVersion !== 3 || !data.films || typeof data.films !== 'object') throw new Error('unexpected format');
  filmMeta = data.films;
  scheduleDays = Array.isArray(data.days) ? data.days.filter(d => /^\d{4}-\d{2}-\d{2}$/.test(d)) : [];
  knownFormats = Array.isArray(data.formats) ? data.formats.filter(f => typeof f === 'string' && f) : [];
  knownSpecials = Array.isArray(data.specials) ? data.specials.filter(f => SPECIALS.includes(f)) : [];
  cinemaDays = data.cinemaDays && typeof data.cinemaDays === 'object' ? data.cinemaDays : {};
  dataUpdatedAt = data.updatedAt || null;
  ratingsViaTmdb = /TMDB/.test(data.ratingsSource || '');
  for (const [fid, f] of Object.entries(filmMeta)) {
    if (CONFIG.showImages && f && /^[0-9a-f]{16}$/.test(f.poster || '')) posterByFilm[fid] = `posters/${f.poster}.webp`;
    const r = cleanRatings(f && f.ratings);
    if (Object.keys(r).length) ratingByFilm[fid] = r;
  }
  // Cinemas whose programme was read count as covered, also when they have nothing on this week.
  await cinemasLoaded;
  for (const ref of Array.isArray(data.covered) ? data.covered : []) {
    const cid = cinemaIdFor(ref);
    if (cid) cinemasWithData.add(cid);
  }
}

// TicketUnie's event pages (City of Wesopa, Calypso, De Fransche School) only open with a
// session number, which the theatre's own site makes up in the visitor's browser. Without one
// TicketUnie shows an error page, so we do the same: one random number per visit, made here and
// sent only to TicketUnie, and only when the visitor opens the link.
const TICKETUNIE = /^https:\/\/secure\.ticketunie\.com\/Widgets\/\d+\/\d+\/TicketShop\/\d+\/\?/;
let ticketUnieSession = '';
function withShopSession(url) {
  if (!TICKETUNIE.test(url) || /[?&]syncID=/.test(url)) return url;
  if (!ticketUnieSession) {
    const b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    const h = [...b].map(x => x.toString(16).padStart(2, '0')).join('');
    ticketUnieSession = `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
  }
  return url + '&syncID=' + ticketUnieSession;
}

function addDay(day, data) {
  if (!data || data.schemaVersion !== 3 || data.day !== day || !data.shows || typeof data.shows !== 'object') {
    throw new Error('unexpected format');
  }
  const prefixes = data.urlPrefix && typeof data.urlPrefix === 'object' ? data.urlPrefix : {};
  const unknown = [];
  for (const [ref, rows] of Object.entries(data.shows)) {
    const cid = cinemaIdFor(ref);
    if (!cid) { unknown.push(ref); continue; }
    if (!Array.isArray(rows)) continue;
    cinemasWithData.add(cid);
    const prefix = typeof prefixes[ref] === 'string' ? prefixes[ref] : '';
    for (const row of rows) {
      if (!Array.isArray(row) || !/^\d{2}:\d{2}$/.test(row[1] || '')) continue;
      const movie = movieFor(row[0]);
      if (!movie) continue;
      const [, time, version, url, flags] = row;
      movie.showtimes.push({ cinemaId: cid, day, time, version: version || '', url: typeof url === 'string' ? withShopSession(prefix + url) : '',
                             flags: flags ? String(flags).split(',').filter(Boolean) : [] });
    }
  }
  if (unknown.length) console.warn('Showtimes for cinemas missing from the registry:', unknown);
}

// Fetches a day once (again after a failure). A day without a file has no screenings.
// Asks for a day's file before the list of films says it exists. Today's nearly always does, and on a
// slow connection this saves a round trip; loadDay() uses the answer.
const earlyDays = new Map();
const fetchDay = day => fetch(`${CONFIG.daysUrl}${day}.json`, { cache: 'no-cache' });
function askDayEarly(day) {
  const answer = fetchDay(day);
  answer.catch(() => {});   // loadDay() reports it
  earlyDays.set(day, answer);
}

function loadDay(day) {
  if (dayLoads.has(day)) return dayLoads.get(day);
  const load = (async () => {
    if (!scheduleDays.includes(day)) { dayStatus.set(day, 'loaded'); return; }
    dayStatus.set(day, 'loading');
    try {
      // 'no-cache' keeps a copy but asks the server every time: an unchanged file comes back as
      // "304 Not Modified" (no download), a new one straight away. Never older than the server's.
      const [res] = await Promise.all([earlyDays.get(day) || fetchDay(day), cinemasLoaded]);
      earlyDays.delete(day);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      addDay(day, await res.json());
      dayStatus.set(day, 'loaded');
    } catch (e) {
      console.warn('Showtimes could not be loaded:', day, e);
      dayStatus.set(day, 'failed');
      earlyDays.delete(day);
      dayLoads.delete(day);
    }
  })();
  dayLoads.set(day, load);
  return load;
}

// The days a film or cinema page needs first: those of its film or cinema (and a shared showing's).
function focusDays() {
  const places = new Set();
  const add = list => { if (Array.isArray(list)) list.forEach(i => places.add(i)); };
  if (FOCUS_FILM) add((filmMeta[FOCUS_FILM] || {}).on);
  if (FOCUS_CINEMA) for (const [ref, list] of Object.entries(cinemaDays)) if (cinemaIdFor(ref) === FOCUS_CINEMA) add(list);
  const days = [...places].map(i => scheduleDays[i]).filter(d => DATE_OPTIONS.some(o => o.iso === d));
  if (sharedParams && !days.includes(sharedParams.day)) days.push(sharedParams.day);
  return days;
}

function dayLoaded(day) { return dayStatus.get(day) === 'loaded' || (scheduleDays.length > 0 && !scheduleDays.includes(day)); }

function allDaysLoaded() { return DATE_OPTIONS.every(o => dayLoaded(o.iso) || dayStatus.get(o.iso) === 'failed'); }
function loadAllDays() {
  if (!scheduleDays.length) return Promise.resolve();   // the list of films isn't here yet
  return Promise.all(DATE_OPTIONS.filter(o => dayStatus.get(o.iso) !== 'failed').map(o => loadDay(o.iso)));
}

// After the first screen: the other days, tomorrow first, when the browser has a moment.
function loadOtherDays() {
  const rest = DATE_OPTIONS.map(o => o.iso).filter(d => !dayLoads.has(d) && dayStatus.get(d) !== 'failed');
  if (!rest.length) return;
  const go = () => rest.reduce((p, d) => p.then(() => loadDay(d)), Promise.resolve()).then(renderSavedFilms);
  if ('requestIdleCallback' in window) requestIdleCallback(go, { timeout: 2000 }); else setTimeout(go, 500);
}

// =========================================================================
// PERSISTENCE
// =========================================================================
function loadPersistedState() {
  try {
    const savedFavs = safeStorage.getItem(STORAGE_KEY_FAVS);
    if (savedFavs) favoriteTheaterIds = new Set(JSON.parse(savedFavs));
  } catch (e) { /* ignore */ }
  try {
    const savedLoc = safeStorage.getItem(STORAGE_KEY_LOC);
    if (savedLoc) {
      const loc = JSON.parse(savedLoc);
      state.radiusKm = validRadius(loc.radiusKm) ?? state.radiusKm;
      if (loc.location && typeof loc.location.lat === 'number') {
        state.location = loc.location;
        if (state.location.source === 'gps') state.location.label = String(state.location.label || '').replace(/^My location$/, '').replace(/ \(my location\)$/, '');
      }
    }
  } catch (e) { /* ignore */ }
  // A town page is about that town, whatever place was used last time.
  if (PAGE && PAGE.place) state.location = { ...PAGE.place, source: 'town' };
  loadSavedFilms();
  const savedPass = safeStorage.getItem(STORAGE_KEY_PASS);
  if (savedPass && PASSES[savedPass]) state.pass = savedPass;
  const savedAge = safeStorage.getItem(STORAGE_KEY_KIDS_AGE);
  if (KID_AGES.some(([k]) => k === savedAge)) state.age = savedAge;
  const savedView = safeStorage.getItem(STORAGE_KEY_VIEW);
  if (['now', 'movie', 'theater'].includes(savedView)) state.view = savedView;
  // A film page lists its cinemas, a cinema page its programme (not saved as the visitor's choice).
  if (FOCUS_FILM) state.view = 'movie';
  if (FOCUS_CINEMA) state.view = 'theater';
  if (usingMemoryStorage) document.getElementById('storageFallbackBanner').classList.remove('hidden');
}

function saveFavorites() {
  safeStorage.setItem(STORAGE_KEY_FAVS, JSON.stringify([...favoriteTheaterIds]));
}

function saveLocation() {
  safeStorage.setItem(STORAGE_KEY_LOC, JSON.stringify({ location: state.location, radiusKm: state.radiusKm }));
  // Shareable URL. GPS positions are shared only as the place name, never as coordinates.
  const params = new URLSearchParams(location.search);
  const isPagePlace = PAGE && PAGE.place && state.location && state.location.label === PAGE.place.label;
  if (state.location && state.location.label && !isPagePlace) params.set('plaats', state.location.label); else params.delete('plaats');
  if (state.radiusKm !== CONFIG.defaultRadiusKm) params.set('km', state.radiusKm === TOWN_ONLY ? 'alleen' : String(state.radiusKm)); else params.delete('km');
  const qs = params.toString();
  history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
}

// =========================================================================
// LOCATION (PDOK geocoding + browser geolocation)
// =========================================================================
async function pdok(path, params) {
  const url = `${CONFIG.pdok}/${path}?` + new URLSearchParams(params).toString();
  const res = await fetch(url);
  if (!res.ok) throw new Error(`PDOK ${res.status}`);
  return (await res.json()).response?.docs || [];
}

const PLACE_FILTER = 'type:(postcode OR woonplaats OR gemeente)';

async function geocodeText(text) {
  const q = text.trim();
  if (!q) return null;
  // Postcodes ("1017", "1017 WL") are searched as postcodes only, otherwise
  // PDOK may rank a village first. A 4-digit postcode resolves to one of its
  // 6-character postcodes, which is close enough for a radius search.
  const pc = /^(\d{4})\s?([a-z]{2})?$/i.exec(q);
  const docs = pc
    ? await pdok('free', { q: `postcode:${pc[1]}${pc[2] ? pc[2].toUpperCase() : '*'}`, fq: 'type:postcode', rows: 1, fl: 'weergavenaam,centroide_ll,type' })
    : await pdok('free', { q, fq: PLACE_FILTER, rows: 1, fl: 'weergavenaam,centroide_ll,type' });
  if (!docs.length) return null;
  const pt = parsePoint(docs[0].centroide_ll);
  if (!pt) return null;
  const town = shortPlaceLabel(docs[0]).replace(/^\d{4}\s?[A-Z]{2}\s+/, '');
  const label = pc ? `${pc[1]}${pc[2] ? ' ' + pc[2].toUpperCase() : ''} ${town}` : shortPlaceLabel(docs[0]);
  return { label, lat: pt.lat, lon: pt.lon, source: 'search' };
}

async function geocodeSuggestion(id) {
  const docs = await pdok('lookup', { id, fl: 'weergavenaam,centroide_ll,type' });
  if (!docs.length) return null;
  const pt = parsePoint(docs[0].centroide_ll);
  return pt ? { label: shortPlaceLabel(docs[0]), lat: pt.lat, lon: pt.lon, source: 'search' } : null;
}

// Location lookups are async; only the most recent request may set the location.
let locationRequestSeq = 0;
function nextLocationRequest() { return ++locationRequestSeq; }
function isLatestLocationRequest(seq) { return seq === locationRequestSeq; }

// Phones: the location controls fold into one line once a place is chosen.
let locationOpen = false;

function setLocation(loc) {
  nextLocationRequest();
  state.location = loc;
  distanceCache = new Map();
  settleRadius();
  decideOwnStart();
  locationOpen = false;
  document.getElementById('locationInput').value = displayLabel(loc);
  saveLocation();
  render();
}

function clearLocation() {
  setLocation(null);
  if (placeSettled()) toggleLocationPanel(true);
  document.getElementById('locationInput').focus();
}

// Once a place is chosen: one button ("Utrecht · 15 km") that opens the controls, below it on
// phones and as a menu on wide screens.
function foldPlace() {
  const folded = placeSettled();
  const chip = document.getElementById('locationChip');
  chip.classList.toggle('hidden', !folded);
  chip.classList.toggle('flex', folded);
  chip.setAttribute('aria-expanded', String(locationOpen));
  document.getElementById('locationChipArrow').classList.toggle('rotate-180', locationOpen);
  const panel = document.getElementById('locationPanel');
  panel.classList.toggle('hidden', folded && !locationOpen);
  panel.classList.toggle('flex', !folded || locationOpen);
  panel.classList.toggle('place-pop', folded && locationOpen);
  panel.classList.toggle('max-sm:mt-2', folded && locationOpen);
  if (folded) {
    document.getElementById('locationChipChange').classList.toggle('hidden', !state.location);
    document.getElementById('locationChipText').textContent = !state.location ? t('choosePlace') :
      state.radiusKm === TOWN_ONLY ? t('onlyTown', { place: townName(state.location) })
      : `${placeName(state.location)} · ${state.radiusKm ? `${state.radiusKm} km` : t('allOfNL')}`;
  }
}

function toggleLocationPanel(open = !locationOpen) {
  locationOpen = open;
  if (open) setMenu('');
  foldPlace();
  if (open && !isPhone()) document.getElementById('locationInput').select();
}

function focusLocationInput() {
  if (placeSettled() && !locationOpen) toggleLocationPanel(true);
  const input = document.getElementById('locationInput');
  input.scrollIntoView({ block: 'center', behavior: 'smooth' });
  input.focus();
}

function chooseCity(name) {
  const city = CITIES.find(c => c[0] === name);
  if (!city) return;
  setLocation({ label: city[0], lat: city[1], lon: city[2], source: 'city' });
}

function renderCityChips() {
  document.getElementById('cityChips').innerHTML = CITIES.map(([name]) =>
    `<a href="${BASE}bioscoop/${townSlug(name)}/" data-city="${esc(name)}" class="city-btn px-3.5 py-2 rounded-xl bg-cinema-950/80 hover:bg-amber-500 hover:text-zinc-950 border border-cinema-700 hover:border-amber-400 text-sm font-semibold text-zinc-200 transition">${esc(name)}</a>`
  ).join('');
  // A plain click sets the place right here (no page load); ctrl/cmd-click still opens the town page.
  document.querySelectorAll('.city-btn').forEach(a => a.addEventListener('click', e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    chooseCity(a.dataset.city);
  }));
}

function useMyLocation() {
  const label = document.getElementById('gpsBtnLabel');
  if (!('geolocation' in navigator)) {
    showToast(t('noGeolocation'));
    return;
  }
  label.textContent = t('locating');
  const seq = nextLocationRequest();
  navigator.geolocation.getCurrentPosition(async pos => {
    const { latitude: lat, longitude: lon } = pos.coords;
    let placeLabel = '';  // shown as "My location" when the place can't be named
    try {
      const docs = await pdok('reverse', { lat, lon, type: 'woonplaats', rows: 1, fl: 'weergavenaam,type' });
      if (docs.length) placeLabel = shortPlaceLabel({ ...docs[0], type: 'woonplaats' });
    } catch (e) { /* keep generic label */ }
    label.textContent = t('myLocation');
    if (!isLatestLocationRequest(seq)) return;
    const loc = { label: placeLabel, lat, lon, source: 'gps' };
    setLocation(loc);
    showToast(t('showingNear', { place: placeName(loc) }));
  }, err => {
    label.textContent = t('myLocation');
    const msg = err.code === err.PERMISSION_DENIED ? t('permissionDenied') : t('noPosition');
    showToast(msg);
  }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 10 * 60 * 1000 });
}

// Suggestion dropdown
let suggestTimer = null;
let suggestSeq = 0;
let suggestions = [];
let activeSuggestion = -1;

function hideSuggestions() {
  const list = document.getElementById('locationSuggestions');
  list.classList.add('hidden');
  document.getElementById('locationInput').setAttribute('aria-expanded', 'false');
  activeSuggestion = -1;
}

function renderSuggestions() {
  const list = document.getElementById('locationSuggestions');
  if (!suggestions.length) { hideSuggestions(); return; }
  list.innerHTML = suggestions.map((s, i) => `
    <li role="option" id="sugg-${i}" aria-selected="${i === activeSuggestion}" data-index="${i}"
        class="px-3.5 py-2.5 cursor-pointer flex items-center justify-between gap-3 ${i === activeSuggestion ? 'bg-amber-500 text-zinc-950' : 'text-zinc-200 hover:bg-cinema-800'}">
      <span class="truncate">${esc(s.weergavenaam)}</span>
      <span class="text-[.75rem] uppercase tracking-wide font-bold ${i === activeSuggestion ? 'text-zinc-900' : 'text-zinc-400'}">${t(s.type === 'woonplaats' ? 'place' : s.type === 'gemeente' ? 'municipality' : 'postcode')}</span>
    </li>`).join('');
  list.classList.remove('hidden');
  document.getElementById('locationInput').setAttribute('aria-expanded', 'true');
  list.querySelectorAll('li').forEach(li => {
    li.addEventListener('mousedown', e => { e.preventDefault(); chooseSuggestion(Number(li.dataset.index)); });
  });
}

async function chooseSuggestion(index) {
  const s = suggestions[index];
  hideSuggestions();
  if (!s) return;
  const seq = nextLocationRequest();
  try {
    const loc = await geocodeSuggestion(s.id);
    if (loc && isLatestLocationRequest(seq)) setLocation(loc);
  } catch (e) {
    showToast(t('lookupFailed'));
  }
}

async function submitLocationText() {
  const input = document.getElementById('locationInput');
  if (activeSuggestion >= 0) { chooseSuggestion(activeSuggestion); return; }
  hideSuggestions();
  if (!input.value.trim()) { clearLocation(); return; }
  const seq = nextLocationRequest();
  try {
    const loc = await geocodeText(input.value);
    if (!isLatestLocationRequest(seq)) return;
    if (loc) setLocation(loc);
    else showToast(t('notFound', { q: input.value.trim() }));
  } catch (e) {
    showToast(t('lookupFailed'));
  }
}

function initLocationInput() {
  const input = document.getElementById('locationInput');
  input.addEventListener('input', () => {
    document.getElementById('clearLocationBtn').classList.toggle('hidden', !input.value);
    clearTimeout(suggestTimer);
    const q = input.value.trim();
    if (q.length < 2) { suggestions = []; hideSuggestions(); return; }
    suggestTimer = setTimeout(async () => {
      const seq = ++suggestSeq;
      try {
        const docs = await pdok('suggest', { q, fq: PLACE_FILTER, rows: 7 });
        if (seq !== suggestSeq) return;
        suggestions = docs;
        activeSuggestion = -1;
        renderSuggestions();
      } catch (e) { /* ignore suggest errors */ }
    }, 220);
  });
  input.addEventListener('keydown', e => {
    const open = !document.getElementById('locationSuggestions').classList.contains('hidden');
    if (e.key === 'ArrowDown' && open) { e.preventDefault(); activeSuggestion = Math.min(activeSuggestion + 1, suggestions.length - 1); renderSuggestions(); }
    else if (e.key === 'ArrowUp' && open) { e.preventDefault(); activeSuggestion = Math.max(activeSuggestion - 1, -1); renderSuggestions(); }
    else if (e.key === 'Enter') { e.preventDefault(); submitLocationText(); }
    else if (e.key === 'Escape') { hideSuggestions(); }
  });
  input.addEventListener('blur', () => setTimeout(hideSuggestions, 150));
  document.getElementById('radiusSelect').addEventListener('change', e => {
    state.radiusKm = validRadius(e.target.value);
    saveLocation();
    render();
  });
}

function widenRadius() {
  const steps = CONFIG.radiusSteps;
  const idx = steps.indexOf(state.radiusKm);
  if (state.radiusKm === TOWN_ONLY || (idx >= 0 && idx < steps.length - 1)) {
    state.radiusKm = state.radiusKm === TOWN_ONLY ? CONFIG.defaultRadiusKm : steps[idx + 1];
    saveLocation();
    render();
  }
}

// =========================================================================
// UI HELPERS
// =========================================================================
let toastTimer = null;
function showToast(msg) {
  const toast = document.getElementById('toast');
  document.getElementById('toastText').textContent = msg;
  toast.classList.remove('hidden');
  requestAnimationFrame(() => toast.classList.remove('translate-y-4', 'opacity-0'));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.add('translate-y-4', 'opacity-0');
    setTimeout(() => toast.classList.add('hidden'), 300);
  }, 2600);
}

// Age ratings read as "12+" or "Alle leeftijden", so nobody takes them for a review score.
function ageLabel(rating) {
  return rating === 'AL' ? t('allAges') : `${rating}+`;
}
function ageTitle(rating) {
  return t('ageTitle', { n: rating === 'AL' ? 0 : rating });
}

function getKijkwijzerBadge(rating) {
  if (!rating) return '';
  const styles = {
    'AL': 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
    '6':  'bg-lime-500/20 text-lime-300 border-lime-500/40',
    '9':  'bg-amber-500/20 text-amber-300 border-amber-500/40',
    '12': 'bg-orange-500/20 text-orange-300 border-orange-500/40',
    '14': 'bg-orange-600/20 text-orange-300 border-orange-600/40',
    '16': 'bg-red-500/20 text-red-300 border-red-500/40',
    '18': 'bg-red-700/25 text-red-300 border-red-700/50',
  };
  const cls = styles[rating] || 'bg-zinc-700 text-zinc-200 border-zinc-600';
  return `<span class="inline-flex items-center justify-center px-2 py-0.5 rounded-md text-xs font-bold border ${cls}" title="${esc(ageTitle(rating))}">${esc(ageLabel(rating))}</span>`;
}

// The language of a showing, in words. Dutch spoken stands out: it is what families look for, and
// most other showings are subtitled, so that is quiet text. Nothing when the language isn't known.
function versionName(version) {
  return version === 'NL' ? t('nlSpoken') : version === 'OV' ? t('ovSubtitled') : version === 'AL' ? t('noDialogue') : '';
}
function languageBadge(version) {
  const name = versionName(version);
  if (!name) return '';
  if (version !== 'NL') return `<span class="text-xs text-zinc-400 font-medium whitespace-nowrap"${version === 'OV' ? ` title="${esc(t('ovSubtitledTitle'))}"` : ''}>${esc(name)}</span>`;
  return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-bold whitespace-nowrap bg-sky-500/20 text-sky-300 border border-sky-500/35" title="${esc(t('nlSpokenTitle'))}">${esc(name)}</span>`;
}
// The one version these showings share, or 'MIX'.
function languageOf(slots) {
  const versions = new Set(slots.map(s => s.version || ''));
  return versions.size > 1 ? 'MIX' : [...versions][0] || '';
}

function getNormalizedScore(movie) {
  const r = movie.ratings || {};
  const scores = [];
  if (typeof r.imdb === 'number') scores.push(r.imdb * 10);
  if (typeof r.audience === 'number') scores.push(r.audience * 10);
  if (typeof r.rt === 'number') scores.push(r.rt);
  if (typeof r.metacritic === 'number') scores.push(r.metacritic);
  if (typeof r.moviemeter === 'number') scores.push(r.moviemeter * 20);
  return scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : -1;
}

function ratingClasses(n) {
  if (n >= 78) return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40';
  if (n >= 64) return 'bg-amber-500/15 text-amber-300 border-amber-500/40';
  return 'bg-rose-500/15 text-rose-300 border-rose-500/40';
}

// Metacritic's own colour bands: 61+ green, 40-60 yellow, 0-39 red. 81 and up (Metacritic's
// "universal acclaim") gets a thin gold ring as well. Not Metacritic's "Must-See" badge: that also
// needs 15 reviews, a number OMDb doesn't give, so we don't use its name.
const ACCLAIM = 81;
function metascoreClasses(n) {
  if (n >= ACCLAIM) return 'bg-[#00ce7a] text-zinc-950 ring-2 ring-amber-300';
  if (n >= 61) return 'bg-[#00ce7a] text-zinc-950';
  if (n >= 40) return 'bg-[#ffbd3f] text-zinc-950';
  return 'bg-[#ff6874] text-zinc-950';
}

// Scores on the test page: Metascore first (critics), then IMDb (audience) and Rotten Tomatoes.
// Compact rows show one: the Metascore, else IMDb.
function metascoreTip(n) {
  return esc(t('metascoreTitle', { n }) + (n >= ACCLAIM ? ` · ${t('acclaimTitle')}` : ''));
}

function scoreBadgesHtml(r, compact = false) {
  if (!r) return '';
  const out = [];
  if (typeof r.metacritic === 'number') {
    out.push(compact
      ? `<span class="inline-flex items-center justify-center min-w-[1.5rem] h-6 px-1 rounded-md text-xs font-extrabold tabular-nums ${metascoreClasses(r.metacritic)}" title="${metascoreTip(r.metacritic)}">${r.metacritic}</span>`
      : `<span class="inline-flex items-center gap-2" title="${metascoreTip(r.metacritic)}"><span class="inline-flex items-center justify-center w-9 h-9 rounded-lg text-base font-extrabold tabular-nums ${metascoreClasses(r.metacritic)}">${r.metacritic}</span><span class="text-xs font-semibold leading-tight text-zinc-400">Meta-<br>score${r.metacritic >= ACCLAIM ? `<br><span class="text-amber-300">${esc(t('acclaim'))}</span>` : ''}</span></span>`);
  }
  if (typeof r.imdb === 'number' && !(compact && out.length)) {
    out.push(`<span class="inline-flex items-center gap-1.5 ${compact ? 'h-6' : 'h-9'} px-2 rounded-lg bg-cinema-850/80 border border-cinema-700/80" title="${esc(t('imdbTitle', { n: r.imdb.toFixed(1) }))}"><span class="px-1 rounded-[3px] bg-[#f5c518] text-zinc-950 text-[.75rem] font-black leading-4">IMDb</span><span class="${compact ? 'text-xs' : 'text-sm'} font-bold text-white tabular-nums">${r.imdb.toFixed(1)}</span></span>`);
  }
  if (!compact && typeof r.rt === 'number') {
    out.push(`<span class="inline-flex items-center gap-1.5 h-9 px-2 rounded-lg bg-cinema-850/80 border border-cinema-700/80 text-sm font-bold text-white tabular-nums" title="${esc(t('rtTitle', { n: r.rt }))}"><span aria-hidden="true">${r.rt >= 60 ? '🍅' : '🤢'}</span>${r.rt}%</span>`);
  }
  return out.join('');
}

// Every score, small enough for a list row: Metascore, IMDb, Rotten Tomatoes.
function scoreChipsHtml(r) {
  if (!r) return '';
  const out = [];
  if (typeof r.metacritic === 'number') {
    out.push(`<span class="inline-flex items-center justify-center min-w-[1.375rem] h-5 px-1 rounded text-xs font-extrabold tabular-nums ${metascoreClasses(r.metacritic)}" title="${metascoreTip(r.metacritic)}">${r.metacritic}</span>`);
  }
  if (typeof r.imdb === 'number') {
    out.push(`<span class="inline-flex items-center gap-1 h-5 px-1.5 rounded bg-cinema-850/80 border border-cinema-700/80" title="${esc(t('imdbTitle', { n: r.imdb.toFixed(1) }))}"><span class="px-0.5 rounded-[2px] bg-[#f5c518] text-zinc-950 text-[.6875rem] font-black leading-[0.875rem]">IMDb</span><span class="text-xs font-bold text-white tabular-nums">${r.imdb.toFixed(1)}</span></span>`);
  }
  if (typeof r.rt === 'number') {
    out.push(`<span class="inline-flex items-center gap-1 h-5 px-1.5 rounded bg-cinema-850/80 border border-cinema-700/80 text-xs font-bold text-white tabular-nums" title="${esc(t('rtTitle', { n: r.rt }))}"><span aria-hidden="true">${r.rt >= 60 ? '🍅' : '🤢'}</span>${r.rt}%</span>`);
  }
  return out.join('');
}

function getRatingBadgesHtml(ratings, compact = false) {
  if (CONFIG.showImages) return scoreBadgesHtml(ratings, compact);
  if (!ratings) return '';
  const chip = (n, inner, title) => `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-bold border ${ratingClasses(n)}" title="${title}">${inner}</span>`;
  const chips = [];
  if (typeof ratings.imdb === 'number') chips.push(chip(ratings.imdb * 10, `★ ${ratings.imdb.toFixed(1)}<span class="opacity-65 font-medium">IMDb</span>`, esc(t('imdbRating'))));
  if (typeof ratings.audience === 'number') chips.push(chip(ratings.audience * 10, `★ ${ratings.audience.toFixed(1)}`, esc(t('audienceRating'))));
  if (typeof ratings.moviemeter === 'number') chips.push(chip(ratings.moviemeter * 20, `MM ${ratings.moviemeter.toFixed(1)}<span class="opacity-65 font-medium">/5</span>`, esc(t('moviemeterRating'))));
  if (!compact && typeof ratings.rt === 'number') chips.push(chip(ratings.rt, `🍅 ${ratings.rt}%`, 'Rotten Tomatoes'));
  if (!compact && typeof ratings.metacritic === 'number') chips.push(chip(ratings.metacritic, `MC ${ratings.metacritic}`, 'Metacritic'));
  return chips.join('');
}

const STAR_PATH = 'M11.049 2.927c.3-.921 1.603-.921 1.902 0l1.519 4.674a1 1 0 00.95.69h4.915c.969 0 1.371 1.24.588 1.81l-3.976 2.888a1 1 0 00-.363 1.118l1.518 4.674c.3.922-.755 1.688-1.538 1.118l-3.976-2.888a1 1 0 00-1.176 0l-3.976 2.888c-.783.57-1.838-.197-1.538-1.118l1.518-4.674a1 1 0 00-.363-1.118l-3.976-2.888c-.784-.57-.38-1.81.588-1.81h4.914a1 1 0 00.951-.69l1.519-4.674z';

function favButton(cinema, big = false) {
  const isFav = favoriteTheaterIds.has(cinema.id);
  const cls = big
    ? `icon-btn p-2 rounded-xl bg-cinema-950 border border-cinema-700 hover:border-amber-400 transition ${isFav ? 'text-amber-400' : 'text-zinc-400 hover:text-zinc-200'}`
    : `tap p-1 rounded-lg hover:bg-cinema-800 transition ${isFav ? 'text-amber-400' : 'text-zinc-500 hover:text-zinc-300'}`;
  return `<button data-action="toggleFavorite" data-id="${esc(cinema.id)}" class="${cls}" title="${esc(t(isFav ? 'removeFav' : 'addFav'))}" aria-pressed="${isFav}">
    <svg class="${big ? 'w-5 h-5' : 'w-4 h-4'}" fill="${isFav ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="${STAR_PATH}"/></svg>
  </button>`;
}

function distanceBadge(cinemaId) {
  const km = distanceTo(cinemaId);
  return km == null ? '' : `<span class="text-xs text-amber-300/80 font-semibold tabular-nums">${formatKm(km)}</span>`;
}

// This site's own page for a film (film/<id>/), built for every film with screenings.
function filmPageHref(movie) {
  return /^[a-z0-9][a-z0-9-]*$/.test(movie.id) ? `${BASE}film/${movie.id}/` : '';
}

// And for a cinema (bioscoop/<town>/<id>/), built for every cinema whose programme we have. The town
// pages use the everyday name of 's-Hertogenbosch.
function cinemaPageHref(cinema) {
  return `${BASE}bioscoop/${townSlug(cinema.city || '').replace(/^s-hertogenbosch$/, 'den-bosch')}/${cinema.id}/`;
}

function cinemaLink(cinema) {
  return safeUrl(cinema.website || `https://www.openstreetmap.org/?mlat=${cinema.lat}&mlon=${cinema.lon}#map=17/${cinema.lat}/${cinema.lon}`);
}

// Marks a link to a cinema's ticket page or website, so a click on it is counted (see countClick):
// "kaartjes/<cinema>/<film>" or "website/<cinema>[/<film>]". Only ids, nothing about the visitor.
function goAttr(ticket, cinema, movie = null) {
  return ` data-go="${esc([ticket ? 'kaartjes' : 'website', cinema.id, movie && movie.id].filter(Boolean).join('/'))}"`;
}

// A screening's flags are screen formats ('IMAX', '3D') or, in lower case, what makes it special
// (scraper/common.py special_label): a sneak preview, a preview before the release, a première, a Q&A
// or an introduction. The special ones get an amber badge and their own group in the format menu.
const SPECIALS = ['sneak', 'voorpremiere', 'premiere', 'qa', 'intro'];
const ENGLISH_SUBS = 'ensub';       // the cinema says this showing has English subtitles
function formatsOf(s) { return (s.flags || []).filter(f => !SPECIALS.includes(f) && f !== ENGLISH_SUBS); }
function hasEnglishSubs(s) { return (s.flags || []).includes(ENGLISH_SUBS); }
// Not when only those showings are listed: then every one would carry it.
function englishSubsBadge(s) {
  return hasEnglishSubs(s) && state.language !== 'EN'
    ? `<span class="inline-flex items-center px-1.5 rounded bg-sky-500/15 border border-sky-400/40 text-[.75rem] font-bold text-sky-300 leading-4 whitespace-nowrap" title="${esc(t('enSubsTitle'))}">${esc(t('enSubs'))}</span>` : '';
}
function specialsOf(s) { return (s.flags || []).filter(f => SPECIALS.includes(f)); }
function formatName(f) { return f === '*' ? t('specialAll') : SPECIALS.includes(f) ? t('special_' + f) : f; }
function matchesFormat(s) {
  if (!state.format) return true;
  return state.format === '*' ? specialsOf(s).length > 0 : (s.flags || []).includes(state.format);
}
function specialBadges(s, short = false) {
  return specialsOf(s).map(f => `<span class="inline-flex items-center px-1.5 rounded bg-amber-500/15 border border-amber-400/40 text-[.75rem] font-bold text-amber-300 leading-4" title="${esc(t('special_' + f))}">${esc(t((short ? 'specialShort_' : 'special_') + f))}</span>`).join(' ');
}

// slots: [{ time, version, url, flags }]. byVersion: the film shows in more than one version, so
// its times are grouped under the language they are in; otherwise the film's own label says it.
function timePills(cinema, slots, byVersion = false, movie = null, day = state.date) {
  const share = movie ? shareButton(movie, cinema, day, '', '-my-1') : '';
  if (!byVersion) return slots.map(s => timePill(cinema, s, movie)).join('') + share;
  const groups = ['NL', 'OV', 'AL', ''].map(v => [v, slots.filter(s => (s.version || '') === v)]).filter(([, list]) => list.length);
  return `<div class="flex flex-col gap-2 min-w-0">${groups.map(([v, list]) => `
    <div data-version="${v}" class="flex flex-wrap items-center gap-2">
      ${languageBadge(v) || `<span class="text-xs text-zinc-400 font-medium">${esc(t('versionUnknown'))}</span>`}
      ${list.map(s => timePill(cinema, s, movie)).join('')}
    </div>`).join('')}</div>${share}`;
}
// Above the times on a card: what they are for. A cinema without ticket links has nothing to announce.
function pickTimeHtml(slots) {
  return slots.some(hasTicketLink)
    ? `<p class="pick-time flex items-center gap-1.5 pt-3 pb-1 text-xs font-semibold text-zinc-300"><svg class="w-4 h-4 shrink-0 text-amber-400" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M15 5v2m0 4v2m0 4v2M5 5h14a2 2 0 012 2v3a2 2 0 000 4v3a2 2 0 01-2 2H5a2 2 0 01-2-2v-3a2 2 0 000-4V7a2 2 0 012-2z"/></svg>${esc(t('timeForTickets'))}</p>` : '';
}
function hasTicketLink(s) { return !!s.url && safeUrl(s.url) !== '#'; }
function timePill(cinema, s, movie) {
  const formats = formatsOf(s);
  const markHtml = (formats.length ? ` <span class="text-[.75rem] font-bold opacity-70">${esc(formats.join(' · '))}</span>` : '')
    + (specialsOf(s).length ? ` ${specialBadges(s, true)}` : '')
    + (englishSubsBadge(s) ? ` ${englishSubsBadge(s)}` : '');
  const title = esc(t(s.url ? 'bookScreening' : 'cinemaWebsite'));
  const ticket = hasTicketLink(s);
  const href = ticket ? safeUrl(s.url) : cinemaLink(cinema);
  return `<a href="${href}" target="_blank" rel="noopener"${goAttr(ticket, cinema, movie)} title="${title}" class="time-pill px-3 sm:px-2.5 py-1.5 rounded-lg border text-xs transition tabular-nums whitespace-nowrap ${ticket
    ? 'bg-amber-500/15 border-amber-400/60 text-amber-200 font-bold hover:bg-amber-500 hover:text-zinc-950 hover:border-amber-400'
    : 'bg-cinema-950 border-cinema-700 text-zinc-200 font-semibold hover:border-zinc-400 hover:text-white'}">${esc(s.time)}${markHtml}</a>`;
}

// Someone who picks a language wants to be sure of it, so an unknown version matches neither.
function versionMatches(s) {
  if (state.language === 'EN') return hasEnglishSubs(s);
  return state.language === 'ALL' || s.version === 'AL' || s.version === state.language;
}

// =========================================================================
// FILTERING
// =========================================================================
// The kids films filter. Kijkwijzer ages in order; the chips under "Kinderfilms" ask the child's
// age and show films rated up to the matching age: 2–5 AL, 6–8 up to 6, 9–11 up to 9, 12+ up to 12.
// With no age picked a kids film is rated 9 at most, so a family film rated 12 or 16 by a cinema
// never shows up as a children's film. Kids films that no cinema rates stay in at every age.
const AGES = ['AL', '6', '9', '12', '14', '16'];
const KID_AGES = [['AL', '2–5'], ['6', '6–8'], ['9', '9–11'], ['12', '12+']];
function suitsAge(movie, age) {
  if (movie.kijkwijzer == null || movie.kijkwijzer === '') return true;
  const rated = AGES.indexOf(String(movie.kijkwijzer));
  return rated >= 0 && rated <= AGES.indexOf(age || '9');
}
function kidsAgeRange(age) { const hit = KID_AGES.find(([k]) => k === age); return hit ? hit[1] : ''; }
// =========================================================================
// SEARCHING: what a typed text finds
// =========================================================================
// Without capitals, accents and punctuation: "amelie" finds "Amélie", "spider man" finds "Spider-Man".
const foldedTexts = new Map();
function foldText(text) {
  let folded = foldedTexts.get(text);
  if (folded === undefined) {
    folded = String(text || '').normalize('NFKD').replace(/[\u0300-\u036f'’]/g, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
    foldedTexts.set(text, folded);
  }
  return folded;
}
function filmTitles(fid) {
  const f = filmMeta[fid] || {};
  return [f.title || fid, f.originalTitle].filter(Boolean).map(foldText);
}
function titleMatches(fid, q) { return filmTitles(fid).some(x => x.includes(q) || x.replaceAll(' ', '').includes(q.replaceAll(' ', ''))); }
function filmMatches(fid, q) {
  const f = filmMeta[fid] || {};
  return titleMatches(fid, q) || (f.genres || []).some(g => foldText(g).includes(q) || foldText(genreLabel(g)).includes(q)) || foldText(f.synopsis || '').includes(q);
}
function cinemaMatches(cinema, q) { return foldText(cinema.name).includes(q) || foldText(cinema.city || '').includes(q); }

// How many letters to change, add, leave out or swap to get from one word to the other.
function typoDistance(a, b) {
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
    }
  }
  return d[a.length][b.length];
}
// A typed word and a word of a title, the typed one perhaps not finished yet.
function nearlySame(typed, word) {
  if (word.startsWith(typed)) return true;
  if (typed.length < 4) return false;
  const allowed = typed.length >= 8 ? 2 : 1;
  return [word, word.slice(0, typed.length), word.slice(0, typed.length + 1)].some(w => Math.abs(w.length - typed.length) <= allowed && typoDistance(typed, w) <= allowed);
}
// Only for a text that finds nothing as it is typed: the films whose title it nearly is. Otherwise null.
let typoCache = { q: '', films: null };
function typoFilms(q) {
  if (q.length < 4) return null;
  if (typoCache.q === q) return typoCache.films;
  const ids = Object.keys(filmMeta);
  let films = null;
  if (!ids.some(id => filmMatches(id, q)) && !cinemas.some(c => cinemaMatches(c, q))) {
    const words = q.split(' ');
    films = new Set(ids.filter(id => filmTitles(id).some(x => { const own = x.split(' '); return words.every(w => own.some(o => nearlySame(w, o))); })));
  }
  if (ids.length) typoCache = { q, films };
  return films;
}
function findsNothing(q) {
  const typos = typoFilms(q);
  return typos ? !typos.size : !Object.keys(filmMeta).some(id => filmMatches(id, q)) && !cinemas.some(c => cinemaMatches(c, q));
}

// The list under the search field: films by title, then cinemas. A choice opens that film's or
// cinema's page; typing on filters the list on the page as before, so choosing is never needed.
const MAX_SUGGESTIONS = 6;
let activeSearchSuggestion = -1;
function nearVisitor(cid) { return isInRange(cid) || (HOME && favoriteTheaterIds.has(cid)); }
function filmSuggestions(q) {
  const typos = typoFilms(q);
  const rank = fid => {
    const titles = filmTitles(fid);
    return titles.some(x => x.startsWith(q)) ? 0 : titles.some(x => x.includes(' ' + q)) ? 1 : 2;
  };
  return Object.keys(filmMeta).filter(fid => typos ? typos.has(fid) : titleMatches(fid, q) && (q.length > 2 || rank(fid) < 2))
    .map(fid => ({ fid, title: filmMeta[fid].title || fid, rank: rank(fid), next: nextShowing(fid) }))
    .sort((a, b) => a.rank - b.rank || (b.next.near ? 1 : 0) - (a.next.near ? 1 : 0) || (b.next.cinemas - a.next.cinemas) || a.title.localeCompare(b.title));
}
function cinemaSuggestions(q) {
  const byName = c => (' ' + foldText(c.name)).includes(' ' + q);
  return cinemas.filter(c => cinemasWithData.has(c.id) && c.city && (byName(c) || foldText(c.city).startsWith(q)))
    .sort(compareCinemas);
}
// The film's first showing still to come near the visitor, else in the nearest cinema that has it.
function nextShowing(fid) {
  const movie = movieById.get(fid);
  const from = Date.now() - STARTED_GRACE_MS;
  const coming = (movie ? movie.showtimes : []).filter(s => startMs(s.day, s.time) >= from && DATE_OPTIONS.some(o => o.iso === s.day));
  const near = coming.filter(s => nearVisitor(s.cinemaId));
  const first = list => list.reduce((a, b) => !a || startMs(b.day, b.time) < startMs(a.day, a.time) ? b : a, null);
  const far = !near.length && coming.length ? coming.reduce((a, b) => (distanceTo(b.cinemaId) ?? Infinity) < (distanceTo(a.cinemaId) ?? Infinity) ? b : a) : null;
  return { near: first(near), far, cinemas: new Set((near.length ? near : coming).map(s => s.cinemaId)).size };
}
function nextShowingText({ near, far, cinemas: n }) {
  const day = iso => (DATE_OPTIONS.find(o => o.iso === iso) || { label: iso }).label;
  if (near && !state.location) return `${day(near.day)} · ${t('suggCinemas', { n })}`;
  if (near) return `${day(near.day)} ${near.time} · ${getCinema(near.cinemaId).name}`;
  if (far) return t('suggFar', { ...rangeText(), city: getCinema(far.cinemaId).city || getCinema(far.cinemaId).name, dist: formatKm(distanceTo(far.cinemaId)) });
  return allDaysLoaded() ? t('suggOver') : '';   // empty: the other days are still on their way
}

function renderSearchSuggestions() {
  const input = document.getElementById('searchInput');
  const list = document.getElementById('searchSuggestions');
  const q = foldText(input.value);
  if (q.length < 2 || document.activeElement !== input) { hideSearchSuggestions(); return; }
  const inCinemas = cinemaSuggestions(q);
  const films = filmSuggestions(q).slice(0, MAX_SUGGESTIONS - Math.min(2, inCinemas.length));
  const items = [
    ...films.map(f => ({ href: `${BASE}film/${f.fid}/`, title: f.title, text: nextShowingText(f.next), quiet: !f.next.near,
      image: posterFile({ id: f.fid }) })),
    ...inCinemas.slice(0, MAX_SUGGESTIONS - films.length).map(c => ({ href: cinemaPageHref(c), title: c.name, cinema: true, quiet: true,
      text: [t('cinemaLabel'), c.name.includes(c.city) ? '' : c.city, distanceTo(c.id) != null ? formatKm(distanceTo(c.id)) : ''].filter(Boolean).join(' · ') })),
  ];
  if (!items.length) { hideSearchSuggestions(); return; }
  const icon = `<span class="sugg-image" aria-hidden="true"><svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 20V5a1 1 0 011-1h14a1 1 0 011 1v15M3 20h18M8 8h2m4 0h2M8 12h2m4 0h2M10 20v-4h4v4"/></svg></span>`;
  list.innerHTML = items.map((s, i) => `
    <li role="option" id="search-sugg-${i}" aria-selected="false"><a href="${esc(s.href)}" tabindex="-1" class="sugg">
      ${s.image ? `<img src="${esc(s.image)}" alt="" width="360" height="540" class="sugg-image">` : s.cinema ? icon : '<span class="sugg-image" aria-hidden="true">🎬</span>'}
      <span class="min-w-0"><span class="block text-sm font-semibold text-white truncate">${esc(s.title)}</span><span class="block text-xs truncate ${s.quiet ? 'text-zinc-400' : 'text-amber-300 font-medium'}">${esc(s.text) || '&nbsp;'}</span></span></a></li>`).join('');
  list.classList.remove('hidden');
  input.setAttribute('aria-expanded', 'true');
  setActiveSearchSuggestion(-1);
}
function setActiveSearchSuggestion(i) {
  activeSearchSuggestion = i;
  document.querySelectorAll('#searchSuggestions li').forEach((li, n) => {
    li.setAttribute('aria-selected', String(n === i));
    if (n === i) li.scrollIntoView({ block: 'nearest' });
  });
  const input = document.getElementById('searchInput');
  if (i >= 0) input.setAttribute('aria-activedescendant', `search-sugg-${i}`); else input.removeAttribute('aria-activedescendant');
}
function hideSearchSuggestions() {
  document.getElementById('searchSuggestions').classList.add('hidden');
  document.getElementById('searchInput').setAttribute('aria-expanded', 'false');
  setActiveSearchSuggestion(-1);
}
function searchSuggestionsOpen() { return !document.getElementById('searchSuggestions').classList.contains('hidden'); }

function initSearch() {
  const input = document.getElementById('searchInput');
  const list = document.getElementById('searchSuggestions');
  input.addEventListener('input', () => {
    // A film's own page keeps showing that film: there the field only leads to other pages.
    if (!FOCUS_FILM) { state.search = input.value; render(); }
    renderSearchSuggestions();
  });
  // Where and when a film is on takes the whole week, which is otherwise loaded a little later.
  input.addEventListener('focus', () => { loadAllDays().then(() => { if (searchSuggestionsOpen()) renderSearchSuggestions(); }); renderSearchSuggestions(); });
  input.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== input) hideSearchSuggestions(); }, 150));
  list.addEventListener('mousedown', e => e.preventDefault());   // keeps the list open until the click arrives
  input.addEventListener('keydown', e => {
    const links = list.querySelectorAll('a');
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && searchSuggestionsOpen()) {
      e.preventDefault();
      setActiveSearchSuggestion(Math.max(-1, Math.min(links.length - 1, activeSearchSuggestion + (e.key === 'ArrowDown' ? 1 : -1))));
    } else if (e.key === 'Enter') {
      const pick = searchSuggestionsOpen() ? links[FOCUS_FILM ? Math.max(0, activeSearchSuggestion) : activeSearchSuggestion] : null;
      if (pick) { e.preventDefault(); pick.click(); } else { hideSearchSuggestions(); if (isPhone()) input.blur(); }   // the results are under the keyboard
    } else if (e.key === 'Escape' && searchSuggestionsOpen()) { e.stopPropagation(); hideSearchSuggestions(); }
  });
}

// anywhere: also cinemas outside the chosen distance (a film page's next showings).
function getFilteredMovies(date = state.date, anywhere = false) {
  const q = foldText(state.search);
  const typos = typoFilms(q);

  return movies.map(movie => {
    if (FOCUS_FILM && movie.id !== FOCUS_FILM) return null;
    if (state.genres.length && !movie.kinds.some(k => state.genres.includes(k))) return null;
    const isKidsRating = ['AL', '6', '9'].includes(String(movie.kijkwijzer));
    const isKidsGenre = movie.genres.some(g => ['family', 'kids', 'animation'].includes(g.toLowerCase()));
    if (state.kidsOnly && !((movie.isKids || (isKidsRating && isKidsGenre)) && suitsAge(movie, state.age))) return null;

    const movieMatch = !q || (typos ? typos.has(movie.id) : filmMatches(movie.id, q));

    const byCinema = new Map();
    for (const s of movie.showtimes) {
      if (s.day !== date || !versionMatches(s)) continue;
      if (!matchesFormat(s)) continue;
      if (!inDaypart(s.time, state.daypart)) continue;
      const cinema = getCinema(s.cinemaId);
      if (!cinema) continue;
      if (FOCUS_CINEMA ? cinema.id !== FOCUS_CINEMA : !anywhere && !isListed(cinema.id)) continue;
      if (state.favsOnly && !favoriteTheaterIds.has(cinema.id)) continue;
      // A cinema page is about that cinema, whatever pass the visitor has.
      if (state.pass && !FOCUS_CINEMA && !PASSES[state.pass].test(cinema)) continue;
      if (!movieMatch) {
        if (typos || !cinemaMatches(cinema, q)) continue;
      }
      if (!byCinema.has(cinema.id)) byCinema.set(cinema.id, new Map());
      const slots = byCinema.get(cinema.id);
      const key = `${s.time}|${s.version}|${(s.flags || []).join(',')}`;
      if (!slots.has(key)) slots.set(key, s);
    }
    if (byCinema.size === 0) return null;
    for (const [cid, slots] of byCinema) {
      byCinema.set(cid, [...slots.values()].sort((a, b) => a.time.localeCompare(b.time)));
    }
    const shownLanguage = languageOf([...byCinema.values()].flat());

    let nearestKm = null;
    if (state.location) {
      for (const cid of byCinema.keys()) {
        const km = distanceTo(cid);
        if (km != null && (nearestKm == null || km < nearestKm)) nearestKm = km;
      }
    }
    const versions = [...byCinema.values()].flat().map(s => s.version);
    const bothVersions = versions.includes('NL') && versions.includes('OV');
    return { ...movie, language: shownLanguage, bothVersions, byCinema, nearestKm };
  }).filter(Boolean).sort((a, b) => {
    const sortBy = (state.sortBy === 'distance' && !state.location) ? 'rating' : state.sortBy;
    if (sortBy === 'distance') {
      const d = (a.nearestKm ?? Infinity) - (b.nearestKm ?? Infinity);
      return d || getNormalizedScore(b) - getNormalizedScore(a) || a.title.localeCompare(b.title);
    }
    if (sortBy === 'rating') return getNormalizedScore(b) - getNormalizedScore(a) || a.title.localeCompare(b.title);
    if (sortBy === 'showtimes') {
      const count = m => [...m.byCinema.values()].reduce((sum, arr) => sum + arr.length, 0);
      return count(b) - count(a) || a.title.localeCompare(b.title);
    }
    return a.title.localeCompare(b.title);
  });
}

// =========================================================================
// RENDERING
// =========================================================================
function updateControlStyles() {
  document.getElementById('clearSearchBtn').classList.toggle('hidden', !state.search);
  document.getElementById('clearLocationBtn').classList.toggle('hidden', !document.getElementById('locationInput').value);
  const radius = document.getElementById('radiusSelect');
  const town = ownTown();
  let only = radius.querySelector(`[value="${TOWN_ONLY}"]`);   // taken out, not hidden: an iPhone shows hidden options
  if (!town && only) only.remove();
  if (town) {
    if (!only) { only = new Option('', TOWN_ONLY); radius.prepend(only); }
    only.textContent = t('onlyTown', { place: town });
  }
  radius.value = String(state.radiusKm);

  document.querySelectorAll('.date-btn').forEach(btn => {
    const active = btn.dataset.date === state.date;
    btn.className = `date-btn max-sm:flex-auto max-sm:px-0.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition whitespace-nowrap ${active ? 'bg-amber-500 text-zinc-950' : 'text-zinc-400 hover:text-white'}`;
  });

  const toggleOn = 'shrink-0 whitespace-nowrap inline-flex items-center gap-2 px-3 xl:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold border transition cursor-pointer select-none bg-amber-500/20 border-amber-400 text-amber-300';
  const toggleOff = 'shrink-0 whitespace-nowrap inline-flex items-center gap-2 px-3 xl:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold border transition cursor-pointer select-none bg-cinema-950 border-cinema-700 text-zinc-300 hover:border-zinc-500 hover:text-white';
  const menuBtn = on => (on ? toggleOn : toggleOff).replace('py-2', 'max-sm:py-2 sm:h-10');
  document.getElementById('kidsToggle').className = menuBtn(state.kidsOnly);
  document.getElementById('kidsToggle').setAttribute('aria-pressed', String(state.kidsOnly));
  document.getElementById('kidsStatusDot').className = `sm:hidden w-2 h-2 rounded-full ${state.kidsOnly ? 'bg-amber-400' : 'bg-zinc-600'}`;
  document.getElementById('favToggle').className = menuBtn(state.favsOnly);
  document.getElementById('favToggle').setAttribute('aria-pressed', String(state.favsOnly));
  document.getElementById('favCountBadge').textContent = favoriteTheaterIds.size;

  // The cinemas button shows the pass in use, so a hidden filter never surprises anyone.
  const pass = PASSES[state.pass];
  document.getElementById('cinemasBtn').className = menuBtn(!!pass && isPhone()).replace('xl:px-4', 'xl:px-4 sm:mt-1');
  document.getElementById('myCinemasBtn').className = `max-sm:hidden ${menuBtn(!!pass || state.favsOnly)}`;
  renderPassButtons();
  document.getElementById('cinemasBtnLabel').textContent = pass ? pass.short : t('cinemas');
  document.getElementById('passDot').classList.toggle('hidden', !pass);
  // The Filters button counts the filters behind it: on phones that is all of them, on wide screens
  // the kids films and "Mijn bioscopen" have a button of their own. (The search has its own field.)
  const nActive = [languageFilterSet(), state.genres.length > 0, !!state.format, !!state.daypart, ...(isPhone() ? [state.kidsOnly && !KIDS_PAGE, state.favsOnly, !!pass] : [])].filter(Boolean).length;
  document.getElementById('filtersBtn').className = `max-[379px]:px-2.5 ${menuBtn(nActive)}`;
  const filterCount = document.getElementById('filterCount');
  filterCount.textContent = nActive;
  filterCount.classList.toggle('hidden', !nActive);
  updateSearchBox();

  const kidsGroup = document.getElementById('kidsGroup');
  kidsGroup.className = `kids-group inline-flex flex-wrap items-center gap-1.5 rounded-xl ${KIDS_PAGE ? 'hidden' : state.kidsOnly ? 'max-sm:bg-amber-500/10 max-sm:ring-1 max-sm:ring-amber-400/40 max-sm:p-1' : ''}`;
  const kidsAges = document.getElementById('kidsAges');
  const agesWide = document.getElementById('agesWide');
  agesWide.classList.toggle('sm:flex', state.kidsOnly && !KIDS_PAGE);
  document.getElementById('kidsToggle').classList.toggle('hidden', KIDS_PAGE);
  kidsAges.classList.toggle('hidden', !state.kidsOnly);
  kidsAges.classList.toggle('flex', state.kidsOnly);
  kidsAges.querySelectorAll('.age-chip').forEach(btn => {
    const on = btn.dataset.age === state.age;
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.className = `age-chip px-2.5 py-1 rounded-lg text-xs font-semibold whitespace-nowrap transition ${on ? 'bg-amber-500 text-zinc-950' : 'text-amber-100/80 hover:text-white hover:bg-amber-500/20'}`;
  });
  // Genres: several may be chosen, and a film needs only one of them. On phones the chips fold away.
  const genreChips = [...document.querySelectorAll('#genreChips .genre-chip')];
  document.querySelectorAll('.film-genre').forEach(el => el.classList.toggle('hidden', !!FOCUS_FILM || !genreChips.length));
  genreChips.forEach(btn => btn.setAttribute('aria-pressed', String(state.genres.includes(btn.dataset.genre))));
  document.getElementById('genreGroup').classList.toggle('is-open', genresOpen);
  document.getElementById('genreGroup').classList.toggle('is-set', state.genres.length > 0);
  document.getElementById('genreToggle').setAttribute('aria-expanded', String(genresOpen));
  document.getElementById('genreSummary').textContent = state.genres.map(g => t('genre_' + g)).join(', ') || t('genreAll');
  const formatSelect = document.getElementById('formatSelect');
  formatSelect.value = state.format;
  formatSelect.className = `select ${formatSelect.options.length > 1 ? '' : 'hidden '}border text-xs font-semibold rounded-xl px-3 py-2 sm:h-10 focus:outline-none focus:border-amber-400 cursor-pointer ${state.format ? 'bg-cinema-950 border-amber-400 text-amber-300' : 'bg-cinema-950 border-cinema-700 text-zinc-200'}`;

  document.querySelectorAll('.film-language').forEach(el => el.classList.toggle('hidden', SUBS_PAGE));
  document.querySelectorAll('.lang-btn').forEach(btn => {
    const active = btn.dataset.lang === state.language;
    btn.className = `lang-btn px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition ${active ? 'bg-amber-500 text-zinc-950' : 'text-zinc-400 hover:text-white'}`;
  });
  document.querySelectorAll('.part-btn').forEach(btn => {
    const active = btn.dataset.part === state.daypart;
    btn.textContent = t('part_' + btn.dataset.part);
    btn.title = t('partTitle_' + btn.dataset.part);
    btn.setAttribute('aria-pressed', String(active));
    btn.className = `part-btn px-1.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition ${active ? 'bg-amber-500 text-zinc-950' : 'text-zinc-400 hover:text-white'}`;
  });
  const view = effectiveView();
  document.querySelectorAll('.view-btn').forEach(btn => {
    const active = btn.dataset.view === view;
    const unavailable = btn.dataset.view === 'now' && !placeSettled();
    btn.title = unavailable ? t('byTimeNeedsLocation') : '';
    btn.className = `view-btn px-2 max-[379px]:px-1.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 whitespace-nowrap ${active ? 'bg-amber-500 text-zinc-950' : 'text-zinc-400 hover:text-white'}`;
  });

  const sortSelect = document.getElementById('sortSelect');
  sortSelect.classList.toggle('hidden', view !== 'movie');   // cinemas are always nearest first, times by the clock
  sortSelect.querySelector('option[value="distance"]').disabled = !state.location;
  sortSelect.value = (state.sortBy === 'distance' && !state.location) ? 'rating' : state.sortBy;
}

function renderLocationSummary() {
  const summary = document.getElementById('locationSummary');
  const hint = document.getElementById('setLocationHint');
  const coverage = document.getElementById('coverageNotice');
  hint.classList.toggle('hidden', placeSettled());
  document.getElementById('byTimeNeedsPlace').classList.toggle('hidden', !askedByTime || placeSettled());
  document.getElementById('filterBar').classList.toggle('max-sm:hidden', !placeSettled());

  foldPlace();

  const inRange = cinemas.filter(c => isInRange(c.id));
  const withData = inRange.filter(c => cinemasWithData.has(c.id));
  const withoutData = inRange.filter(c => !cinemasWithData.has(c.id)).sort(compareCinemas);

  if (!state.location) {
    summary.textContent = t('cinemasNationwide', { n: cinemas.length });
  } else {
    const where = state.radiusKm ? rangeText().near : t('inNL');
    summary.innerHTML = `<span class="text-zinc-200 font-semibold">${esc(t('nCinemas', { n: inRange.length }))}</span> ${esc(where)} · ${esc(t('withShowtimes', { n: withData.length }))}`;
  }

  if (state.location && withoutData.length) {
    coverage.classList.remove('hidden');
    document.getElementById('coverageText').textContent = t('notCovered', { n: withoutData.length });
    document.getElementById('coverageList').innerHTML = withoutData.map(c =>
      `<a href="${cinemaLink(c)}" target="_blank" rel="noopener"${goAttr(false, c)} class="inline-block mr-3 mb-1 hover:text-amber-300"><span class="text-zinc-200">${esc(c.name)}</span> <span class="text-zinc-400">${esc(c.city || '')}${distanceTo(c.id) != null ? ' · ' + formatKm(distanceTo(c.id)) : ''}</span></a>`
    ).join('');
  } else {
    coverage.classList.add('hidden');
  }
}

// A poster, or an even placeholder tile so rows line up. Decorative: the title is right next to it.
function posterFile(movie) {
  const file = posterByFilm[movie.id];
  return file && /^posters\/[0-9a-f]+\.webp$/.test(file) ? BASE + file : '';
}

// sizes: 'card' fills its grid column (80 px on phones, up to 176 px on computers);
// 'row' is a thumbnail in the time list and the cinema view (40 px on phones, 56 px on computers).
function posterHtml(movie, size) {
  if (!CONFIG.showImages) return '';
  const cls = size === 'card'
    ? 'w-full rounded-xl shadow-xl shadow-black/40 ring-1 ring-white/10'
    : 'w-10 sm:w-12 lg:w-14 rounded-lg ring-1 ring-white/10';
  const src = posterFile(movie);
  if (src) {
    return `<img src="${esc(src)}" alt="" loading="lazy" decoding="async" width="360" height="540" class="${cls} h-auto aspect-[2/3] shrink-0 object-cover bg-cinema-800">`;
  }
  return `<div class="${cls} aspect-[2/3] shrink-0 bg-gradient-to-br from-cinema-800 to-cinema-950 flex items-center justify-center text-zinc-600" aria-hidden="true">
      <svg class="${size === 'card' ? 'w-8 h-8 sm:w-10 sm:h-10' : 'w-4 h-4'}" fill="none" stroke="currentColor" stroke-width="1.6" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2"/><path stroke-linecap="round" d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/></svg>
    </div>`;
}

function renderMovieCard(movie) {
  const genresHtml = movie.genres.map(g =>
    `<span class="px-2 py-0.5 rounded-md bg-cinema-850 border border-cinema-700/80 text-xs font-medium text-zinc-300">${esc(genreLabel(g))}</span>`
  ).join('');
  const durationHtml = movie.duration ? `<span class="text-xs text-zinc-400 font-medium">${esc(t('minutes', { n: movie.duration }))}</span>` : '';
  const ratingsHtml = getRatingBadgesHtml(movie.ratings);

  // A film on in many cinemas shows the first few (favourites, then nearest) and a button for
  // the rest; its own page shows them all.
  const all = [...movie.byCinema.entries()]
    .map(([cid, times]) => ({ cinema: getCinema(cid), times }))
    .sort((a, b) => compareCinemas(a.cinema, b.cinema));
  const capped = !FOCUS_FILM && !expandedFilms.has(movie.id) && all.length > CINEMA_CAP + 1;
  const rows = (capped ? all.slice(0, CINEMA_CAP) : all)
    .map(({ cinema, times }) => `
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 py-3 border-t border-cinema-800/80 first:border-t-0">
        <div class="flex items-center gap-2.5">
          ${favButton(cinema)}
          <div class="flex flex-wrap items-baseline gap-x-1.5">
            <a href="${cinemaLink(cinema)}" target="_blank" rel="noopener" data-cinema-link${goAttr(false, cinema)} class="tap-text text-sm font-semibold text-white hover:text-amber-400 transition">${esc(cinema.name)}</a>
            <span class="text-xs text-zinc-400">${esc(cinema.city || '')}</span>
            ${distanceBadge(cinema.id)}
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2 pl-8 sm:pl-0">${timePills(cinema, times, movie.language === 'MIX', movie)}</div>
      </div>`).join('') + (capped ? `
      <div class="py-3 border-t border-cinema-800/80">
        <button data-action="expandCinemas" data-id="${esc(movie.id)}" aria-label="${esc(t('moreCinemas', { n: all.length - CINEMA_CAP }) + ': ' + movie.title)}" class="tap-text text-sm font-semibold text-amber-400 hover:text-amber-300 transition">${esc(t('moreCinemas', { n: all.length - CINEMA_CAP }))} ›</button>
      </div>` : '');

  // The title opens this site's page for the film. On that page itself it is plain text (it never
  // leads to a cinema's site, where it would land among ticket buttons), with a link to the
  // information further down the page.
  const page = FOCUS_FILM ? '' : filmPageHref(movie);
  const titleHtml = page
    ? `<a href="${esc(page)}" title="${esc(t('filmPageLink', { title: movie.title }))}" class="hover:text-amber-400 transition">${esc(movie.title)}</a>`
    : esc(movie.title);
  // On the film's page: the trailer, as a link to YouTube (nothing from YouTube loads here).
  const trailer = FOCUS_FILM === movie.id && movie.trailer
    ? `<a href="https://www.youtube.com/watch?v=${esc(movie.trailer)}" target="_blank" rel="noopener noreferrer" title="${esc(t('trailerTitle'))}" class="tap-text inline-flex items-center gap-1.5 text-sm font-semibold text-amber-400 hover:text-amber-300"><span aria-hidden="true">▶</span> ${esc(t('trailer'))} <span class="font-normal text-zinc-400">(YouTube)</span></a>` : '';
  const info = FOCUS_FILM === movie.id && document.getElementById('film-info')
    ? `<a href="#film-info" class="tap-text text-sm font-semibold text-amber-400 hover:text-amber-300">${esc(t('aboutFilm'))} ↓</a>` : '';
  const about = trailer || info ? `<div class="flex flex-wrap items-center gap-x-5 gap-y-1 mt-2">${trailer}${info}</div>` : '';
  const metaHtml = `
            <div class="flex flex-wrap items-center gap-2 mt-2">
              ${getKijkwijzerBadge(movie.kijkwijzer)}
              ${languageBadge(movie.language)}
              ${durationHtml}
              ${movie.language === 'MIX' && movie.bothVersions ? `<span class="text-xs text-zinc-400 font-medium">${esc(t('bothVersions'))}</span>` : ''}
              <div class="flex flex-wrap gap-1.5">${genresHtml}</div>
            </div>${about}`;
  const sideHtml = `${saveButton(movie, true)}
            ${movie.isKids ? `<span class="whitespace-nowrap px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 text-xs font-bold">🧸 ${esc(t('kids'))}</span>` : ''}
            ${movie.nearestKm != null ? `<span class="whitespace-nowrap text-xs text-zinc-400">${esc(t('nearest'))} <span class="text-amber-300 font-semibold">${formatKm(movie.nearestKm)}</span></span>` : ''}`;
  const pick = pickTimeHtml(all.flatMap(r => r.times));
  if (CONFIG.showImages) return renderPosterCard(movie, { titleHtml, ratingsHtml, metaHtml, sideHtml, rows: pick + rows });

  return `
    <article data-film-card="${esc(movie.id)}" class="bg-cinema-900 border border-cinema-800 hover:border-cinema-700 rounded-2xl p-5 sm:p-6 transition shadow-lg">
      <div class="flex flex-col gap-3">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 class="text-xl font-bold text-white tracking-tight break-words hyphens-auto">${titleHtml}</h2>
            ${ratingsHtml ? `<div class="flex flex-wrap items-center gap-2 mt-2">${ratingsHtml}</div>` : ''}
            ${metaHtml}
          </div>
          <div class="flex flex-col items-end gap-1.5">${sideHtml}
          </div>
        </div>
        ${movie.synopsis ? `<p class="text-sm text-zinc-400 leading-relaxed max-w-3xl">${esc(movie.synopsis)}</p>` : ''}
        <div class="mt-2 bg-cinema-950/50 border border-cinema-800/80 rounded-xl px-4 py-1">${pick}${rows}</div>
      </div>
    </article>`;
}

// A poster-led card. Phones: small poster beside the title, times full width below.
// Computers: a large poster in its own column beside details and times, over a soft blurred copy of
// the same poster, as streaming and cinema apps do.
function renderPosterCard(movie, { titleHtml, ratingsHtml, metaHtml, sideHtml, rows }) {
  const src = posterFile(movie);
  const backdrop = src ? `
      <div class="hidden sm:block absolute inset-0 pointer-events-none" aria-hidden="true">
        <img src="${esc(src)}" alt="" loading="lazy" decoding="async" class="w-full h-full object-cover scale-125 blur-3xl opacity-30">
        <div class="absolute inset-0 bg-gradient-to-r from-cinema-900/30 via-cinema-900/85 to-cinema-900"></div>
      </div>` : '';
  const page = FOCUS_FILM ? '' : filmPageHref(movie);
  // Elsewhere the poster opens the film's page; on that page, a larger copy of itself.
  const poster = page
    ? `<a href="${esc(page)}" tabindex="-1" aria-hidden="true" class="block transition duration-300 group-hover/card:-translate-y-1">${posterHtml(movie, 'card')}</a>`
    : src
      ? `<button data-action="openPoster" data-id="${esc(movie.id)}" aria-label="${esc(t('enlargePoster', { title: movie.title }))}" class="block w-full rounded-xl cursor-zoom-in focus-visible:outline focus-visible:outline-2 focus-visible:outline-amber-400">${posterHtml(movie, 'card')}</button>`
      : posterHtml(movie, 'card');
  return `
    <article data-film-card="${esc(movie.id)}" class="group/card relative overflow-hidden bg-cinema-900 border border-cinema-800 hover:border-cinema-700 rounded-2xl transition shadow-lg">${backdrop}
      <div class="relative grid grid-cols-[5rem_minmax(0,1fr)] sm:grid-cols-[9rem_minmax(0,1fr)] lg:grid-cols-[11rem_minmax(0,1fr)] gap-x-4 sm:gap-x-7 gap-y-4 p-5 sm:p-6 lg:p-7">
        <div class="self-start sm:row-span-2">${poster}</div>
        <div class="min-w-0">
          <div class="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <h2 class="text-xl sm:text-2xl font-extrabold text-white tracking-tight leading-tight min-w-0 break-words hyphens-auto">${titleHtml}</h2>
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1.5 sm:flex-col sm:items-end sm:gap-1.5">${sideHtml}
            </div>
          </div>
          ${ratingsHtml ? `<div class="flex flex-wrap items-center gap-2.5 mt-3">${ratingsHtml}</div>` : ''}
          ${metaHtml}
          ${movie.synopsis ? `<p class="hidden sm:block text-sm text-zinc-300/90 leading-relaxed max-w-3xl mt-3 line-clamp-3">${esc(movie.synopsis)}</p>` : ''}
        </div>
        <div class="col-span-2 sm:col-span-1 sm:col-start-2 min-w-0">
          ${movie.synopsis ? `<p class="sm:hidden text-sm text-zinc-400 leading-relaxed mb-3">${esc(movie.synopsis)}</p>` : ''}
          <div class="bg-cinema-950/60 backdrop-blur-sm border border-cinema-800/80 rounded-xl px-4 py-1">${rows}</div>
        </div>
      </div>
    </article>`;
}

function renderTheaterCard({ cinema, items }) {
  const rows = items.map(({ movie, times }) => {
    const meta = [];
    const language = languageOf(times);   // at this cinema
    if (movie.duration) meta.push(t('minutes', { n: movie.duration }));
    if (language === 'OV') meta.push(t('ovSubtitled'));
    if (movie.genres.length) meta.push(movie.genres.map(genreLabel).join(', '));
    const page = FOCUS_FILM ? '' : filmPageHref(movie);
    const linkTitle = page ? ` title="${esc(t('filmPageLink', { title: movie.title }))}"` : '';
    const title = page
      ? `<a href="${esc(page)}"${linkTitle} class="tap-text text-sm font-bold text-white hover:text-amber-400 transition">${esc(movie.title)}</a>`
      : `<span class="text-sm font-bold text-white">${esc(movie.title)}</span>`;
    const poster = page && CONFIG.showImages
      ? `<a href="${esc(page)}" tabindex="-1" aria-hidden="true" class="shrink-0">${posterHtml(movie, 'row')}</a>`
      : posterHtml(movie, 'row');
    return `
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3 py-3 border-t border-cinema-800/80 first:border-t-0">
        <div class="sm:max-w-[45%] sm:shrink-0 flex items-center gap-3">
          ${poster}
          <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            ${title}${saveButton(movie)}
            ${scoreChipsHtml(movie.ratings)}
            ${getKijkwijzerBadge(movie.kijkwijzer)}
            ${language === 'NL' ? languageBadge(language) : ''}
          </div>
          ${meta.length ? `<p class="text-xs text-zinc-400 mt-0.5">${esc(meta.join(' · '))}</p>` : ''}
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2 min-w-0 sm:flex-1 sm:justify-end">${timePills(cinema, times, language === 'MIX', movie)}</div>
      </div>`;
  }).join('');

  const host = (() => { try { return new URL(cinema.website).hostname.replace(/^www\./, ''); } catch (e) { return t('map'); } })();
  return `
    <article class="bg-cinema-900 border border-cinema-800 hover:border-cinema-700 rounded-2xl p-5 sm:p-6 transition shadow-lg">
      <div class="theater-head flex items-start justify-between gap-3 mb-4">
        <div class="flex items-center gap-3">
          ${favButton(cinema, true)}
          <div>
            <h2 class="text-lg font-bold text-white">${esc(cinema.name)}</h2>
            <p class="text-xs text-zinc-400">${esc([cinema.address, cinema.city].filter(Boolean).join(', '))}${distanceTo(cinema.id) != null ? ` · <span class="text-amber-300/90 font-semibold">${formatKm(distanceTo(cinema.id))}</span>` : ''}</p>
          </div>
        </div>
        <a href="${cinemaLink(cinema)}" target="_blank" rel="noopener"${goAttr(false, cinema)} class="tap-text text-xs font-semibold text-amber-400 hover:text-amber-300 flex items-center gap-1 shrink-0">
          ${esc(host)}
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"/></svg>
        </a>
      </div>
      <div class="bg-cinema-950/50 border border-cinema-800/80 rounded-xl px-4 py-1">${pickTimeHtml(items.flatMap(i => i.times))}${rows}</div>
    </article>`;
}

function renderEmptyState() {
  const title = document.getElementById('emptyTitle');
  const text = document.getElementById('emptyText');
  const widen = document.getElementById('widenRadiusBtn');
  const inRange = cinemas.filter(c => isInRange(c.id));
  const coveredInRange = inRange.filter(c => cinemasWithData.has(c.id));
  const canWiden = state.location && state.radiusKm && state.radiusKm !== 100;
  const own = onlyOwnCinemas() && !filtersOn();
  const nextDay = own && nextOwnDay();

  if (state.location && state.radiusKm && coveredInRange.length === 0) {
    title.textContent = inRange.length
      ? t('noDataNear', { place: placeName(state.location) })
      : t('noCinemasWithin', rangeText());
    text.textContent = inRange.length ? t('stillAdding', { n: inRange.length, ...rangeText() }) : t('tryWider');
  } else if (foldText(state.search) && findsNothing(foldText(state.search))) {
    title.textContent = t('nothingFound', { q: state.search.trim() });
    text.textContent = t('nothingFoundText');
  } else if (filtersOn()) {
    title.textContent = t('noMatch');
    text.textContent = t('noMatchText');
  } else if (own) {
    title.textContent = t('noneAtOwn', ownCinemaName());
    text.textContent = t('noneAtOwnText');
  } else if (FOCUS_FILM) {
    title.textContent = t('filmOver');
    text.textContent = t('filmOverText');
  } else {
    title.textContent = t('noneThisDay');
    text.textContent = t(canWiden && !FOCUS_CINEMA ? 'noneThisDayWider' : 'noneThisDayText');
  }
  // Only offer what can help: a wider search doesn't change a cinema's own page or a film that
  // is on nowhere, and there is nothing to clear without filters.
  widen.classList.toggle('hidden', !canWiden || (!!foldText(state.search) && findsNothing(foldText(state.search))) || !!FOCUS_CINEMA || !!FOCUS_FILM);
  document.getElementById('resetFiltersBtn').classList.toggle('hidden', !filtersOn());
  document.getElementById('ownEmptyBtns').classList.toggle('hidden', !own);
  const nextBtn = document.getElementById('nextOwnDayBtn');
  nextBtn.classList.toggle('hidden', !nextDay);
  if (nextDay) nextBtn.textContent = t('toDay', { day: nextDay.fullLabel });
}

// On kinderfilms/ children's films are what the page is about; only an age is a filter there.
function kidsFilterSet() { return KIDS_PAGE ? !!state.age : state.kidsOnly; }

// The same for english-subtitles/ and its language.
const PAGE_LANGUAGE = SUBS_PAGE ? 'EN' : 'ALL';
function languageFilterSet() { return state.language !== PAGE_LANGUAGE; }

function filtersOn() {
  return kidsFilterSet() || languageFilterSet() || state.favsOnly || (!!state.pass && !FOCUS_CINEMA) || state.genres.length > 0 || !!state.format || !!state.daypart || !!state.search.trim();
}

// A film page, or a search, with nothing on the chosen day near the visitor: where and when it is on next.
// Other days within the chosen distance come first; else the nearest cinemas beyond it. Each cinema
// shows its first day with screenings still to come. '' when there are none (with these filters).
const NEXT_CINEMAS = 8;
function nextShowingsHtml() {
  const from = Date.now() - STARTED_GRACE_MS;
  const rows = DATE_OPTIONS.flatMap(o => timelineRows(o.iso, from, true).map(r => ({ ...r, day: o.iso })));
  const near = rows.filter(r => isInRange(r.cinema.id));
  const byCinema = new Map();
  for (const r of near.length ? near : rows) {
    const key = `${r.movie.id}|${r.cinema.id}`;   // a search can find several films
    const next = byCinema.get(key);
    if (!next) byCinema.set(key, { ...r, slots: [r.slot] });
    else if (next.day === r.day) next.slots.push(r.slot);
  }
  if (!byCinema.size) return '';
  const items = [...byCinema.values()]
    .sort((a, b) => (near.length ? a.day.localeCompare(b.day) : 0) || compareCinemas(a.cinema, b.cinema))
    .slice(0, NEXT_CINEMAS);
  const films = [...new Map([...byCinema.values()].map(r => [r.movie.id, r.movie])).values()];
  const page = !FOCUS_FILM && films.length === 1 ? filmPageHref(films[0]) : '';
  const title = near.length ? (isToday(state.date) ? t('nextToday') : t('nextNear', { day: dayLong(state.date) }))
    : t(FOCUS_FILM ? 'nextFar' : 'nextFarSearch', rangeText());
  return `
    <section id="nextShowings" class="bg-cinema-900 border border-cinema-800 rounded-2xl p-4 sm:p-6">
      <h2 class="text-base sm:text-lg font-bold text-white mb-2">${esc(title)}</h2>
      ${items.map(({ cinema, day, slots, movie }) => `
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 py-3 border-t border-cinema-800/80">
        <div class="min-w-0">
          <p class="text-sm font-bold text-amber-300">${esc(dayLong(day).replace(/^./, c => c.toUpperCase()))}</p>
          ${FOCUS_FILM ? '' : `<p class="mt-0.5"><a href="${esc(filmPageHref(movie))}" class="tap-text text-sm font-bold text-white hover:text-amber-400 transition">${esc(movie.title)}</a></p>`}
          <p class="flex flex-wrap items-baseline gap-x-1.5 mt-0.5">
            <a href="${cinemaLink(cinema)}" target="_blank" rel="noopener"${goAttr(false, cinema)} class="tap-text text-sm font-semibold text-white hover:text-amber-400 transition">${esc(cinema.name)}</a>
            <span class="text-xs text-zinc-400">${esc(cinema.city || '')}</span>
            ${distanceBadge(cinema.id)}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">${timePills(cinema, slots, movie.language === 'MIX', movie, day)}</div>
      </div>`).join('')}
      ${page ? `<p class="pt-3 border-t border-cinema-800/80"><a href="${esc(page)}" class="tap-text text-sm font-semibold text-amber-400 hover:text-amber-300 transition">${esc(t('allShowings', { title: films[0].title }))} ›</a></p>` : ''}
    </section>`;
}

// =========================================================================
// BY START TIME ("what starts next near me")
// =========================================================================
const TIMELINE_PAGE = 60;
const STARTED_GRACE_MS = 5 * 60 * 1000;   // trailers run first, so a film that "started" 5 minutes ago is still catchable
let timelineLimit = TIMELINE_PAGE;

// Needs a place: a by-time list of the whole country is no use to anyone.
function effectiveView() { return state.view === 'now' && !placeSettled() ? 'movie' : state.view; }
function isToday(iso) { return iso === toLocalIsoDate(new Date()); }
function startMs(day, time) { return new Date(`${day}T${time}:00`).getTime(); }
function nextDayIso(iso) {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + 1);
  return toLocalIsoDate(d);
}

// Every screening of the filtered films on one day, earliest first, then favourites, then nearest.
function timelineRows(date, fromMs, anywhere = false) {
  const rows = [];
  for (const movie of getFilteredMovies(date, anywhere)) {
    for (const [cid, slots] of movie.byCinema) {
      for (const slot of slots) {
        const at = startMs(date, slot.time);
        if (fromMs != null && at < fromMs) continue;
        rows.push({ movie, cinema: getCinema(cid), slot, at, km: distanceTo(cid), fav: favoriteTheaterIds.has(cid) });
      }
    }
  }
  return rows.sort((a, b) => a.at - b.at || (b.fav - a.fav) || ((a.km ?? Infinity) - (b.km ?? Infinity)) || a.movie.title.localeCompare(b.movie.title));
}

// Today: from now on, and tomorrow's too when the evening is nearly over. Other days: the whole day.
function buildTimeline() {
  const today = isToday(state.date);
  const rows = timelineRows(state.date, today ? Date.now() - STARTED_GRACE_MS : null);
  const next = nextDayIso(state.date);
  if (today && rows.length < 8 && !dayLoaded(next)) loadDay(next).then(() => { if (isToday(state.date)) render(true); });
  const tomorrow = today && rows.length < 8 ? timelineRows(next, null) : [];
  return { today, rows, tomorrow };
}

function relativeLabel(at, now = Date.now()) {
  const mins = Math.round((at - now) / 60000);
  if (mins <= 0) return t('startsNow');
  return mins > 180 ? '' : t('inMinutes', { n: mins });
}

const SHARE_ICON = '<svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 3v12M8 7l4-4 4 4M5 12v7a2 2 0 002 2h10a2 2 0 002-2v-7"/></svg>';
const SMALL_STAR = '<svg class="inline w-3 h-3 -mt-0.5 mr-0.5 text-amber-400" fill="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>';

// The button that opens the share / calendar panel for one screening (or for a cinema's times that day).
function shareButton(movie, cinema, day, time, extraClass = '') {
  return `<button data-action="openShowing" data-film="${esc(movie.id)}" data-cinema="${esc(cinema.id)}" data-day="${esc(day)}" data-time="${esc(time || '')}"
    class="icon-btn shrink-0 p-2 rounded-lg text-zinc-400 hover:text-amber-300 hover:bg-cinema-800 transition ${extraClass}"
    title="${esc(t('share'))} / ${esc(t('addToCalendar'))}" aria-label="${esc(t('shareShowing', { title: movie.title, time: time || '' }).trim())}">${SHARE_ICON}</button>`;
}

// The whole row opens tickets (the title link stretches over it); the share button sits on top at the end.
function timelineRow(r, live) {
  const s = r.slot;
  const hasTicket = hasTicketLink(s);
  const ticketBtn = hasTicket ? 'bg-amber-500 text-zinc-950 group-hover:bg-amber-400' : 'bg-cinema-800 text-zinc-200';
  const href = hasTicket ? safeUrl(s.url) : cinemaLink(r.cinema);
  const city = r.cinema.city && !r.cinema.name.includes(r.cinema.city) ? r.cinema.city : '';
  const flags = (formatsOf(s).length ? `<span class="text-[.75rem] font-bold text-zinc-400">${esc(formatsOf(s).join(' · '))}</span>` : '')
    + specialBadges(s) + (englishSubsBadge(s) ? ` ${englishSubsBadge(s)}` : '');
  const scores = scoreChipsHtml(r.movie.ratings);
  const age = r.movie.kijkwijzer ? `<span class="text-xs font-bold text-zinc-400" title="${esc(ageTitle(r.movie.kijkwijzer))}">${esc(ageLabel(r.movie.kijkwijzer))}</span>` : '';
  const label = `${r.movie.title}, ${s.time}, ${r.cinema.name}: ${t(hasTicket ? 'tickets' : 'website')}`;
  return `
    <div data-result data-at="${r.at}" ${live ? 'data-live="1"' : ''}
       class="timeline-row group relative flex items-center gap-2 sm:gap-4 pl-3 sm:pl-4 pr-1.5 sm:pr-2 py-3 rounded-xl bg-cinema-900 border ${r.fav ? 'border-amber-500/30' : 'border-cinema-800'} hover:border-amber-400/70 hover:bg-cinema-850 transition">
      <div class="w-16 sm:w-[4.5rem] shrink-0">
        <div class="text-lg font-extrabold text-amber-300 tabular-nums leading-tight">${esc(s.time)}</div>
        <div class="rel text-xs text-zinc-400 font-medium leading-tight">${live ? esc(relativeLabel(r.at)) : ''}</div>
        <span class="sm:hidden inline-block mt-1.5 px-1.5 py-0.5 rounded-md text-xs font-bold ${ticketBtn}" aria-hidden="true">${esc(t(hasTicket ? 'tickets' : 'website'))}</span>
      </div>
      ${posterHtml(r.movie, 'row')}
      <div class="min-w-0 flex-1">
        <div class="flex items-center gap-2 min-w-0">
          <a href="${href}" target="_blank" rel="noopener"${goAttr(hasTicket, r.cinema, r.movie)} title="${esc(t(hasTicket ? 'bookScreening' : 'cinemaWebsite'))}" aria-label="${esc(label)}"
             class="font-bold text-white truncate focus:outline-none after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-2 focus-visible:after:ring-amber-400">${esc(r.movie.title)}</a>
          ${r.movie.isKids ? '<span class="shrink-0" aria-hidden="true">🧸</span>' : ''}
        </div>
        ${scores || r.movie.duration || age ? `<div class="flex flex-wrap items-center gap-1.5 mt-1">${scores}${r.movie.duration ? `<span class="text-xs text-zinc-400 font-medium tabular-nums">${esc(t('minutes', { n: r.movie.duration }))}</span>` : ''}${age}</div>` : ''}
        <div class="flex flex-wrap items-center gap-x-2 gap-y-1 mt-1 text-xs text-zinc-400">
          <span>${r.fav ? SMALL_STAR : ''}<span class="text-zinc-200 font-medium">${esc(r.cinema.name)}</span>${city ? ` <span class="text-zinc-400">${esc(city)}</span>` : ''}</span>
          ${r.km != null ? `<span class="text-amber-300/80 font-semibold tabular-nums">${formatKm(r.km)}</span>` : ''}
          ${languageBadge(s.version)}
          ${flags}
        </div>
      </div>
      <span class="shrink-0 hidden sm:inline-flex px-3 py-1.5 rounded-lg text-xs font-bold transition ${ticketBtn}" aria-hidden="true">${esc(t(hasTicket ? 'tickets' : 'website'))}</span>
      <div class="shrink-0 flex flex-col sm:flex-row items-center max-sm:-mr-1">
        ${saveButton(r.movie, false, 'relative z-10')}
        ${shareButton(r.movie, r.cinema, toLocalIsoDate(new Date(r.at)), s.time, 'relative z-10')}
      </div>
    </div>`;
}

function renderTimeline({ today, rows, tomorrow }) {
  const where = !state.location ? t(state.search.trim() ? 'inNL' : 'atYours') : state.radiusKm ? rangeText().near : t('inNL');
  const dayLabel = (DATE_OPTIONS.find(o => o.iso === state.date) || {}).fullLabel || state.date;
  const head = today
    ? `<h2 class="text-xl font-extrabold text-white tracking-tight">${esc(t('upNext'))}</h2><p class="hidden sm:block text-sm text-zinc-400 mt-0.5">${esc(t('upNextText', { where }))}</p>`
    : `<h2 class="text-xl font-extrabold text-white tracking-tight first-letter:uppercase">${esc(t('dayByTime', { day: dayLabel }))}</h2><p class="hidden sm:block text-sm text-zinc-400 mt-0.5">${esc(t('dayByTimeText', { where }))}</p>`;

  const divider = text => `<div class="pt-4 pb-1 text-xs font-bold uppercase tracking-wider text-zinc-400">${esc(text)}</div>`;
  const parts = [`<div class="mb-2">${head}</div>`];
  let shown = 0;
  let lastHour = null;
  const add = (list, live) => {
    for (const r of list) {
      if (shown >= timelineLimit) return;
      const hour = r.slot.time.slice(0, 2);
      if (hour !== lastHour) { parts.push(divider(`${hour}:00`)); lastHour = hour; }
      parts.push(timelineRow(r, live));
      shown++;
    }
  };
  // Starred cinemas first, each part in time order. Only when there is something in both parts.
  const favRows = rows.filter(r => r.fav);
  if (favRows.length && (favRows.length < rows.length || !state.location)) {
    const section = text => `<h3 class="pt-4 text-base font-extrabold text-white">${esc(text)}</h3>`;
    parts.push(section(t('yourCinemas')));
    add(favRows, today);
    if (shown < timelineLimit && favRows.length < rows.length) {
      parts.push(`<div class="mt-4 border-t border-cinema-800"></div>`, section(t(state.location ? 'alsoNearby' : 'otherCinemas')));
      lastHour = null;
      add(rows.filter(r => !r.fav), today);
    }
  } else {
    add(rows, today);
  }
  if (tomorrow.length && shown < timelineLimit) {
    parts.push(`<div class="pt-6 pb-1 border-t border-cinema-800 mt-4"><h3 class="text-base font-extrabold text-white">${esc(t('tomorrowFrom'))}</h3>${rows.length ? '' : `<p class="text-sm text-zinc-400 mt-0.5">${esc(t(filtersOn() ? 'noMatchToday' : 'nothingLeftToday'))}</p>`}</div>`);
    lastHour = null;
    add(tomorrow, false);
  }
  const total = rows.length + tomorrow.length;
  if (total > shown) {
    parts.push(`<div class="pt-4 text-center"><button data-action="showMoreTimeline" class="px-5 py-2.5 rounded-xl bg-cinema-800 hover:bg-cinema-700 text-zinc-100 font-semibold text-sm transition">${esc(t('showMore', { n: Math.min(TIMELINE_PAGE, total - shown) }))}</button></div>`);
  }
  return parts.join('');
}

function showMoreTimeline() {
  timelineLimit += TIMELINE_PAGE;
  render(true);
}

// Keeps "in 12 min" current, drops screenings that have started, and rolls over at midnight.
function tickTimeline() {
  if (document.hidden || !document.getElementById('loadingState').classList.contains('hidden')) return;
  const todayIso = toLocalIsoDate(new Date());
  if (DATE_OPTIONS[0].iso !== todayIso) {
    const wasToday = state.date === DATE_OPTIONS[0].iso;
    DATE_OPTIONS = buildDateOptions();
    if (wasToday || !DATE_OPTIONS.some(o => o.iso === state.date)) state.date = todayIso;
    renderDateButtons();
    render();
    return;
  }
  if (effectiveView() !== 'now' || !isToday(state.date)) return;
  const now = Date.now();
  const live = [...document.querySelectorAll('.timeline-row[data-live]')];
  if (live.some(el => Number(el.dataset.at) < now - STARTED_GRACE_MS)) { render(true); return; }
  for (const el of live) el.querySelector('.rel').textContent = relativeLabel(Number(el.dataset.at), now);
}

function render(keepTimelineLimit = false) {
  if (!waitForDay(state.date, keepTimelineLimit)) return;
  renderResults(keepTimelineLimit);
  renderSharedShowing();
  renderSavedFilms();
  updateFavTip();
  // The phone filter sheet closes with a button that says how much there is to see.
  document.querySelectorAll('.show-results').forEach(btn => {
    btn.textContent = t('showResults', { what: document.getElementById('resultSummary').textContent || t('zeroResults') });
  });
}

// A day that is not here yet (a day button pressed before the background loading got to it):
// the list fades while it comes, then shows. If it cannot be loaded, the list says so; the next
// press of a day button tries again.
function waitForDay(day, keepTimelineLimit) {
  const container = document.getElementById('contentContainer');
  const ready = dayLoaded(day) || !document.getElementById('loadingState').classList.contains('hidden');
  container.classList.toggle('opacity-40', !ready && dayStatus.get(day) !== 'failed');
  container.setAttribute('aria-busy', String(!ready));
  if (ready) return true;
  if (dayStatus.get(day) === 'failed') {
    container.innerHTML = `<p class="py-16 text-center text-sm text-zinc-400">${esc(t('dayLoadFailed'))}</p>`;
    document.getElementById('resultSummary').textContent = '';
    document.getElementById('emptyState').classList.add('hidden');
    return false;
  }
  loadDay(day).then(() => { if (state.date === day) render(keepTimelineLimit); });
  return false;
}

// How many cinemas the pass and favourites filters leave out: those that would otherwise be in this
// list. The pass is remembered between visits, so a cinema must not seem missing because of it.
function hiddenCinemas() {
  if (FOCUS_CINEMA || !(state.pass || state.favsOnly)) return 0;
  const { pass, favsOnly } = state;
  const inList = () => {
    // The list by time leaves out what has started; the others show the whole day.
    const from = effectiveView() === 'now' && isToday(state.date) ? Date.now() - STARTED_GRACE_MS : null;
    return new Set(timelineRows(state.date, from).map(r => r.cinema.id));
  };
  const shown = inList();
  try {
    state.pass = '';
    state.favsOnly = false;
    return [...inList()].filter(id => !shown.has(id)).length;
  } finally {
    state.pass = pass;
    state.favsOnly = favsOnly;
  }
}

const listHeading = text => `<h2 class="text-lg font-extrabold text-white tracking-tight">${esc(text)}</h2>`;

function renderResults(keepTimelineLimit) {
  if (!keepTimelineLimit) timelineLimit = TIMELINE_PAGE;
  updateControlStyles();
  renderLocationSummary();

  const container = document.getElementById('contentContainer');
  const emptyState = document.getElementById('emptyState');
  const summary = document.getElementById('resultSummary');
  const view = effectiveView();
  container.className = view === 'now' ? 'space-y-2' : 'space-y-5';

  // Every filter in use is a chip above the results; tapping one removes that filter only.
  const chips = [];
  if (kidsFilterSet()) chips.push(['kids', state.age ? `${t('hintKids')} · ${t('kidsAgeHint', { r: kidsAgeRange(state.age) })}` : t('hintKids')]);
  if (languageFilterSet()) chips.push(['lang', t({ NL: 'hintNL', OV: 'hintOV', EN: 'enSubsTitle' }[state.language])]);
  if (state.favsOnly) chips.push(['favs', t('hintFavs', { n: favoriteTheaterIds.size })]);
  if (onlyOwnCinemas()) chips.push(['own', `★ ${t('onlyOwn', ownCinemaName())}`]);
  if (state.pass && !FOCUS_CINEMA) chips.push(['pass', t('hintPass', { name: PASSES[state.pass].short })]);
  for (const g of state.genres) chips.push(['genre:' + g, t('genre_' + g)]);
  if (state.format) chips.push(['format', state.format === '*' ? t('specialGroup') : t('hintFormat', { name: formatName(state.format) })]);
  if (state.daypart) chips.push(['daypart', `${t('part_' + state.daypart)} (${t('partTitle_' + state.daypart).toLowerCase()})`]);
  if (state.search.trim()) chips.push(['search', `"${state.search.trim()}"`]);
  document.getElementById('activeFilterNotice').classList.toggle('hidden', chips.length === 0);
  document.querySelector('#activeFilterNotice [data-action="resetAllFilters"]').classList.toggle('hidden', !filtersOn());   // the ★ chip alone is cleared by its own cross
  document.getElementById('activeFilterText').innerHTML = chips.map(([id, label]) =>
    `<button data-action="removeFilter" data-id="${id}" class="filter-chip inline-flex items-center gap-1.5 pl-2.5 pr-2 py-1.5 rounded-lg bg-amber-500/15 border border-amber-400/40 text-amber-200 hover:bg-amber-500/25 hover:text-white font-semibold transition" aria-label="${esc(t('removeFilter', { name: label }))}">${esc(label)}<svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2.4" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/></svg></button>`
  ).join('');

  const nHidden = hiddenCinemas();
  const hiddenNote = document.getElementById('hiddenCinemas');
  hiddenNote.textContent = nHidden ? t('cinemasHidden', { n: nHidden }) : '';
  hiddenNote.classList.toggle('hidden', !nHidden);

  const showEmpty = () => {
    const searching = !FOCUS_FILM && !!foldText(state.search);
    if (searching && !allDaysLoaded()) {   // say nothing is on only when that is known
      const asked = state.search;
      loadAllDays().then(() => { if (state.search === asked) render(true); });
      container.innerHTML = `<p class="py-16 text-center text-sm text-zinc-400">${esc(t('checkingDays'))}</p>`;
      emptyState.classList.add('hidden');
      summary.textContent = '';
      return;
    }
    const next = FOCUS_FILM || searching ? nextShowingsHtml() : '';
    if (next) {
      container.innerHTML = next;
      emptyState.classList.add('hidden');
      summary.textContent = '';
      return;
    }
    container.innerHTML = '';
    emptyState.classList.remove('hidden');
    summary.textContent = t('zeroResults');
    renderEmptyState();
  };

  if (view === 'now') {
    const timeline = buildTimeline();
    const total = timeline.rows.length + timeline.tomorrow.length;
    if (!total) { showEmpty(); return; }
    emptyState.classList.add('hidden');
    summary.textContent = t('nShowtimes', { n: total });
    container.innerHTML = renderTimeline(timeline);
    return;
  }

  const filtered = getFilteredMovies();
  if (filtered.length === 0) { showEmpty(); return; }
  emptyState.classList.add('hidden');

  if (view === 'movie') {
    summary.textContent = t('nFilms', { n: filtered.length });
    // Without a place: what is on in the visitor's own cinemas first, then the rest of the country.
    const isOwn = movie => [...movie.byCinema.keys()].some(id => favoriteTheaterIds.has(id));
    const own = ownStart() ? filtered.filter(isOwn) : [];
    const films = own.length ? [...own, ...filtered.filter(m => !isOwn(m))] : filtered;
    const split = own.length > 0 && own.length < films.length;
    showList(container, films.map((movie, i) => () =>
      (split && i === 0 ? listHeading(t('inYourCinemas')) : '') + (split && i === own.length ? listHeading(t('elsewhere')) : '') + renderMovieCard(movie)
    ), CARD_PAGE, films);
  } else {
    const byCinema = new Map();
    for (const movie of filtered) {
      for (const [cid, times] of movie.byCinema) {
        if (!byCinema.has(cid)) byCinema.set(cid, { cinema: getCinema(cid), items: [] });
        byCinema.get(cid).items.push({ movie, times });
      }
    }
    const grouped = [...byCinema.values()].sort((a, b) => compareCinemas(a.cinema, b.cinema));
    summary.textContent = t('nCinemas', { n: grouped.length });
    // Starred cinemas come first (compareCinemas); name both parts when there are both.
    const nFav = grouped.filter(g => favoriteTheaterIds.has(g.cinema.id)).length;
    const split = nFav > 0 && nFav < grouped.length;
    showList(container, grouped.map((g, i) => () =>
      (split && i === 0 ? listHeading(t('yourCinemas')) : '') + (split && i === nFav ? listHeading(t(state.location ? 'alsoNearby' : 'otherCinemas')) : '') + renderTheaterCard(g)
    ), THEATER_PAGE, filtered);
  }
}

// =========================================================================
// LONG LISTS: the first page of cards, more as the end comes near
// =========================================================================
// The whole country without a place is 150+ films, each on in dozens of cinemas: drawing all of
// it at once kept a phone busy for seconds. A list shows a page of cards, and the next page when
// its "show more" button comes within a screen of view (or is pressed). Changing the day, view,
// place or a filter starts again at the top; starring a cinema keeps what is open.
const CARD_PAGE = 20;
const THEATER_PAGE = 8;
const CINEMA_CAP = 5;
const expandedFilms = new Set();  // film cards showing all their cinemas
let list = { key: '', items: [], shown: 0, page: CARD_PAGE, byId: new Map() };

function listKey() {
  const loc = state.location ? `${state.location.lat},${state.location.lon}` : '';
  return JSON.stringify([effectiveView(), state.date, state.daypart, state.search, loc, state.radiusKm, state.language, state.kidsOnly, state.age,
                         state.favsOnly, state.pass, state.genres.join(), state.format, state.sortBy, uiLang]);
}

function showList(container, items, page, movies) {
  const key = listKey();
  if (key !== list.key) expandedFilms.clear();
  const shown = Math.min(items.length, key === list.key ? Math.max(list.shown, page) : page);
  list = { key, items, shown, page, byId: new Map(movies.map(m => [m.id, m])) };
  container.innerHTML = items.slice(0, shown).map(f => f()).join('') + moreButton();
  watchMoreButton();
}

function moreButton() {
  const rest = list.items.length - list.shown;
  if (rest <= 0) return '';
  return `<div class="list-more pt-2 text-center"><button data-action="showMoreList" class="px-5 py-2.5 rounded-xl bg-cinema-800 hover:bg-cinema-700 text-zinc-100 font-semibold text-sm transition">${esc(t('showMore', { n: Math.min(list.page, rest) }))}</button></div>`;
}

function showMoreList() {
  const container = document.getElementById('contentContainer');
  const old = container.querySelector('.list-more');
  const from = list.shown;
  list.shown = Math.min(list.items.length, from + list.page);
  const pressed = old && old.contains(document.activeElement);
  if (old) old.remove();
  const last = container.lastElementChild;
  container.insertAdjacentHTML('beforeend', list.items.slice(from, list.shown).map(f => f()).join('') + moreButton());
  // Pressed with the keyboard: go on at the first new card.
  if (pressed) { const first = last && last.nextElementSibling; const link = first && first.querySelector('a, button'); if (link) link.focus(); }
  watchMoreButton();
}

let moreObserver = null;
function watchMoreButton() {
  if (!('IntersectionObserver' in window)) return;
  if (!moreObserver) {
    moreObserver = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) { moreObserver.disconnect(); showMoreList(); }
    // Within a screen below the view, or anywhere above it (a jump to the end skips past it).
    }, { rootMargin: '1000000px 0px 100% 0px' });
  }
  moreObserver.disconnect();
  const btn = document.querySelector('#contentContainer .list-more');
  if (btn) moreObserver.observe(btn);
}

function expandCinemas(id) {
  const movie = list.byId.get(id);
  const card = movie && document.querySelector(`[data-film-card="${CSS.escape(id)}"]`);
  if (!card) return;
  expandedFilms.add(id);
  card.outerHTML = renderMovieCard(movie);
  // Go on at the first cinema that was hidden.
  const fresh = document.querySelector(`[data-film-card="${CSS.escape(id)}"]`);
  const links = fresh ? fresh.querySelectorAll('[data-cinema-link]') : [];
  if (links[CINEMA_CAP]) links[CINEMA_CAP].focus({ preventScroll: true });
}

function renderFooter() {
  const covered = cinemas.filter(c => cinemasWithData.has(c.id)).length;
  document.getElementById('coverageFooter').textContent = t('coverageFooter', { covered, total: cinemas.length });
  if (Object.keys(ratingByFilm).length && !document.getElementById('scoresCredit')) {
    const p = document.createElement('p');
    p.id = 'scoresCredit';
    p.innerHTML = `${esc(t('scoresCredit'))} <a href="https://www.omdbapi.com/" target="_blank" rel="noopener" class="text-amber-400 hover:underline">OMDb API</a> (CC BY-NC 4.0).`
      + (ratingsViaTmdb ? ` ${esc(t('tmdbCredit'))} <a href="https://www.themoviedb.org/" target="_blank" rel="noopener" class="text-amber-400 hover:underline">TMDB</a>.` : '');
    document.getElementById('coverageFooter').after(p);
  }
  if (dataUpdatedAt) {
    const d = new Date(dataUpdatedAt);
    if (!isNaN(d)) document.getElementById('dataUpdatedLabel').textContent =
      t('updated', { when: d.toLocaleString(locale(), { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) });
  }
}

// =========================================================================
// INTERACTIONS
// =========================================================================
// The age chips belong to the kids films filter and show only while it is on. The age picked is
// kept in this browser (localStorage), so a parent finds it set the next time.
let genresOpen = false;   // phones: the genre chips in the sheet
function toggleGenres() { genresOpen = !genresOpen; render(); }
function toggleGenre(genre) {
  state.genres = GENRE_CHOICES.filter(g => state.genres.includes(g) !== (g === genre));
  render();
}
function toggleKidsFilter() { state.kidsOnly = !state.kidsOnly; render(); }
function keepKidsAge(age) {
  state.age = age;
  if (age) safeStorage.setItem(STORAGE_KEY_KIDS_AGE, age);
  else safeStorage.removeItem(STORAGE_KEY_KIDS_AGE);
}
function setKidsAge(age) { keepKidsAge(age); render(); }
function clearKidsFilter() { if (KIDS_PAGE) keepKidsAge(''); else state.kidsOnly = false; }
function toggleFavFilter() { state.favsOnly = !state.favsOnly; render(); }

function toggleFavorite(cinemaId) {
  const cinema = getCinema(cinemaId);
  if (favoriteTheaterIds.has(cinemaId)) {
    favoriteTheaterIds.delete(cinemaId);
    showToast(t('removedFav', { name: cinema ? cinema.name : t('cinemaFallback') }));
  } else {
    favoriteTheaterIds.add(cinemaId);
    countUse('favoriet');
    showToast(t('addedFav', { name: cinema ? cinema.name : t('cinemaFallback') }));
  }
  saveFavorites();
  render();
  if (!document.getElementById('theaterModal').classList.contains('hidden')) renderTheaterModalList();
}

function clearSearch() {
  state.search = '';
  document.getElementById('searchInput').value = '';
  hideSearchSuggestions();
  render();
}

function resetAllFilters() {
  state.search = '';
  clearKidsFilter();
  state.language = PAGE_LANGUAGE;
  state.favsOnly = false;
  state.genres = [];
  state.format = '';
  state.daypart = '';
  setPass('');
  document.getElementById('searchInput').value = '';
  render();
}

function removeFilter(id) {
  if (id === 'kids') clearKidsFilter();
  else if (id === 'lang') state.language = PAGE_LANGUAGE;
  else if (id === 'favs') state.favsOnly = false;
  else if (id === 'own') { showAllFilms(); return; }
  else if (id === 'pass') setPass('');
  else if (id.startsWith('genre:')) state.genres = state.genres.filter(g => g !== id.slice(6));
  else if (id === 'format') state.format = '';
  else if (id === 'daypart') state.daypart = '';
  else if (id === 'search') { state.search = ''; document.getElementById('searchInput').value = ''; }
  render();
  // Keyboard users keep their place: on to the next chip, or the Filters button when none are left.
  const next = document.querySelector('#activeFilterText button');
  (next || document.getElementById('filtersBtn')).focus({ preventScroll: true });
}

// =========================================================================
// PHONES: FILTER SHEET AND FOLDING SEARCH
// =========================================================================
const PHONE_QUERY = '(max-width: 639.98px)';   // below Tailwind's sm breakpoint
function isPhone() { return window.matchMedia(PHONE_QUERY).matches; }
let filterSheetOpen = false;
let searchOpen = false;

function setFilterSheet(open) {
  const wasOpen = filterSheetOpen;
  filterSheetOpen = open;
  if (open && !wasOpen && genresOpen) toggleGenres();   // opens folded: the whole sheet at a glance
  const panel = document.getElementById('filterPanel');
  panel.classList.toggle('is-open', open);
  document.getElementById('filterBackdrop').classList.toggle('hidden', !open);
  document.getElementById('filtersBtn').setAttribute('aria-expanded', String(open));
  document.body.classList.toggle('overflow-hidden', open);
  if (open) {
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-modal', 'true');
    panel.querySelector('[data-action="closeFilterSheet"]').focus();
  } else {
    panel.removeAttribute('role');
    panel.removeAttribute('aria-modal');
    if (wasOpen && isPhone()) document.getElementById('filtersBtn').focus({ preventScroll: true });
  }
}

// Wide screens: the menus under "Mijn bioscopen" and Filters. One is open at a time.
const MENUS = { cinemas: ['cinemasPop', 'myCinemasBtn', 'cinemasArrow'], filters: ['filterPop', 'filtersBtn', 'filtersArrow'] };
let openMenu = '';
function setMenu(name, refocus = false) {
  const was = openMenu;
  openMenu = name;
  if (name && locationOpen && placeSettled()) toggleLocationPanel(false);
  for (const [key, [pop, btn, arrow]] of Object.entries(MENUS)) {
    document.getElementById(pop).classList.toggle('is-open', key === name);
    document.getElementById(btn).setAttribute('aria-expanded', String(key === name));
    document.getElementById(arrow).classList.toggle('rotate-180', key === name);
  }
  if (name === 'filters') [...document.querySelectorAll('#filterPop button')].find(b => b.offsetParent).focus({ preventScroll: true });   // the menu comes before its button in the page
  if (!name && was && refocus) document.getElementById(MENUS[was][1]).focus({ preventScroll: true });
}
function openFilters() { if (isPhone()) setFilterSheet(true); else setMenu(openMenu === 'filters' ? '' : 'filters'); }
function closeFilters() { if (filterSheetOpen) setFilterSheet(false); else setMenu('', true); }

// A click anywhere else closes an open menu.
function closeMenusOutside(e) {
  if (isPhone()) return;
  const inside = ids => ids.some(id => e.composedPath().includes(document.getElementById(id)));
  if (openMenu && !inside(MENUS[openMenu].slice(0, 2))) setMenu('');
  if (locationOpen && placeSettled() && !inside(['locationPanel', 'locationChip']) && !e.target.closest('[data-action="focusLocationInput"]')) toggleLocationPanel(false);
}

// The age chips and the sorting sit in the sheet on phones, and in the bar on wide screens.
function placeControls() {
  const phone = isPhone();
  // On kinderfilms/ the ages stand under the page's title: the first thing a parent picks.
  document.getElementById(KIDS_PAGE ? 'pageAges' : phone ? 'kidsGroup' : 'agesWide').append(document.getElementById('kidsAges'));
  const sort = document.getElementById(phone ? 'sortNarrow' : 'sortWide');
  sort.append(document.querySelector('label[for="sortSelect"]'), document.getElementById('sortSelect'));
}

// On phones the search field folds away once a place is chosen; it stays open while it holds a search.
function updateSearchBox() {
  const foldable = placeSettled();
  const shown = !foldable || searchOpen || !!state.search;
  document.getElementById('searchBox').classList.toggle('max-sm:hidden', !shown);
  const toggle = document.getElementById('searchToggle');
  toggle.classList.toggle('max-sm:block', foldable);
  toggle.setAttribute('aria-expanded', String(shown));
}

function toggleSearch() {
  const shown = searchOpen || !!state.search;
  searchOpen = !shown;
  updateSearchBox();
  if (searchOpen || state.search) document.getElementById('searchInput').focus();
}

// =========================================================================
// CINEMA MODAL
// =========================================================================
function openTheaterModal() {
  setMenu('');
  document.getElementById('theaterModal').classList.remove('hidden');
  document.getElementById('theaterSearchInput').value = '';
  const inRangeOnly = document.getElementById('modalInRangeOnly').parentElement;
  inRangeOnly.classList.toggle('hidden', !(state.location && state.radiusKm));
  inRangeOnly.querySelector('span').textContent = state.radiusKm === TOWN_ONLY ? t('onlyTown', { place: townName(state.location) }) : t('onlyInRadius');
  renderTheaterModalList();
  document.getElementById('theaterSearchInput').focus();
}

function closeTheaterModal() {
  document.getElementById('theaterModal').classList.add('hidden');
}

function renderTheaterModalList() {
  const q = document.getElementById('theaterSearchInput').value.trim().toLowerCase();
  const rangeOnly = document.getElementById('modalInRangeOnly').checked && state.location && state.radiusKm;
  const list = cinemas
    .filter(c => !q || c.name.toLowerCase().includes(q) || (c.city || '').toLowerCase().includes(q))
    .filter(c => q || !rangeOnly || isInRange(c.id) || favoriteTheaterIds.has(c.id))
    .filter(c => !state.pass || PASSES[state.pass].test(c))
    .sort(compareCinemas);
  const shown = list.slice(0, 150);

  document.getElementById('theaterModalList').innerHTML = shown.map(c => {
    const isFav = favoriteTheaterIds.has(c.id);
    const hasData = cinemasWithData.has(c.id);
    const km = distanceTo(c.id);
    return `
      <button data-action="toggleFavorite" data-id="${esc(c.id)}" class="flex items-center justify-between gap-3 p-3.5 rounded-xl border text-left transition ${isFav ? 'bg-amber-500/15 border-amber-400/60 text-white' : 'bg-cinema-950/60 border-cinema-800 hover:border-cinema-600 text-zinc-300'}">
        <div class="min-w-0">
          <div class="text-sm font-bold leading-snug truncate">${esc(c.name)}</div>
          <div class="text-xs ${isFav ? 'text-amber-300/80' : 'text-zinc-400'}">${esc(c.city || '')}${km != null ? ' · ' + formatKm(km) : ''}</div>
          <div class="text-[.75rem] mt-1 font-semibold ${hasData ? 'text-emerald-400' : 'text-zinc-400'}">${esc(t(hasData ? 'hasShowtimes' : 'notCoveredYet'))}</div>
        </div>
        <span class="shrink-0 ${isFav ? 'text-amber-400' : 'text-zinc-500'}">
          <svg class="w-5 h-5" fill="${isFav ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="${STAR_PATH}"/></svg>
        </span>
      </button>`;
  }).join('') + (list.length > shown.length ? `<p class="sm:col-span-2 text-xs text-zinc-400">${esc(t('nMore', { n: list.length - shown.length }))}</p>` : '')
    + (list.length === 0 ? `<p class="sm:col-span-2 text-sm text-zinc-400">${esc(t('noCinemasMatch'))}</p>` : '');

  document.getElementById('modalFavSummary').textContent = t('nFavourites', { n: favoriteTheaterIds.size });
}

// In the cinemas dialog and in the "Mijn bioscopen" menu.
function renderPassButtons() {
  document.querySelectorAll('.pass-btn').forEach(btn => {
    const active = btn.dataset.pass === state.pass;
    btn.setAttribute('aria-pressed', String(active));
    btn.className = `pass-btn px-3 py-1.5 rounded-lg border text-xs font-semibold whitespace-nowrap transition ${active ? 'bg-amber-500 border-amber-400 text-zinc-950' : 'bg-cinema-950 border-cinema-700 text-zinc-300 hover:border-zinc-500 hover:text-white'}`;
  });
}

function setPass(pass) {
  state.pass = PASSES[pass] ? pass : '';
  if (state.pass) safeStorage.setItem(STORAGE_KEY_PASS, state.pass);
  else safeStorage.removeItem(STORAGE_KEY_PASS);
}

// The format menu lists only formats that have screenings in this week's schedule.
function renderAgeChips() {
  document.querySelectorAll('#kidsAges .age-chip').forEach(btn => {
    const age = btn.dataset.age;
    btn.textContent = age ? kidsAgeRange(age) : t('kidsAgeAll');
    btn.title = t('kidsAgeTitle', { k: age === 'AL' ? 'AL' : age ? `AL–${age}` : '' });
  });
}

// The same for genres. As in tools/build_web_data.py (KINDS).
const GENRE_CHOICES = ['action', 'comedy', 'romance', 'drama', 'scifi', 'thriller', 'horror', 'animation', 'documentary', 'music'];
function renderGenreOptions() {
  const found = new Set(Object.values(filmMeta).flatMap(f => (f && Array.isArray(f.kinds)) ? f.kinds : []));
  state.genres = state.genres.filter(g => found.has(g));
  document.getElementById('genreChips').innerHTML = GENRE_CHOICES.filter(g => found.has(g))
    .map(g => `<button type="button" class="genre-chip" data-action="toggleGenre" data-genre="${g}" aria-pressed="false">${esc(t('genre_' + g))}</button>`).join('');
}

function renderFormatOptions() {
  renderGenreOptions();
  const found = new Set(knownFormats);
  const known = FORMAT_ORDER.filter(f => found.has(f));
  const rest = [...found].filter(f => !FORMAT_ORDER.includes(f)).sort();
  const specials = SPECIALS.filter(f => knownSpecials.includes(f));
  if (state.format && !found.has(state.format) && !specials.includes(state.format) && !(state.format === '*' && specials.length)) state.format = '';
  const special = specials.length ? [`<optgroup label="${esc(t('specialGroup'))}">`,
    `<option value="*">${esc(t('specialAll'))}</option>`,
    ...specials.map(f => `<option value="${f}">${esc(t('special_' + f))}</option>`), '</optgroup>'] : [];
  document.getElementById('formatSelect').innerHTML = [`<option value="">${esc(t('formatAll'))}</option>`]
    .concat([...known, ...rest].map(f => `<option value="${esc(f)}">${esc(f)}</option>`), special).join('');
}

function clearAllTheaters() {
  favoriteTheaterIds.clear();
  saveFavorites();
  renderTheaterModalList();
  render();
  showToast(t('clearedFavs'));
}

// =========================================================================
// FAVOURITES TIP
// =========================================================================
const STORAGE_KEY_FAVTIP = 'bioscoopradar_favtip_v1';

// The tip sits among the results, after the first few, so showtimes come first. The list is drawn
// anew at every change, which takes the tip out of the page: this keeps hold of it.
const favTipBox = document.getElementById('favTip');
function updateFavTip() {
  const wanted = !!state.location && !FOCUS_CINEMA && favoriteTheaterIds.size === 0
    && safeStorage.getItem(STORAGE_KEY_FAVTIP) !== 'hidden';
  const results = wanted ? document.querySelectorAll('#contentContainer > article, #contentContainer > [data-result]') : [];
  favTipBox.remove();
  if (!results.length) return;
  const after = effectiveView() === 'now' ? 3 : 1;
  results[Math.min(after, results.length) - 1].after(favTipBox);
  // Its text may have missed a language switch while it was out of the page.
  favTipBox.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
  favTipBox.querySelector('[data-i18n-aria]').setAttribute('aria-label', t('close'));
  favTipBox.classList.remove('hidden');
}

function dismissFavTip() {
  safeStorage.setItem(STORAGE_KEY_FAVTIP, 'hidden');
  updateFavTip();
}

// =========================================================================
// SAVED FILMS
// =========================================================================
// Films to see one day, kept in this browser only: [{ id, title }], newest first. The title is kept
// too, for when the film is on nowhere and so not in the data. A star is for a cinema, a bookmark
// for a film.
const MAX_SAVED = 200;
let savedFilms = [];
let filmRedirects = null;     // old film id -> new one, asked for only when a saved film is missing

function loadSavedFilms() {
  try {
    const list = JSON.parse(safeStorage.getItem(STORAGE_KEY_SAVED) || '[]');
    savedFilms = (Array.isArray(list) ? list : []).filter(f => f && typeof f.id === 'string' && typeof f.title === 'string').slice(0, MAX_SAVED);
  } catch (e) { savedFilms = []; }
}
function storeSavedFilms() { safeStorage.setItem(STORAGE_KEY_SAVED, JSON.stringify(savedFilms)); }
function isSaved(id) { return savedFilms.some(f => f.id === id); }

const BOOKMARK_PATH = 'M5 5a2 2 0 012-2h10a2 2 0 012 2v16l-7-3.5L5 21V5z';
function saveButton(film, labelled = false, extraClass = '') {
  const on = isSaved(film.id);
  const name = esc(t(on ? 'unsaveFilm' : 'saveFilm', { title: film.title }));
  const cls = labelled
    ? `save-btn inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold ${on ? 'text-amber-300 bg-amber-500/15 border-amber-400/50' : 'text-zinc-300 bg-cinema-950/60 border-cinema-700 hover:border-zinc-500 hover:text-white'}`
    : `icon-btn shrink-0 p-2 rounded-lg hover:bg-cinema-800 ${on ? 'text-amber-400' : 'text-zinc-400 hover:text-white'}`;
  return `<button data-action="toggleSaved" data-id="${esc(film.id)}" data-title="${esc(film.title)}" data-extra="${esc(extraClass)}"${labelled ? ' data-labelled' : ''} class="${cls} transition ${extraClass}" aria-pressed="${on}" aria-label="${name}" title="${name}"><svg class="w-4 h-4" fill="${on ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="${BOOKMARK_PATH}"/></svg>${labelled ? `<span>${esc(t(on ? 'saved' : 'save'))}</span>` : ''}</button>`;
}

function toggleSaved(el) {
  const film = { id: el.dataset.id, title: el.dataset.title };
  const on = !isSaved(film.id);
  savedFilms = on ? [film, ...savedFilms].slice(0, MAX_SAVED) : savedFilms.filter(f => f.id !== film.id);
  storeSavedFilms();
  const inList = !!el.closest('#savedList');
  const was = el.getBoundingClientRect().top;
  // Only this film's buttons change, so the list isn't drawn again under the visitor's finger.
  let pressed = el;
  document.querySelectorAll('[data-action="toggleSaved"]').forEach(btn => {
    if (btn.dataset.id !== film.id) return;
    const holder = document.createElement('template');
    holder.innerHTML = saveButton(film, 'labelled' in btn.dataset, btn.dataset.extra);
    if (btn === el) pressed = holder.content.firstElementChild;
    btn.replaceWith(holder.content);
  });
  renderSavedFilms();
  if (inList) {
    (document.querySelector('#savedList button') || document.getElementById('filtersBtn')).focus({ preventScroll: true });
  } else {
    pressed.focus({ preventScroll: true });
    // The line with saved films appears above the list: what was pressed stays where it was.
    window.scrollBy({ top: pressed.getBoundingClientRect().top - was, behavior: 'instant' });
  }
  if (on) countUse('film-bewaard');
  showToast(t(on ? 'savedToast' : 'unsavedToast', { title: film.title }));
}

// A film whose page moved (two copies became one) is saved under its new id from then on.
async function followRedirects() {
  if (filmRedirects || !scheduleDays.length || !savedFilms.some(f => !filmMeta[f.id])) return;
  filmRedirects = {};
  try {
    const res = await fetch(`${BASE}data/film_redirects.json`);
    if (res.ok) filmRedirects = await res.json();
  } catch (e) { return; }
  const seen = new Set();
  const moved = savedFilms.map(f => {
    let id = f.id;
    for (let i = 0; i < 5 && !filmMeta[id] && typeof filmRedirects[id] === 'string'; i++) id = filmRedirects[id];
    return filmMeta[id] ? { id, title: filmMeta[id].title || f.title } : f;
  }).filter(f => !seen.has(f.id) && seen.add(f.id));
  if (JSON.stringify(moved) !== JSON.stringify(savedFilms)) { savedFilms = moved; storeSavedFilms(); renderSavedFilms(); }
}

// What is left of a film's week, whatever filters are on: near the visitor, or else the nearest.
function savedOutlook(id) {
  const movie = movies.find(m => m.id === id);
  const from = Date.now() - STARTED_GRACE_MS;
  const shows = (movie ? movie.showtimes : []).map(s => ({ at: startMs(s.day, s.time), slot: s, cinema: getCinema(s.cinemaId) }))
    .filter(s => s.cinema && s.at >= from).sort((a, b) => a.at - b.at);
  if (!shows.length) return { rank: 3 };
  if (!state.location) return { rank: 2, places: new Set(shows.map(s => s.cinema.id)).size };
  const near = shows.filter(s => isInRange(s.cinema.id));
  if (near.length) return { rank: 0, next: near[0], more: near.length - 1 };
  const km = s => distanceTo(s.cinema.id) ?? Infinity;
  return { rank: 1, next: shows.reduce((best, s) => km(s) < km(best) ? s : best) };
}

function renderSavedFilms() {
  const box = document.getElementById('savedFilms');
  const wanted = savedFilms.length > 0 && !FOCUS_FILM && !FOCUS_CINEMA;
  box.classList.toggle('hidden', !wanted);
  if (!wanted) { box.open = false; return; }
  followRedirects();
  // Only when every day is in can the page say where a film plays; until then just how many there are.
  const ready = allDaysLoaded();
  const items = savedFilms.map(f => ({ film: f, ...(ready ? savedOutlook(f.id) : { rank: 0 }) }))
    .sort((a, b) => a.rank - b.rank || (a.next && b.next ? a.next.at - b.next.at : 0));
  const nNear = ready && state.location ? items.filter(i => i.rank === 0).length : 0;
  document.getElementById('savedSummary').innerHTML = esc(t('savedFilms', { n: savedFilms.length }))
    + (nNear ? ` · <span class="text-amber-300">${esc(t('savedNear', { n: nNear }))}</span>` : '');
  const when = ({ slot }) => `${(DATE_OPTIONS.find(o => o.iso === slot.day) || {}).label || slot.day} ${slot.time}`;
  document.getElementById('savedList').innerHTML = items.map(({ film, rank, next, more, places }) => {
    const meta = filmMeta[film.id];
    const title = (meta && meta.title) || film.title;
    const page = meta ? filmPageHref(film) : '';
    const text = !ready ? ''
      : rank === 0 ? `<span class="font-bold text-amber-300 tabular-nums">${esc(when(next))}</span> · <span class="text-zinc-200">${esc(next.cinema.name)}</span> · ${formatKm(distanceTo(next.cinema.id))}${more ? ` · ${esc(t('savedMore', { n: more }))}` : ''}`
      : rank === 1 ? esc(t('savedFar', { ...rangeText(), cinema: next.cinema.name, where: [next.cinema.city, formatKm(distanceTo(next.cinema.id))].filter(Boolean).join(', '), when: when(next) }))
      : esc(rank === 2 ? t('savedPlaces', { n: places }) : t('savedNone'));
    return `
      <div data-saved="${esc(film.id)}" class="flex items-center gap-3 py-2.5 border-t border-cinema-800">
        ${posterHtml({ ...film, title }, 'row')}
        <div class="min-w-0 flex-1">
          <p class="text-sm font-bold text-white">${page ? `<a href="${esc(page)}" class="tap-text hover:text-amber-400 transition">${esc(title)}</a>` : esc(title)}</p>
          <p class="text-xs text-zinc-400 mt-0.5">${text}</p>
        </div>
        ${saveButton({ id: film.id, title })}
      </div>`;
  }).join('');
}

// Back from a film's page with the back button: the browser may show this page as it was left.
window.addEventListener('pageshow', e => { if (e.persisted) { loadSavedFilms(); render(true); } });

// =========================================================================
// SHARING A SCREENING AND ADDING IT TO A CALENDAR
// =========================================================================
// A shared link opens the film's page with the screening on top:
//   /film/<film>/?bioscoop=<cinema>&dag=<yyyy-mm-dd>&tijd=<hh:mm>
let showing = null;          // what the share panel shows: { movie, cinema, day, slots, time }
let sharedParams = null;     // the screening a shared link points to, on a film page

function slotsFor(movie, cinemaId, day) {
  const seen = new Map();
  for (const s of movie.showtimes) {
    if (s.cinemaId !== cinemaId || s.day !== day) continue;
    if (!seen.has(s.time)) seen.set(s.time, s);
  }
  return [...seen.values()].sort((a, b) => a.time.localeCompare(b.time));
}

function dayLong(iso) {
  const opt = DATE_OPTIONS.find(o => o.iso === iso);
  if (opt && opt.fullLabel) return opt.fullLabel;
  return new Date(`${iso}T12:00:00`).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' });
}

function showingUrl(movie, cinema, day, time) {
  const url = new URL(`${BASE}film/${movie.id}/`, location.href);
  url.search = `?bioscoop=${encodeURIComponent(cinema.id)}&dag=${encodeURIComponent(day)}&tijd=${encodeURIComponent(time).replace('%3A', ':')}`;
  return url.toString();
}

function ticketHref(slot, cinema) {
  return slot && slot.url && safeUrl(slot.url) !== '#' ? safeUrl(slot.url) : cinemaLink(cinema);
}

function openShowing(el) {
  const movie = movies.find(m => m.id === el.dataset.film);
  const cinema = getCinema(el.dataset.cinema);
  if (!movie || !cinema) return;
  const day = el.dataset.day;
  const slots = slotsFor(movie, cinema.id, day);
  if (!slots.length) return;
  // From a card: the next screening that hasn't started yet, else the first.
  let time = el.dataset.time;
  if (!slots.some(s => s.time === time)) {
    const now = Date.now();
    time = (slots.find(s => startMs(day, s.time) > now - STARTED_GRACE_MS) || slots[0]).time;
  }
  showing = { movie, cinema, day, slots, time, opener: el };
  renderShowing();
  document.getElementById('showingModal').classList.remove('hidden');
  document.body.classList.add('overflow-hidden');
  document.querySelector('#showingBody [data-action="shareShowing"]').focus();
}

function closeShowing() {
  if (!showing) return;
  const opener = showing.opener;
  showing = null;
  document.getElementById('showingModal').classList.add('hidden');
  if (!filterSheetOpen) document.body.classList.remove('overflow-hidden');
  if (opener && document.contains(opener)) opener.focus({ preventScroll: true });
}

function pickShowingTime(el) {
  if (!showing) return;
  showing.time = el.dataset.time;
  renderShowing();
  const again = document.querySelector(`#showingBody [data-action="pickShowingTime"][data-time="${CSS.escape(showing.time)}"]`);
  if (again) again.focus();
}

function actionButtons(slot, cinema, primaryShare, movie = null) {
  const base = 'inline-flex items-center justify-center gap-1.5 px-2 py-3 rounded-xl text-sm font-bold whitespace-nowrap transition [&>svg]:shrink-0 max-[379px]:[&>svg]:hidden';
  const quiet = `${base} bg-cinema-950 hover:bg-cinema-800 border border-cinema-700 hover:border-amber-400 text-zinc-100`;
  const loud = `${base} bg-amber-500 hover:bg-amber-400 text-zinc-950`;
  const calIcon = '<svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path stroke-linecap="round" d="M3 10h18M8 3v4m8-4v4"/></svg>';
  const hasTicket = !!slot.url && safeUrl(slot.url) !== '#';
  return `
    <button data-action="shareShowing" class="${primaryShare ? loud : quiet}">${SHARE_ICON}<span>${esc(t('share'))}</span></button>
    <button data-action="calendarShowing" class="${quiet}">${calIcon}<span>${esc(t('addToCalendar'))}</span></button>
    <a href="${ticketHref(slot, cinema)}" target="_blank" rel="noopener"${goAttr(hasTicket, cinema, movie)} class="${primaryShare ? quiet : loud}">${esc(t(hasTicket ? 'tickets' : 'website'))}</a>`;
}

function renderShowing() {
  const { movie, cinema, day, slots, time } = showing;
  const slot = slots.find(s => s.time === time) || slots[0];
  const marks = [versionName(slot.version), ...formatsOf(slot), ...specialsOf(slot).map(f => t('special_' + f)), hasEnglishSubs(slot) ? t('enSubsTitle') : ''].filter(Boolean).join(' · ');
  const timeChips = slots.length > 1 ? `
    <div class="mt-4">
      <p class="text-xs font-semibold text-zinc-400 mb-1.5">${esc(t('pickTime'))}</p>
      <div class="flex flex-wrap gap-2">${slots.map(s => {
        const on = s.time === slot.time;
        return `<button data-action="pickShowingTime" data-time="${esc(s.time)}" aria-pressed="${on}" class="px-3 py-1.5 rounded-lg border text-sm font-semibold tabular-nums transition ${on ? 'bg-amber-500 border-amber-400 text-zinc-950' : 'bg-cinema-950 border-cinema-700 text-amber-300 hover:border-amber-400'}">${esc(s.time)}</button>`;
      }).join('')}</div>
    </div>` : '';
  document.getElementById('showingBody').innerHTML = `
    <div class="flex items-start gap-3">
      ${posterHtml(movie, 'row')}
      <div class="min-w-0 flex-1">
        <h2 id="showingTitle" class="text-lg font-bold text-white leading-tight">${esc(movie.title)}</h2>
        <p class="text-sm text-zinc-300 mt-1"><span class="first-letter:uppercase inline-block">${esc(dayLong(day))}</span> · <span class="font-bold text-amber-300 tabular-nums">${esc(slot.time)}</span>${marks ? ` <span class="text-xs font-bold text-zinc-400">${esc(marks)}</span>` : ''}</p>
        <p class="text-sm text-zinc-400">${esc(cinema.name)}${cinema.city && !cinema.name.includes(cinema.city) ? `, ${esc(cinema.city)}` : ''}</p>
      </div>
      <button data-action="closeShowing" class="-mr-2 -mt-1 p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-cinema-800" aria-label="${esc(t('close'))}">
        <svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/></svg>
      </button>
    </div>
    ${timeChips}
    <div class="grid grid-cols-3 gap-2 mt-5">${actionButtons(slot, cinema, true, movie)}</div>`;
}

function currentShowing() {
  if (showing) return showing;
  if (sharedParams && sharedParams.found) return sharedParams.found;
  return null;
}

async function shareShowing() {
  const sh = currentShowing();
  if (!sh) return;
  const url = showingUrl(sh.movie, sh.cinema, sh.day, sh.time);
  const day = dayLong(sh.day);
  const text = t('shareText', { title: sh.movie.title, day: day.charAt(0).toUpperCase() + day.slice(1), time: sh.time, cinema: sh.cinema.name });
  if (navigator.share) {
    try { await navigator.share({ title: sh.movie.title, text, url }); countUse('delen'); } catch (e) { /* cancelled */ }
    return;
  }
  try {
    await navigator.clipboard.writeText(`${text} ${url}`);
    countUse('delen');
    showToast(t('linkCopied'));
  } catch (e) {
    window.prompt(t('share'), url);
  }
}

// ---- iCalendar (.ics), made in the browser: nothing is sent anywhere.
const ICS_TZ = [
  'BEGIN:VTIMEZONE', 'TZID:Europe/Amsterdam',
  'BEGIN:DAYLIGHT', 'TZOFFSETFROM:+0100', 'TZOFFSETTO:+0200', 'TZNAME:CEST', 'DTSTART:19700329T020000', 'RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU', 'END:DAYLIGHT',
  'BEGIN:STANDARD', 'TZOFFSETFROM:+0200', 'TZOFFSETTO:+0100', 'TZNAME:CET', 'DTSTART:19701025T030000', 'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU', 'END:STANDARD',
  'END:VTIMEZONE',
];

function icsText(value) {
  return String(value).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');
}

// Lines longer than 75 bytes continue on the next line after a space (RFC 5545), never inside a character.
function icsFold(line) {
  const enc = new TextEncoder();
  const out = [];
  let cur = '';
  let bytes = 0;
  for (const ch of line) {
    const n = enc.encode(ch).length;
    if (bytes + n > (out.length ? 74 : 75)) { out.push(cur); cur = ''; bytes = 0; }
    cur += ch;
    bytes += n;
  }
  out.push(cur);
  return out.join('\r\n ');
}

// Local wall-clock time in Amsterdam, as YYYYMMDDTHHMMSS, minutes after day + time.
function icsLocal(day, time, plusMinutes = 0) {
  const [y, m, d] = day.split('-').map(Number);
  const [h, mi] = time.split(':').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d, h, mi) + plusMinutes * 60000);
  const pad = n => String(n).padStart(2, '0');
  return `${dt.getUTCFullYear()}${pad(dt.getUTCMonth() + 1)}${pad(dt.getUTCDate())}T${pad(dt.getUTCHours())}${pad(dt.getUTCMinutes())}00`;
}

function buildIcs(sh) {
  const slot = sh.slots.find(s => s.time === sh.time) || sh.slots[0];
  const minutes = (sh.movie.duration || 120) + 15;   // ads and trailers first
  const where = [sh.cinema.name, sh.cinema.address, sh.cinema.city].filter(Boolean).join(', ');
  const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
  const url = showingUrl(sh.movie, sh.cinema, sh.day, sh.time);
  const lines = [
    'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Bioscoopradar//NL', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH',
    ...ICS_TZ,
    'BEGIN:VEVENT',
    `UID:${sh.movie.id}-${sh.cinema.id}-${sh.day}-${sh.time.replace(':', '')}@bioscoopradar.nl`,
    `DTSTAMP:${stamp}`,
    `DTSTART;TZID=Europe/Amsterdam:${icsLocal(sh.day, sh.time)}`,
    `DTEND;TZID=Europe/Amsterdam:${icsLocal(sh.day, sh.time, minutes)}`,
    `SUMMARY:${icsText(`${sh.movie.title} (${sh.cinema.name})`)}`,
    `LOCATION:${icsText(where)}`,
    `DESCRIPTION:${icsText(`${t('calendarTickets')}: ${ticketHref(slot, sh.cinema)}\n${t('calendarVia')}`)}`,
    `URL:${icsText(url)}`,
    'END:VEVENT', 'END:VCALENDAR',
  ];
  return lines.map(icsFold).join('\r\n') + '\r\n';
}

function calendarShowing() {
  const sh = currentShowing();
  if (!sh) return;
  const blob = new Blob([buildIcs(sh)], { type: 'text/calendar;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${sh.movie.id}-${sh.day}-${sh.time.replace(':', '')}.ics`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
  countUse('agenda');
}

// ---- The card on top of a film page opened from a shared link.
function readSharedParams() {
  if (!FOCUS_FILM) return;
  const params = new URLSearchParams(location.search);
  const cinemaId = params.get('bioscoop');
  const day = params.get('dag');
  const time = params.get('tijd');
  if (!cinemaId || !/^\d{4}-\d{2}-\d{2}$/.test(day || '') || !/^\d{2}:\d{2}$/.test(time || '')) return;
  sharedParams = { cinemaId: aliasToCinemaId.get(cinemaId) || cinemaId, day, time, found: null };
  countUse('gedeelde-link');
  if (DATE_OPTIONS.some(o => o.iso === day)) { state.date = day; renderDateButtons(); }
}

function renderSharedShowing() {
  const box = document.getElementById('sharedShowing');
  if (!sharedParams) { box.classList.add('hidden'); return; }
  const movie = movies.find(m => m.id === FOCUS_FILM);
  const cinema = getCinema(sharedParams.cinemaId);
  const slots = movie && cinema ? slotsFor(movie, cinema.id, sharedParams.day) : [];
  const slot = slots.find(s => s.time === sharedParams.time);
  box.classList.remove('hidden');
  if (!slot || startMs(sharedParams.day, slot.time) < Date.now() - STARTED_GRACE_MS) {
    sharedParams.found = null;
    box.innerHTML = `<p class="px-4 py-3 rounded-xl bg-cinema-900 border border-cinema-800 text-sm text-zinc-300">${esc(t('sharedGone'))}</p>`;
    return;
  }
  sharedParams.found = { movie, cinema, day: sharedParams.day, slots, time: slot.time };
  const km = distanceTo(cinema.id);
  const marks = [versionName(slot.version), ...formatsOf(slot), ...specialsOf(slot).map(f => t('special_' + f)), hasEnglishSubs(slot) ? t('enSubsTitle') : ''].filter(Boolean).join(' · ');
  box.innerHTML = `
    <section class="p-4 sm:p-5 rounded-2xl bg-gradient-to-br from-amber-500/15 via-cinema-900 to-cinema-900 border border-amber-500/30 shadow-lg" aria-labelledby="sharedTitle">
      <p class="text-xs font-bold uppercase tracking-wider text-amber-300/90 mb-2">${esc(t('sharedShowing'))}</p>
      <div class="flex items-start gap-3 sm:gap-4">
        ${posterHtml(movie, 'row')}
        <div class="min-w-0 flex-1">
          <h2 id="sharedTitle" class="text-lg sm:text-xl font-extrabold text-white leading-tight">${esc(movie.title)}</h2>
          <p class="text-sm text-zinc-200 mt-1"><span class="first-letter:uppercase inline-block">${esc(dayLong(sharedParams.day))}</span> · <span class="font-bold text-amber-300 tabular-nums">${esc(slot.time)}</span>${marks ? ` <span class="text-xs font-bold text-zinc-400">${esc(marks)}</span>` : ''}</p>
          <p class="text-sm text-zinc-400">${esc([cinema.name, cinema.address, cinema.city].filter(Boolean).join(', '))}${km != null ? ` · <span class="text-amber-300/90 font-semibold">${formatKm(km)}</span>` : ''}</p>
        </div>
      </div>
      <div class="grid grid-cols-3 gap-2 mt-4 sm:max-w-md">${actionButtons(slot, cinema, false, movie)}</div>
    </section>`;
}

// =========================================================================
// INIT
// =========================================================================
async function applyUrlParams() {
  const params = new URLSearchParams(location.search);
  const km = params.get('km');
  if (km) state.radiusKm = (km === 'alleen' ? TOWN_ONLY : validRadius(km)) ?? state.radiusKm;
  const place = params.get('plaats');
  const city = place && CITIES.find(c => c[0].toLowerCase() === place.toLowerCase());
  if (city && (!state.location || state.location.label !== city[0])) {
    state.location = { label: city[0], lat: city[1], lon: city[2], source: 'city' };
    distanceCache = new Map();
  } else if (place && !city && (!state.location || state.location.label !== place)) {
    try {
      const loc = await geocodeText(place);
      if (loc) { state.location = loc; distanceCache = new Map(); }
    } catch (e) { /* ignore */ }
  }
}

// One count per page view: the page's path only (no ?plaats=…), the website the visitor came from
// (its address only), the page title and the screen size. No cookies, nothing stored in the browser.
// Only on bioscoopradar.nl itself, and never for automated browsers (our own tests).
// Not counted: the privacy page links to #toggle-goatcounter, which stops counting this browser (and
// starts it again); the site owner uses it too. Same switch and storage key as GoatCounter's own script.
function storedSkip() {
  try { return localStorage.getItem('skipgc') === 't'; } catch (e) { return false; }
}
function ownerSwitch() {
  if (location.hash !== '#toggle-goatcounter') return false;
  try {
    const wasOff = storedSkip();
    if (wasOff) localStorage.removeItem('skipgc'); else localStorage.setItem('skipgc', 't');
    history.replaceState(null, '', location.pathname + location.search);
    alert(t(wasOff ? 'countingBackOn' : 'countingOff'));
  } catch (e) { /* no storage */ }
  return true;   // the switching visit itself is never counted
}
window.addEventListener('hashchange', ownerSwitch);

// Our other domains (tools/redirect_site.py) send their visitors here with ?via=<that domain> and
// &van=<the website they came from, its name only>. Taken out of the address at once; the visit
// is counted with that website as its referrer and the domain as a GoatCounter campaign.
const OTHER_DOMAINS = ['bioscooptijden.nl', 'filmtijden.nl'];
let handoff = null;
function takeHandoff() {
  const params = new URLSearchParams(location.search);
  if (!params.has('via')) return;
  const via = params.get('via');
  const from = (params.get('van') || '').toLowerCase();
  params.delete('via');
  params.delete('van');
  const qs = params.toString();
  history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
  if (!OTHER_DOMAINS.includes(via)) return;
  const site = /^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(from) && from.replace(/^www\./, '') !== 'bioscoopradar.nl' ? from : '';
  handoff = { via, from: site };
}

function countingOn() {
  return !!CONFIG.statsUrl && location.hostname === 'bioscoopradar.nl' && !navigator.webdriver;
}

function sendCount(params) {
  params.set('rnd', Math.random().toString(36).slice(2));
  const hit = `${CONFIG.statsUrl}?${params}`;
  try {
    if (!(navigator.sendBeacon && navigator.sendBeacon(hit))) fetch(hit, { method: 'POST', mode: 'no-cors', keepalive: true }).catch(() => {});
  } catch (e) { /* counting must never break the page */ }
}

function countVisit() {
  if (!countingOn() || ownerSwitch() || storedSkip()) return;
  const params = new URLSearchParams({
    p: location.pathname,
    t: document.title,
    s: [screen.width, screen.height, window.devicePixelRatio || 1].join(','),
  });
  if (handoff) {
    if (handoff.from) params.set('r', `https://${handoff.from}/`);
    params.set('q', `?utm_campaign=${handoff.via}`);
  } else {
    try {
      const ref = document.referrer && new URL(document.referrer);
      if (ref && ref.origin !== location.origin) params.set('r', ref.origin + '/');
    } catch (e) { /* no or odd referrer */ }
  }
  sendCount(params);
}

// A click on a link to a cinema's ticket page or website (marked by goAttr) is counted as a
// GoatCounter event, "kaartjes/<cinema>/<film>", titled with the film and cinema names: how many
// visitors each cinema gets from here. The same cookie-free request as a page view, with no referrer
// or screen size. A middle click (new tab) counts too.
function countClick(e) {
  if (e.type === 'auxclick' && e.button !== 1) return;
  const link = e.target.closest && e.target.closest('a[data-go]');
  if (!link || !countingOn() || storedSkip()) return;
  const name = link.dataset.go;
  const [, cinemaId, movieId] = name.split('/');
  const cinema = getCinema(cinemaId);
  const movie = movieId && movies.find(m => m.id === movieId);
  const title = [movie && movie.title, cinema && cinema.name].filter(Boolean).join(' · ') || name;
  sendCount(new URLSearchParams({ p: name, t: title, e: 'true' }));
}
document.addEventListener('click', countClick, true);
document.addEventListener('auxclick', countClick, true);

// Which features get used, as events "gebruik/<what>": only that it happened, never which film, cinema
// or settings. At most once per page opened. The same cookie-free request as a click on a ticket link.
const USES = {
  'delen': 'Voorstelling gedeeld',
  'agenda': 'In agenda gezet',
  'gedeelde-link': 'Gedeelde link geopend',
  'film-bewaard': 'Film bewaard',
  'favoriet': 'Bioscoop een ster gegeven',
  'beginscherm': 'Geopend vanaf het beginscherm',
  'overzetten': 'Instellingen overzetten geopend',
  'overgezet': 'Instellingen toegevoegd',
};
const usesCounted = new Set();
function countUse(what) {
  if (usesCounted.has(what) || !countingOn() || storedSkip()) return;
  usesCounted.add(what);
  sendCount(new URLSearchParams({ p: `gebruik/${what}`, t: USES[what], e: 'true' }));
}

// Started from the icon on the home screen: the first page then, not those opened from it.
function countHomeScreen() {
  const app = navigator.standalone === true || window.matchMedia('(display-mode: standalone)').matches;
  if (app && !document.referrer.startsWith(location.origin)) countUse('beginscherm');
}

// The poster at its full size (360 px wide), over the page. A native <dialog>: Escape closes it
// and focus goes back to the poster.
function openPoster(id) {
  const movie = movies.find(m => m.id === id);
  const src = movie && posterFile(movie);
  if (!src) return;
  let dialog = document.getElementById('posterDialog');
  if (!dialog) {
    dialog = document.createElement('dialog');
    dialog.id = 'posterDialog';
    dialog.className = 'p-0 bg-transparent border-0 max-w-none overflow-visible backdrop:bg-black/80';
    dialog.addEventListener('click', e => { if (e.target === dialog || e.target.closest('[data-close]')) dialog.close(); });
    document.body.append(dialog);
  }
  dialog.setAttribute('aria-label', movie.title);
  dialog.innerHTML = `
    <figure class="relative">
      <img src="${esc(src)}" alt="${esc(t('enlargePoster', { title: movie.title }))}" width="360" height="540" class="block w-[min(360px,82vw)] max-h-[85vh] h-auto object-contain rounded-xl shadow-2xl ring-1 ring-white/10">
      <figcaption class="mt-3 text-center text-sm font-semibold text-zinc-200">${esc(movie.title)}</figcaption>
      <button data-close autofocus aria-label="${esc(t('close'))}" class="absolute -top-3 -right-3 w-9 h-9 rounded-full bg-cinema-900 border border-cinema-700 text-zinc-200 hover:text-white text-lg leading-none">×</button>
    </figure>`;
  dialog.showModal();
}

// Bioscoopradar never asks to be installed. Chrome on Android can offer it by itself in a bar at
// the bottom of the page; this keeps that bar away. The browser's own menu still has the option.
window.addEventListener('beforeinstallprompt', e => e.preventDefault());

// Favourites, saved films and pass to or from another device: assets/transfer.js, fetched when needed.
// A link with settings has them behind the "#". They leave the address at once, so that they are not
// in the history or in a copied address.
const TRANSFER_MARK = '#overzetten=';
let arrivedTransfer = '';
function takeTransfer() {
  if (!location.hash.startsWith(TRANSFER_MARK)) return;
  arrivedTransfer = location.hash.slice(TRANSFER_MARK.length);
  history.replaceState(null, '', location.pathname + location.search);
}

const scripts = new Map();
function loadScript(path) {
  if (!scripts.has(path)) {
    scripts.set(path, new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = BASE + path + APP_VERSION;
      el.onload = resolve;
      el.onerror = () => { scripts.delete(path); el.remove(); reject(new Error(`${path} could not be loaded`)); };
      document.head.append(el);
    }));
  }
  return scripts.get(path);
}

async function openTransfer(code = '') {
  try {
    await Promise.all([loadScript('assets/transfer.js'), code ? null : loadScript('assets/vendor/qrcode.js')]);
  } catch (e) { showToast(t('transferFailed')); return; }
  closeTheaterModal();
  showTransfer(code);
}

// The settings of a link that was opened, once cinemas and films are known.
function openArrivedTransfer() {
  if (!arrivedTransfer) return;
  openTransfer(arrivedTransfer);
  arrivedTransfer = '';
}

async function init() {
  // The week programme under a cinema's times was written when they were collected: hide days gone by.
  const today = toLocalIsoDate(new Date());
  document.querySelectorAll('[data-programme-day]').forEach(el => { if (el.dataset.programmeDay < today) el.remove(); });
  takeHandoff();
  takeTransfer();
  countVisit();
  countHomeScreen();
  applyStaticText();
  loadPersistedState();
  decideOwnStart();
  placeControls();
  foldPlace();
  renderDateButtons();
  document.querySelectorAll('.ui-lang-btn').forEach(btn => btn.addEventListener('click', () => setUiLang(btn.dataset.uiLang)));
  initLocationInput();

  initSearch();
  document.getElementById('theaterSearchInput').addEventListener('input', renderTheaterModalList);
  document.getElementById('modalInRangeOnly').addEventListener('change', renderTheaterModalList);
  document.querySelectorAll('.lang-btn').forEach(btn => btn.addEventListener('click', () => { state.language = btn.dataset.lang; render(); }));
  document.querySelectorAll('.view-btn').forEach(btn => btn.addEventListener('click', () => {
    state.view = btn.dataset.view;
    safeStorage.setItem(STORAGE_KEY_VIEW, state.view);
    // By start time needs a place: ask for it, and show that list once there is one.
    askedByTime = state.view === 'now' && !placeSettled();
    if (askedByTime) { render(); focusLocationInput(); return; }
    withTransition(render);
  }));
  renderCityChips();
  setInterval(tickTimeline, 30 * 1000);
  document.addEventListener('visibilitychange', tickTimeline);
  document.getElementById('sortSelect').addEventListener('change', e => { state.sortBy = e.target.value; render(); });
  document.getElementById('formatSelect').addEventListener('change', e => { state.format = e.target.value; render(); });
  document.querySelectorAll('#kidsAges .age-chip').forEach(btn => btn.addEventListener('click', () => setKidsAge(btn.dataset.age)));
  document.querySelectorAll('.part-btn').forEach(btn => btn.addEventListener('click', () => { state.daypart = btn.dataset.part; render(); }));
  document.querySelectorAll('.pass-btn').forEach(btn => btn.addEventListener('click', () => {
    setPass(btn.dataset.pass);
    if (!document.getElementById('theaterModal').classList.contains('hidden')) renderTheaterModalList();
    render();
  }));
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (document.querySelector('dialog[open]')) return;   // the dialog closes itself
    if (showing) closeShowing();
    else if (!document.getElementById('theaterModal').classList.contains('hidden')) closeTheaterModal();
    else if (filterSheetOpen) setFilterSheet(false);
    else if (openMenu) setMenu('', true);
    else if (locationOpen && placeSettled()) { toggleLocationPanel(false); document.getElementById('locationChip').focus({ preventScroll: true }); }
  });
  // Turning a phone sideways can make the screen wide enough for the filter bar.
  window.matchMedia(PHONE_QUERY).addEventListener('change', () => { setFilterSheet(false); setMenu(''); placeControls(); updateControlStyles(); });
  document.addEventListener('click', closeMenusOutside);
  document.addEventListener('click', onActionClick);

  try {
    // From six in the evening nearly every children's film has been on: kinderfilms/ then opens on tomorrow.
    if (KIDS_PAGE && new Date().getHours() >= 18 && DATE_OPTIONS[1]) { state.date = DATE_OPTIONS[1].iso; renderDateButtons(); }
    // Everything at once: the registry, the films, and the days this page shows first.
    cinemasLoaded = loadCinemas();
    const films = loadFilms();
    askDayEarly(state.date);
    await Promise.all([cinemasLoaded, films, applyUrlParams()]);
    settleRadius();
    decideOwnStart();   // the address may name a place
    readSharedParams();
    // Few showings have English subtitles: near the visitor, today may well have none.
    const first = FOCUS_FILM || FOCUS_CINEMA ? focusDays() : SUBS_PAGE ? DATE_OPTIONS.map(o => o.iso) : [state.date];
    // A film or cinema page: when it has showings on its first day, the other days can come later.
    const enough = async () => {
      if (first.length < 2 || sharedParams || first[0] !== state.date) return false;
      await loadDay(first[0]);
      return dayLoaded(first[0]) && getFilteredMovies(first[0]).length > 0;
    };
    if (await enough()) first.length = 1;
    await Promise.all(first.map(loadDay));
    if (first.some(d => dayStatus.get(d) === 'failed')) throw new Error('showtimes could not be loaded');
  } catch (e) {
    document.getElementById('loadingState').textContent = t('loadFailed');
    console.error(e);
    return;
  }
  document.getElementById('loadingState').classList.add('hidden');
  document.getElementById('locationInput').value = displayLabel(state.location);
  if (state.location) saveLocation();
  renderAgeChips();
  renderFormatOptions();
  if ((FOCUS_FILM || FOCUS_CINEMA || KIDS_PAGE || SUBS_PAGE) && !(sharedParams && state.date === sharedParams.day)) openOnFirstDayWithShows();
  renderFooter();
  render();
  loadOtherDays();
  openArrivedTransfer();
  // Such a link opened where the site already is: only the part behind the "#" changes.
  window.addEventListener('hashchange', () => { takeTransfer(); openArrivedTransfer(); });
}

// A film or cinema page opens on the first day it has screenings (near the visitor), not on an empty today.
function openOnFirstDayWithShows() {
  if (getFilteredMovies(state.date).length) return;
  const day = DATE_OPTIONS.find(o => getFilteredMovies(o.iso).length);
  if (day) { state.date = day.iso; renderDateButtons(); }
}

// Buttons say what they do with data-action="name" (and data-id where needed) instead of
// inline onclick, which the Content-Security-Policy blocks.
const ACTIONS = {
  clearAllTheaters: () => clearAllTheaters(),
  clearLocation: () => clearLocation(),
  clearSearch: () => clearSearch(),
  closeTheaterModal: () => closeTheaterModal(),
  calendarShowing: () => calendarShowing(),
  closeFilterSheet: () => closeFilters(),
  closeShowing: () => closeShowing(),
  dismissFavTip: () => dismissFavTip(),
  dismissStorageBanner: () => document.getElementById('storageFallbackBanner').classList.add('hidden'),
  focusLocationInput: () => focusLocationInput(),
  openFilterSheet: () => openFilters(),
  openShowing: el => openShowing(el),
  openPoster: el => openPoster(el.dataset.id),
  openTransfer: () => openTransfer(),
  openTheaterModal: () => openTheaterModal(),
  pickShowingTime: el => pickShowingTime(el),
  removeFilter: el => removeFilter(el.dataset.id),
  resetAllFilters: () => resetAllFilters(),
  shareShowing: () => shareShowing(),
  showMoreTimeline: () => showMoreTimeline(),
  showMoreList: () => showMoreList(),
  expandCinemas: el => expandCinemas(el.dataset.id),
  toggleCinemasMenu: () => setMenu(openMenu === 'cinemas' ? '' : 'cinemas'),
  toggleFavFilter: () => toggleFavFilter(),
  toggleFavorite: el => toggleFavorite(el.dataset.id),
  toggleKidsFilter: () => toggleKidsFilter(),
  toggleGenre: el => toggleGenre(el.dataset.genre),
  toggleGenres: () => toggleGenres(),
  toggleTextSize: () => toggleTextSize(),
  toggleSaved: el => toggleSaved(el),
  toggleLocationPanel: () => toggleLocationPanel(),
  toggleSearch: () => toggleSearch(),
  useMyLocation: () => useMyLocation(),
  widenRadius: () => widenRadius(),
  showAllFilms: () => showAllFilms(),
  goToNextOwnDay: () => goToNextOwnDay(),
};

function onActionClick(e) {
  const el = e.target.closest('[data-action]');
  if (!el) return;
  const action = ACTIONS[el.dataset.action];
  if (!action) return;
  e.preventDefault();
  action(el, e);
}

init();
