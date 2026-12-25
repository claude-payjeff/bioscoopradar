"""Small independent cinema sites: trimmed real pages from 19 Dec 2026."""
import json
from datetime import date
from pathlib import Path

from scraper.adapters import indie
from scraper.adapters.indie import (activetickets, amphion, base, cameo, castellum, cinecitta, cpunt, decirkel, demuze, denekamp, depul, despiegel,
                                    deweijer, dieren, dru, eci, filmhuisgouda, forumsittard, fulco, kappen, kattendans, koornbeurs, molenberg,
                                    postkantoor, ruchte, stager,
                                    hetdoek, hofnar, itix, lingefilm, scagon, veur,
                                    meerpaal, melkweg, nieuwekolk, nienoord, oldenzaal, omniversum, oosterbeek, peppered, quatro, rkzbios, roden, texel, ticketunie,
                                    ventilator,
                                    zevenskoop, zwartedoos)
from scraper.common import SourceResult

FIX = Path(__file__).parent / "fixtures" / "indie"
TODAY = date(2026, 12, 19)
WEEK = {f"2026-12-{d}" for d in range(19, 27)}


def page(name):
    return (FIX / name).read_text(encoding="utf-8")


def summary(shows, n=None):
    return [(s.start, s.title, s.version) for s in shows[:n]]


def test_nl_date_and_titles():
    assert base.nl_date("zaterdag 19 december", TODAY) == "2026-12-19"
    assert base.nl_date("Morgen 20 dec", TODAY) == "2026-12-20"
    assert base.nl_date("zaterdag 2 januari", TODAY) == "2027-01-02"
    assert base.nl_date("ZO 24 JAN", TODAY) == "2027-01-24"
    assert base.nl_date("1 november", TODAY) == "2026-11-01"  # recent past stays in this year
    assert base.nl_date("Vandaag", TODAY) == ""
    assert base.tidy_title("Hexed (Nederlands gesproken)") == ("Hexed", "NL", ())
    assert base.tidy_title("Disney&#39;s Hexed NL") == ("Disney's Hexed", "NL", ())
    assert base.tidy_title("Angry Birds Movie 3 <sup>2D NL</sup>") == ("Angry Birds Movie 3", "NL", ())
    assert base.tidy_title("Violent Night 2 (16 jr.)") == ("Violent Night 2", "", ())
    assert base.tidy_title("A Talent For Murder (Avond)") == ("A Talent For Murder", "", ())
    assert base.tidy_title("Avatar 3D") == ("Avatar", "", ("3D",))


def test_quatro_days_and_versions():
    shows = quatro.parse(page("quatro.html"), TODAY)
    assert {s.start[:10] for s in shows} == {"2026-12-19", "2026-12-20", "2026-12-21"}
    assert ("2026-12-20T13:45", "Angry Birds Movie 3", "NL") in summary(shows)
    avengers = [s.start for s in shows if s.title == "Avengers: Doomsday" and s.start.startswith("2026-12-20")]
    assert avengers == ["2026-12-20T15:15", "2026-12-20T20:45"]  # "15:15 · 20:45" on one line
    assert shows[0].poster.startswith("https://www.quatrocinema.nl/wp-content/uploads/")


def test_forum_sittard_films_only_without_session_labels():
    shows = forumsittard.parse(page("forumsittard.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T14:00", "André Rieu - Let It Snow", ""),
                                 ("2026-12-19T20:00", "Toon Hermans - One Man Show 1993", "")]
    assert all("(Avond)" not in s.title and "(Matinee)" not in s.title for s in shows)


def test_filmhuis_gouda_day_from_timestamp_time_from_button():
    shows = filmhuisgouda.parse(page("filmhuisgouda.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T14:30", "Fjord", ""), ("2026-12-19T20:00", "La vie d'une femme", "")]
    assert shows[0].url == "https://kassa.filmhuisgouda.nl/shop/tickets-and-seats.php?showid=24607"
    assert shows[0].film_url.startswith("https://www.filmhuisgouda.nl/films/")


def test_lingefilm():
    shows = lingefilm.parse(page("lingefilm.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T20:00", "Amadeus (4K Restoration)", ""),
                                 ("2026-12-23T14:30", "Disney's Hexed", "NL")]
    assert shows[0].url == "https://tickets.lingefilm.nl/nl-nl/Show/Details/46189" and shows[0].kijkwijzer == "12"


def test_zevenskoop_repeated_tabs_are_deduplicated():
    shows = zevenskoop.parse(page("zevenskoop.html"), TODAY)
    starts = [s.start for s in shows if s.title == "Spinoza"]
    assert len(starts) == len(set(starts)) and "2026-12-19T20:00" in starts


def test_castellum_one_day():
    shows = castellum.parse(page("castellum-2026-12-20.html"), "2026-12-20")
    assert summary(shows, 2) == [("2026-12-20T11:30", "Racing Johnny", ""),
                                 ("2026-12-20T11:30", "Juf Braaksel en Het Meesterbrein", "")]
    assert shows[0].url == "https://castellum.nl/film/racing-johnny"
    # A page that shows another day than asked for (the site fell back) gives nothing.
    assert castellum.parse(page("castellum-2026-12-20.html"), "2026-12-21") == []


def test_nieuwe_kolk_ticket_labels():
    shows = nieuwekolk.parse(page("nieuwekolk.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T15:40", "Disney's Hexed", "NL"),
                                 ("2026-12-19T13:00", "Dikkie Dik 3: Dikkie Dik krijgt bezoek", "")]
    assert shows[0].url.startswith("https://denieuwekolk.nl/bios/agenda/disneys-hexed-nl/bestel/")


def test_roden_films_among_theatre_events():
    shows = roden.parse(page("roden.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-20T14:00", "André Rieu: Christmas Concert - Let it snow", ""),
                                 ("2026-12-23T13:00", "Yugly", ""),
                                 ("2026-12-23T15:30", "Juf Braaksel en het Meesterbrein", "")]
    assert [s.kids for s in shows[:3]] == [False, True, True]
    assert shows[1].url == "https://theaterroden.podiumnederland.nl/mtTicket/performance/10387130"


def test_de_cirkel_film_category_only():
    data = json.loads(page("decirkel.json"))
    shows = decirkel.parse(data, TODAY)
    assert "Astarte Strijkkwartet" not in {s.title for s in shows}
    assert summary(shows, 2) == [("2026-12-20T14:00", "Verhalen uit de Magische tuin", ""),
                                 ("2026-12-20T20:00", "Sense and Sensibility", "")]
    assert shows[0].kids and not shows[1].kids


def test_texel_microdata():
    shows = texel.parse(page("texel.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-19T13:45", "Juf Braaksel en het Meesterbrein", ""),
                                 ("2026-12-19T14:00", "The Cat in the Hat", "NL")]
    assert shows[0].url == "https://tickets.cinematexel.nl/nl-NL/Show/Details/-1381501"
    assert shows[0].film_url.startswith("https://www.cinematexel.nl/films/film/")


def test_de_muze_films_only_and_ticket_links():
    shows = demuze.parse(page("demuze.html"), TODAY)
    titles = {s.title for s in shows}
    assert "Angry Birds 3" in titles and not any("Game Night" in t for t in titles)
    first = [s for s in shows if s.start == "2026-12-21T15:20"]
    assert len(first) == 1 and first[0].url == "https://tickets.demuze.nl/mtTicket/performance/10396312"
    assert first[0].film_url == "https://demuze.nl/programma/angry-birds-3/"


def test_rkz_bios_page_data():
    shows = rkzbios.parse(page("rkzbios.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-19T20:30", "Wild Horse Nine", "OV"),
                                 ("2026-12-21T20:30", "Wild Horse Nine", "OV"),
                                 ("2026-12-28T20:30", "Wildwood", "OV")]
    assert shows[0].url.startswith("https://rkzbios.nl/tickets?movieId=279&movieDateId=497")
    assert shows[0].poster == "https://rkzbiosapi.jimboplatform.nl/media/original_images/wild_horse_nine_poster.jpg"
    assert rkzbios.version_of("Nederlands") == "NL" and rkzbios.version_of("") == ""


def test_meerpaal_films_without_workshops():
    shows = meerpaal.parse(page("meerpaal.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-19T10:30", "Dikkie Dik 3: Dikkie Dik krijgt bezoek", ""),
                                 ("2026-12-19T13:00", "Juf Braaksel en Het Meesterbrein", ""),
                                 ("2026-12-19T15:15", "The Cat in the Hat", "NL")]
    hexed = [s for s in shows if s.title == "Disney's Hexed"][0]
    assert hexed.flags == ("3D",) and hexed.version == "NL" and hexed.kids
    assert not any("Move, Make" in s.title for s in shows)
    assert shows[0].url.startswith("https://apps.ticketmatic.com/widgets/meerpaal/")


def test_wesopa_films_among_theatre():
    events = ticketunie.parse_list(page("wesopa_list.html"), TODAY)
    assert len(events) == 30 and events[0] == {"id": "267365", "title": "Elfie Tromp",
                                               "subtitle": "Aai Poesje Aai Poesje", "start": "2026-12-19T20:30"}
    assert events[-1]["start"] == "2027-02-06T20:30"  # no year in the list: January and February are next year
    film = ticketunie.parse_detail(page("wesopa_film.html"), TODAY)
    kids = ticketunie.parse_detail(page("wesopa_kids.html"), TODAY)
    cabaret = ticketunie.parse_detail(page("wesopa_cabaret.html"), TODAY)
    assert film == {"start": "2026-12-20T15:00", "genre": "Film"}
    assert kids == {"start": "2026-12-20T11:00", "genre": "Familie/jeugd"}
    by_id = {e["id"]: e for e in events}
    cycle = ticketunie.to_show(by_id["277785"], film, ticketunie.WESOPA.ticket_url)
    assert (cycle.title, cycle.start, cycle.version, cycle.kids) == ("The Cycle of Love", "2026-12-20T15:00", "", False)
    assert cycle.url == "https://secure.ticketunie.com/Widgets/408/357/TicketShop/277785/?lang=nl&theme=Wesopa"
    mice = ticketunie.to_show(by_id["278949"], kids, ticketunie.WESOPA.ticket_url)  # a children's film: not "Film", but a country and year
    assert (mice.title, mice.version, mice.kids) == ("Missie Muizenjacht", "NL", True)
    assert ticketunie.to_show(by_id["265123"], cabaret, "") is None
    assert ticketunie.to_show(by_id["251026"], {"start": "", "genre": "Pubquiz"}, "") is None  # "... over heel 2026"
    films = [e["title"] for e in events if ticketunie.is_film(e["subtitle"], "")]
    assert films == ["Missie Muizenjacht (NL versie)", "The Cycle of Love", "Toutes directions", "Disney's Hexed (NL)",
                     "Fausse Note", "Azart: Come make Art", "Laatbloeier", "Queen at Sea", "Wild Horse Nine",
                     "The Cat in the Hat", "The Only Living Pickpocket in New York"]



def test_ticketunie_calypso_genres():
    events = ticketunie.parse_list(page("calypso_list.html"), TODAY)
    assert events[0] == {"id": events[0]["id"], "title": "Laatbloeier", "subtitle": "komedie, drama", "start": "2026-12-21T20:00"}
    film = ticketunie.parse_detail(page("calypso_film.html"), TODAY)
    assert film == {"start": "2026-12-21T20:00", "genre": "Film"}
    show = ticketunie.to_show(events[0], film, ticketunie.CALYPSO.ticket_url)
    assert show.title == "Laatbloeier" and not show.kids and "/408/420/" in show.url and "theme=Calypso" in show.url
    yugly = ticketunie.to_show(events[1], {"start": "2026-12-22T11:00", "genre": "Familiefilm"}, "")
    assert yugly.title == "Yugly" and yugly.kids
    assert ticketunie.to_show(events[11], {"start": "", "genre": "Muziektheater"}, "") is None


def test_omniversum_api():
    payload = json.loads(page("omniversum_day.json"))
    shows = omniversum.parse(payload)
    assert [(s.start, s.title) for s in shows][:2] == [(payload["items"][0]["start"][:16], payload["items"][0]["title"].strip()),
                                                        (payload["items"][1]["start"][:16], payload["items"][1]["title"].strip())]
    assert shows[0].url.startswith("https://www.museon-omniversum.nl/agenda/films/") and "?sid=" in shows[0].url
    assert omniversum.parse({"items": [{"agendaItemType": {"id": "Liveevents"}, "start": "2027-01-08T19:00", "title": "Star Party"}]}) == []
    q = omniversum.query("2026-12-21")
    assert q["FilterItems"] == [{"Key": "agendaItemType.id", "Values": ["Films"]}, {"Key": "filterDate", "Values": ["2026-12-21"]}]


def test_despiegel_plt_tiles():
    shows = despiegel.parse(page("despiegel.html"), TODAY)
    assert len(shows) == 30
    assert summary(shows, 2) == [("2026-12-22T20:00", "Minotaur", ""), ("2026-12-23T20:00", "Sense and Sensibility", "")]
    assert shows[0].url == "https://www.plt.nl/programma/minotaur/22-12-2026-20-00"
    assert shows[7].start == "2027-01-02T15:00"  # the year comes from the tile


def test_oosterbeek_products_with_a_category():
    shows = oosterbeek.parse(page("oosterbeek.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-20T20:00", "Wild Horse Nine", ""), ("2026-12-27T14:00", "Missie Muizenjacht", "")]
    assert shows[1].kids and not shows[0].kids
    assert not any(s.title in ("Oudjaarsfeest", "Filmclub Oosterbeek") for s in shows)  # no category: not a film
    assert "Billy Preston, That's the Way God Planned It" in [s.title for s in shows]
    assert shows[0].url == "https://filmhuisoosterbeek.nl/film/wild-horse-nine-zondag/"


def test_nienoord_dates_in_post_text():
    shows = nienoord.parse(json.loads(page("nienoord.json")))
    cycle = [s.start for s in shows if s.title == "The Cycle of Love"]
    assert cycle == ["2027-01-07T20:00", "2027-01-08T20:00", "2027-01-10T14:00", "2027-01-12T14:00"]
    assert [s.kids for s in shows if s.title == "Brammetje Baas"] == [True]
    assert nienoord.screenings("Woensdagmiddag 19 oktober 2022, 14:00 uur") == ["2022-10-19T14:00"]
    assert nienoord.screenings("Zondag 24 januari 2027 \u201cEigenwijs ouder worden\u201d") == []


def test_melkweg_next_data_films():
    shows = melkweg.parse(page("melkweg.html"))
    assert summary(shows, 2) == [("2027-01-21T19:00", "Charlotte Cardin: Midnight, Mon Amour - The Film", ""),
                                 ("2027-01-23T21:15", "Your Name", "")]  # UTC start times, shown in Dutch time
    assert len(shows) == len({s.url for s in shows}) == 10
    assert shows[1].url == "https://www.melkweg.nl/nl/agenda/your-name-2016-23-01-2027"


def test_zwartedoos_films_in_the_filmhuis():
    shows = zwartedoos.parse(page("zwartedoos.html"))
    assert summary(shows, 3) == [("2027-01-04T19:30", "Hundreds of Beavers", ""),
                                 ("2027-01-05T19:30", "Hundreds of Beavers", ""),
                                 ("2027-01-06T19:30", "Spreadsheet Champions", "")]
    titles = {s.title for s in shows}
    assert "The Odyssey" in titles  # sold out: the "| uitverkocht" mark is dropped
    assert "Architecture Film: Life, Assembled (La vie en kit)" in titles  # a lecture-film in the Filmzaal
    assert not titles & {"Supervolcanoes", "Campus Heritage Tour", "Downtown Culture: Soweto Gospel Choir at Muziekgebouw"}
    assert not any("CANCEL" in t for t in titles)
    assert shows[0].url == "https://studiumgenerale-eindhoven.nl/nl/programma/film/hundreds-of-beavers-40699/"


def test_ventilator_films_in_the_cinema_room():
    shows = ventilator.parse(json.loads(page("ventilator.json")))
    assert summary(shows) == [("2026-12-06T19:00", "Devagan", ""),  # Unix times, shown in Dutch time
                              ("2026-12-09T19:00", "Radio Isteria", ""),
                              ("2026-12-11T18:30", "We Are Making A Film About Mark Fisher", ""),
                              ("2026-12-13T15:30", "Minnie's Romance & Danger cinema", ""),
                              ("2026-12-20T19:30", "Cinema Dérive - The suspended step of the stork", "")]
    assert shows[-1].url == "https://amsterdamalternative.nl/agenda/23788"  # a party in the same room is left out


def test_add_shows_window_dedupe_and_versions():
    shows = [base.Show("Hexed", "2026-12-19T14:00", "u1", version="NL"),
             base.Show("Hexed", "2026-12-19T16:00", "u2"),
             base.Show("Hexed", "2026-12-19T16:00", "u2"),
             base.Show("Hexed", "2027-02-01T16:00", "u3"),
             base.Show("Yugly", "2026-12-20T13:00", "u4", kids=True)]
    result = SourceResult("indie")
    assert indie.add_shows("cinema-x", shows, WEEK, result) == 3
    assert [(s.start, s.version) for s in result.screenings[:2]] == [("2026-12-19T14:00", "NL"), ("2026-12-19T16:00", "OV")]
    assert result.films["cinema-x#yugly"]["isKids"] and set(result.cinemas) == {"cinema-x"}


def test_a_failing_site_is_reported_and_the_rest_still_count(monkeypatch):
    class Boom:
        CINEMA_ID = "broken-cinema"

        @staticmethod
        def fetch(http, today):
            raise TimeoutError("slow")

    class Fine:
        CINEMA_ID = "fine-cinema"

        @staticmethod
        def fetch(http, today):
            return [base.Show("Film", f"{sorted(indie.window())[0]}T20:00", "u")]

    monkeypatch.setattr(indie, "SITES", [Boom, Fine])
    result = indie.fetch()
    assert result.failed == {"broken-cinema"} and set(result.cinemas) == {"fine-cinema"}
    assert result.errors == ["broken-cinema: TimeoutError: slow"]


def test_peppered_films_with_order_times():
    shows = peppered.parse(page("peppered_naald.html"), "https://www.westlandtheater.nl", TODAY)
    assert summary(shows, 3) == [("2026-12-20T10:30", "Disney's Hexed", "NL"), ("2026-12-20T11:00", "Dikkie Dik 3", ""),
                                 ("2026-12-20T12:45", "The Cat in the Hat", "NL")]
    assert shows[0].kids and shows[0].kijkwijzer == "6" and shows[1].kijkwijzer == "AL"
    assert shows[0].url == "https://www.westlandtheater.nl/programma/disney-s-hexed-nl-5sbr"
    assert peppered.page_links(page("peppered_naald.html")) == ("p54_page", 2)


def test_peppered_film_genre_when_films_are_not_marked():
    shows = peppered.parse(page("peppered_veluvine.html"), "https://www.veluvinenunspeet.nl", TODAY, films_only=False)
    assert summary(shows) == [("2027-01-05T14:00", "Agatha's Almanac", ""), ("2027-01-07T19:30", "Agatha's Almanac", ""),
                              ("2027-01-08T19:30", "La Vita va Cosi", "")]  # concerts, quiz and children's theatre left out
    assert peppered.parse(page("peppered_veluvine.html"), "https://www.veluvinenunspeet.nl", TODAY) == []


def test_peppered_asks_for_films_in_the_window():
    leest, veluvine = peppered.VENUES[0], peppered.VENUES[-1]
    assert leest.url(TODAY) == ("https://www.deleest.nl/programma?list_type=events&start=2026-12-19&end=2026-12-26"
                                "&production_type=movie")
    assert "production_type" not in veluvine.url(TODAY, {"p54_page": 2}) and veluvine.url(TODAY, {"p54_page": 2}).endswith("p54_page=2")


def test_itix_title_or_subtitle():
    hof = itix.parse(json.loads(page("itix_hof88.json")), "https://www.hof88.nl", title_in_subtitle=True)
    assert summary(hof, 2) == [("2027-01-06T20:15", "500 miles", ""), ("2027-01-08T14:00", "Digger", "")]
    assert hof[0].url == "https://www.hof88.nl/filmhuis/500-miles-morgan-matthews/06-01-2027-20-15"
    assert hof[0].poster == "https://www.hof88.nl/resolve/image/3696/540x540"
    regge = itix.parse(json.loads(page("itix_reggehof.json")), "https://www.reggehof.nl")
    assert len(regge) == 14
    assert summary(regge, 2) == [("2026-12-22T19:30", "The Cycle of Love", ""), ("2026-12-29T19:30", "EPiC: Elvis Presley in Concert", "")]
    assert regge[0].poster == "https://www.reggehof.nl/resolve/image/2357/400x240"


def test_cameo_modals():
    shows = cameo.parse(page("cameo.html"), TODAY)
    assert summary(shows, 2) == [("2026-12-22T15:00", "Laatbloeier", ""), ("2026-12-22T19:30", "Amélie", "")]  # "– 25th anniversary" dropped
    assert shows[0].url == "http://ckc-zoetermeerticketverkoop.weticket.io/laatbloeier-dinsdag-22-december-15-00-uur"
    assert shows[-1].kids and "Familiefilm" in shows[-1].genres


def test_hofnar_feed_and_film_page():
    feed = json.loads(page("hofnar_movies.json"))
    playing = hofnar.films_in_window(feed, TODAY)
    assert playing and all(any("2026-12-19" <= d <= "2026-12-26" for d in f["filters"]["date"]) for f in playing)
    film = next(f for f in feed if f["title"] == "Sense and Sensibility")
    shows = hofnar.parse_film(page("hofnar_film.html"), film, TODAY)
    assert summary(shows) == [("2026-12-21T11:00", "Sense and Sensibility", ""), ("2026-12-28T20:00", "Sense and Sensibility", "")]
    assert shows[0].url.startswith("https://bestellen.hofnar.nl/widgets/hofnar/addtickets") and "event=21779" in shows[0].url


def test_scagon_agenda():
    shows = scagon.parse(page("scagon_film.html"))
    assert summary(shows, 2) == [("2027-01-07T14:00", "La vie d'une femme", ""), ("2027-01-07T20:00", "Queen at Sea", "")]
    assert shows[0].url.startswith("https://tickets.scagondeluxe.nl/nl-NL/Show/Details/")


def test_veur_monthly_film():
    assert summary(veur.parse(page("veur_film.html"))) == [("2027-01-14T20:00", "Wen er maar aan", "")]


def test_eci_cards():
    shows = eci.parse(page("eci_film.html"))
    assert len(shows) == 5
    assert summary(shows, 2) == [("2026-12-20T11:00", "Shall We Dance? (30th Anniversary)", ""), ("2026-12-20T11:15", "Wild Horse Nine", "")]
    assert shows[1].url == "https://ecicultuurfabriek.nl/voorstelling/wild-horse-nine/"


def test_dieren_agenda():
    shows = dieren.parse(page("dieren_agenda.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-20T14:30", "Sense and Sensibility", ""), ("2026-12-22T20:00", "Human Nature", ""),
                                 ("2026-12-27T14:30", "Primavera", "")]
    assert shows[0].kijkwijzer == "9"
    assert shows[4].title == "Yugli" and shows[4].kids
    assert dieren.smart_case("THE CYCLE OF LOVE") == "The Cycle of Love" and dieren.smart_case("Yugli") == "Yugli"


def test_cpunt_hoofddorp_only():
    shows = cpunt.parse(page("cpunt_film.html"), TODAY)
    assert shows and all(s.url.startswith("https://www.cpunt.nl/agenda/filmhuis-hoofddorp-") for s in shows)
    assert summary(shows, 2) == [("2026-12-20T16:00", "Ebenezer: A Christmas Carol", ""), ("2027-01-03T16:00", "Laatbloeier", "")]


def test_hetdoek_reservation_links():
    shows = hetdoek.parse(page("hetdoek.html"), TODAY)
    assert summary(shows, 3) == [("2026-12-23T14:00", "Mission Santa: Yoyo redt Kerst", ""), ("2027-01-07T20:00", "The Cycle Of Love", ""),
                                 ("2027-01-08T20:00", "The Cycle Of Love", "")]
    assert shows[0].kijkwijzer == "6" and shows[0].url == "https://www.hetdoek.nl/index.php?page=reserveren&idn=2598"


def test_amphion_day_page():
    shows = amphion.parse(page("amphion_day.html"))
    assert summary(shows) == [("2026-12-20T10:30", "Dikkie Dik 3: Dikkie Dik krijgt bezoek", ""), ("2026-12-20T10:45", "The Debut", ""),
                              ("2026-12-20T13:00", "Magische Jungle", ""), ("2026-12-20T13:30", "Laatbloeier", "")]
    assert shows[1].url == "https://www.amphion.nl/bestel?sid=23398"
    assert shows[1].film_url == "https://www.amphion.nl/film/the-debut-jesse-eisenberg/20-12-2026-10-45/"
    assert shows[1].poster.startswith("https://www.amphion.nl/site/assets/files/")


def test_amphion_advertisement_for_home_viewing_is_no_film():
    show = ('<section class="show"><a href="/film/x/31-12-2026-00-00/" class="title">{}</a></section>').format
    assert [s.title for s in amphion.parse(show("Bekijk onze films thuis via Picl") + show("Rose"))] == ["Rose"]


def test_oldenzaal_listing_without_year():
    shows = oldenzaal.parse(page("oldenzaal.html"), TODAY)
    assert summary(shows) == [("2026-12-22T20:00", "Youri", ""), ("2026-12-29T20:00", "500 Miles", ""),
                              ("2027-01-05T20:00", "The Cycle of Love", "")]
    assert shows[0].url == "https://www.stadstheaterdebond.nl/bestel/7375?_post_id=9806"
    assert shows[0].film_url == "https://filmhuisoldenzaal.nl/movies/youri/"
    assert shows[0].genres == ["Drama", "Muziek"]


def test_cinecitta_feed():
    feed = json.loads(page("cinecitta.json"))
    shows = cinecitta.make_shows(feed["shows"], feed["movies"])
    assert summary(shows) == [("2026-12-21T11:00", "Tin Castle", "OV"), ("2026-12-21T11:00", "The Diary of a Chambermaid", "OV"),
                              ("2026-12-21T11:00", "Laatbloeier", "NL")]
    assert shows[0].url.startswith("https://admin.pauly.co/external/ticket/")
    assert shows[1].kijkwijzer == "12" and shows[0].kijkwijzer == "AL"
    assert shows[2].url == shows[2].film_url == "https://cinecittatilburg.nl/movies/laatbloeier/"   # not sold online
    assert shows[0].poster.startswith("https://cinecittatilburg.nl/wp-content/uploads/")



# Venues added from MovieMeter's list: pages from 21 Dec 2026.
DEC21 = date(2026, 12, 21)


class FakeHttp:
    """Answers get(url) from a dict of fixture names, and records what was asked."""

    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get(self, url):
        self.asked.append(url)

        class R:
            text = page(self.pages[url])

            def raise_for_status(self):
                pass
        return R()


def test_stager_venues():
    venues = {v.CINEMA_ID: v for v in stager.VENUES}
    doesburg = venues["filmhuis-doesburg"]
    shows = stager.parse(page("stager_doesburg.html"), doesburg.film, doesburg.strip)
    assert summary(shows, 3) == [("2026-12-23T20:00", "Sense and Sensibility", ""), ("2026-12-27T14:00", "De Notenkraker", ""),
                                 ("2026-12-27T20:00", "The Portuguese House", "")]
    assert shows[0].url == "https://filmhuisdoesburg.stager.co/shop/default/events/111714154"
    assert shows[0].still.startswith("https://stager-prod.s3.eu-west-1.amazonaws.com/") and not shows[0].poster
    assert shows[0].synopsis.startswith("Romantisch en geestig") and shows[1].synopsis == ""   # the shop's filler is dropped
    vera = venues["vera-zienema-groningen"]
    shows = stager.parse(page("stager_vera.html"), vera.film, vera.strip)
    assert summary(shows) == [("2027-01-05T20:30", "Vampire's Kiss", ""), ("2027-01-11T20:30", "Sleepaway Camp", ""),
                              ("2027-01-19T20:30", "Evil Does not Exist", ""), ("2027-01-26T20:30", "Robocop", "")]   # concerts left out
    islemunda = venues["islemunda-rotterdam"]
    shows = stager.parse(page("stager_islemunda.html"), islemunda.film, islemunda.strip)
    assert len(shows) == 9 and shows[0].title == "Los Domingos"
    ernest = next(s for s in shows if "Ernest" in s.title)
    assert ernest.title == "Winteravonturen met Ernest & Célestine" and ernest.kijkwijzer == "AL" and ernest.kids
    assert not any(s.still for s in shows)   # the shop's logo is no picture of the film


def test_active_tickets_films_only():
    shows = activetickets.parse(page("at_bemmel.html"), "https://tickets.theaterkerk.nl")
    assert [s.title for s in shows] == ["Laatbloeier", "Queen at Sea", "Fjord", "The Debut"]
    assert shows[1].url == "https://tickets.theaterkerk.nl/nl-NL/Show/Details/Queen-at-Sea-14-jan-690"
    shows = activetickets.parse(page("at_arto.html"), "https://tickets.artotheater.nl")
    assert summary(shows, 4) == [("2026-12-27T14:00", "Buurman & Buurman - Experimenteren Er Op Los", ""),
                                 ("2027-01-07T20:15", "Silent Friend", ""), ("2027-01-21T20:15", "Un Anno Di Scuola", ""),
                                 ("2027-02-04T20:15", "Calle Málaga", "")]   # "Movienight Special:" taken off
    assert shows[0].kids and not shows[1].kids
    assert "Dikkie Dik - En De Verdwenen Knuffel" in [s.title for s in shows]   # the "ﬀ" ligature undone
    assert "de-weijer-boxmeer" not in [v.CINEMA_ID for v in activetickets.VENUES]   # its own agenda names the films


def test_deweijer_agenda():
    shows = deweijer.parse(page("deweijer.html"), DEC21)
    assert [s.title for s in shows] == ["It was just an accident", "Left-handed girl", "La venue de l'avenir", "De Brabantse Vaandeldragers",
                                        "Sentimental value", "Amrum", "The last viking"]   # no "Film & Lunch", no "SoDocu!"
    assert shows[0].start == "2027-01-07T20:15"
    assert shows[0].url == "https://www.deweijer.nl/agenda/07-01-2027/it-was-just-an-accident-filmhuis-2627/"


def test_fulco_two_pages():
    shows = fulco.parse(page("fulco_bioscoop.html"), DEC21)
    assert summary(shows, 3) == [("2026-12-21T20:00", "Ebenezer: A Christmas Carol", ""), ("2026-12-21T20:15", "Laatbloeier", ""),
                                 ("2026-12-22T16:00", "Angry Birds 3", "")]
    assert "Dikkie Dik 3: Dikkie Dik krijgt bezoek" in [s.title for s in shows]   # title continued from div#voorstelling-titel
    assert shows[0].still.startswith("https://www.fulcotheater.nl/wp-content/uploads/") and not shows[0].poster
    assert shows[1].synopsis.startswith("Als Joke's man")
    shows = fulco.parse(page("fulco_filmhuis.html"), DEC21)
    assert summary(shows, 2) == [("2027-01-05T14:00", "The Cycle of Love", ""), ("2027-01-05T20:15", "The Cycle of Love", "")]


def test_postkantoor_series_names_dropped():
    shows = postkantoor.parse(page("postkantoor.html"), DEC21)
    assert summary(shows, 3) == [("2027-01-12T20:00", "Wen er maar aan", ""), ("2027-01-21T14:00", "Bank of Dave", ""),
                                 ("2027-01-26T20:00", "Perfetti Sconosciuti", "")]
    assert shows[1].url == "https://www.hetpostkantoor.info/event/donderdagmiddagfilm-bank-of-dave/"


def test_depul_only_film_pages_in_the_week():
    preview = depul.preview(page("depul_home.html"), DEC21)
    assert preview[0] == ("https://www.livepul.com/agenda/film-141/", "The Last Waltz", "2026-12-23")
    show = depul.parse_event(page("depul_film.html"), "https://www.livepul.com/agenda/film-136/", DEC21)
    assert (show.start, show.title) == ("2027-01-14T20:00", "The Debut")
    assert show.url.startswith("https://sales.ticketing.cm.com/")
    show = depul.parse_event(page("depul_film_regie.html"), "https://www.livepul.com/agenda/film-141/", DEC21)
    assert (show.start, show.title) == ("2026-12-23T20:00", "The Last Waltz")   # "Regie:", not "Regisseur:"
    http = FakeHttp({depul.SITE + "/": "depul_home.html", "https://www.livepul.com/agenda/film-141/": "depul_film.html",
                     "https://www.livepul.com/agenda/all-of-a-sudden/": "depul_film.html"})
    depul.fetch(http, DEC21)
    assert http.asked == [depul.SITE + "/", "https://www.livepul.com/agenda/film-141/", "https://www.livepul.com/agenda/all-of-a-sudden/"]


def test_molenberg_films_and_event_page():
    films = molenberg.films(page("molenberg.html"), DEC21)
    assert [(f["title"], f["day"]) for f in films[:3]] == [("Dieren vieren Kerst (NL)", "2026-12-22"), ("Coyote vs. Acme (NL)", "2026-12-22"),
                                                           ("George Michael, The Faith Tour", "2026-12-22")]
    assert len(films) == 8   # the theatre's other events are left out
    show = molenberg.parse_event(page("molenberg_film.html"), films[0])
    assert (show.start, show.title, show.version, show.kijkwijzer) == ("2026-12-22T11:00", "Dieren vieren Kerst", "NL", "AL")
    assert show.url == "https://demolenberg.podiumnederland.nl/mtTicket/performance?id=10390094"
    assert show.poster.startswith("https://www.demolenberg.nl/wp-content/uploads/")


def test_koornbeurs_film_page():
    shows = koornbeurs.parse(page("koornbeurs.html"), DEC21)
    assert summary(shows, 3) == [("2026-12-21T20:15", "The Hunger Games - Sunrise on the Reaping", ""), ("2026-12-22T11:00", "Moppervis", ""),
                                 ("2026-12-22T14:00", "Hexed", "")]
    assert shows[1].kids and not shows[0].kids
    assert shows[0].url == "https://www.theaterdekoornbeurs.nl/voorstelling/10051027/Titel/10391027"


def test_ruchte_programme():
    shows = ruchte.parse(page("ruchte.html"))
    assert summary(shows, 2) == [("2027-01-05T20:00", "Sirât", ""), ("2027-01-20T20:00", "Per Te", "")]
    assert len(shows) == 7
    assert shows[0].url.startswith("https://apps.ticketmatic.com/widgets/deruchte/") and shows[0].film_url == "https://www.deruchte.nl/voorstelling/sirat/"


def test_kappen_filmhuis_events():
    shows = kappen.parse(page("kappen.html"), DEC21)
    assert summary(shows, 4) == [("2026-12-21T11:00", "Shelby", ""), ("2027-01-10T14:30", "Calle Malaga", ""),
                                 ("2027-01-14T20:00", "The North", ""), ("2027-01-24T14:30", "Dikkie Dik en de verdwenen knuffel", "")]
    assert shows[3].kids and not shows[1].kids
    assert shows[1].url == "https://www.dekappen.nl/filmhuis-kappen-filmmiddag-10-jan"


def test_dru_film_events():
    films = dru.films(page("dru.html"))
    assert [(f["title"], f["day"]) for f in films] == [("Bings Kerstfeest en andere verhalen", "2026-12-23"), ("Midden in de Winternacht", "2026-12-23"),
                                                       ("Woezel en Pip", "2027-01-02"), ("Zootropolis 2", "2027-01-02")]
    show = dru.parse_event(page("dru_film.html"), films[0])
    assert (show.start, show.title, show.kids) == ("2026-12-23T10:30", "Bings Kerstfeest en andere verhalen", True)
    assert show.url == "https://websitedru.shop.eventgoose.com/events/L3DYVM4rKKgOBJn4"


def test_denekamp_film_page():
    films = denekamp.films(page("denekamp.html"), DEC21)
    assert [(f["title"], f["day"]) for f in films] == [("Sentimental Value", "2026-12-10"), ("I Swear", "2026-11-05")]
    show = denekamp.parse_event(page("denekamp_film.html"), films[0])
    assert show.start == "2026-12-10T20:00" and show.poster.endswith("sentimental_value_2025_plde.jpg")
    http = FakeHttp({denekamp.URL: "denekamp.html"})
    assert denekamp.fetch(http, DEC21) == [] and http.asked == [denekamp.URL]   # past films get no request


def test_kattendans_programme():
    shows = kattendans.parse(page("kattendans.html"), DEC21)
    assert summary(shows) == [("2027-01-12T13:30", "The Teacher Who Promised the Sea", ""), ("2027-02-02T13:30", "CODA", ""),
                              ("2027-03-02T13:30", "Whispers in the Woods", ""), ("2027-03-16T13:30", "Vie Privée", "")]
    assert shows[0].url == "https://apps.ticketmatic.com/widgets/kattendans/flow/tickets?event=889128200449"


def test_still_reaches_the_film():
    result = SourceResult("indie")
    indie.add_shows("filmhuis-doesburg", [base.Show("Sense and Sensibility", "2026-12-23T20:00", still="https://x/still.jpg")],
                    {"2026-12-23"}, result)
    assert result.films["filmhuis-doesburg#sense-and-sensibility"]["still"] == "https://x/still.jpg"


def test_films_further_ahead_are_counted_not_listed():
    film_pages = {molenberg.URL: "molenberg.html"}
    film_pages.update({f"https://www.demolenberg.nl/voorstellingen/{slug}/": "molenberg_film.html"
                       for slug in ("dieren-vieren-kerst-nl", "coyote-vs-acme-nl", "george-michael-the-faith-tour")})
    http = FakeHttp(film_pages)
    shows = molenberg.fetch(http, DEC21)
    assert len(http.asked) == 4   # the programme and the three films of the coming week
    assert len(shows) == 8 and [s.start for s in shows[3:5]] == ["2027-01-05", "2027-01-08"]
    result = SourceResult("indie")
    days = {f"2026-12-{d}" for d in range(21, 29)} | {"2027-01-05", "2027-01-08"}
    assert indie.add_shows(molenberg.CINEMA_ID, shows, days, result) == 3   # day-only entries never reach the schedule
