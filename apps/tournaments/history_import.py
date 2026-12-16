"""Import the federation's history from the old molkky.pl site.

Sources (all public on molkky.pl):

* Mölkkoteka match databases – ``baza_singlowa.xlsx`` (singles matches, names "Last First")
  and ``baza_druzynowa.xlsx`` (team matches with rosters, names "First Last"): every tournament
  since 2021 with its date, city, surface and format; the final and the 3rd-place match give
  exact podiums;
* ``PRM.xlsx`` – the Polish Ranking after every tournament since April 2023: the points of every
  player in every ranked tournament, from which the place is worked out (a range where the rules
  give equal points for several places);
* the "Wyniki" page – podiums and 4th places (2018–2026) with the players' clubs.

Clubs are taken from the Club Championships (KMP), where the teams are clubs. A player's club is
the latest one known: from a podium on the "Wyniki" page or a KMP squad.
"""

import html
import io
import re
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

from django.db import transaction
from openpyxl import load_workbook

from apps.core.db import FEDERATION_DB
from apps.players.models import Club, Player
from apps.rankings.scoring import detect_rules, places_for_points

from .models import Tournament, TournamentResult
from .services import PlayerEntry, players_by_name

BASE = "https://molkky.pl/wp-content/uploads/2026/09/"
SOURCES = {
    "singles": BASE + "baza_singlowa.xlsx",
    "teams": BASE + "baza_druzynowa.xlsx",
    "ranking": BASE + "PRM.xlsx",
    "podiums": "https://molkky.pl/wp-json/wp/v2/pages?slug=wyniki&_fields=content",
}

# Full names, as in the Mölkkoteka.
NAMES = {
    "IMP": "Indywidualne Mistrzostwa Polski",
    "IHMP": "Indywidualne Halowe Mistrzostwa Polski",
    "DMP": "Deblowe Mistrzostwa Polski",
    "DHMP": "Deblowe Halowe Mistrzostwa Polski",
    "TMP": "Trójkowe Mistrzostwa Polski",
    "CzMP": "Czwórkowe Mistrzostwa Polski",
    "KMP": "Klubowe Mistrzostwa Polski",
    "MPJ": "Mistrzostwa Polski Juniorów",
    "M4U": "Mölkky4U",
    "M4U1": "Mölkky4U #1",
    "M4U2": "Mölkky4U #2",
    "TDT": "Turniej Drużyn Trzyosobowych",
    "MIXT": "Turniej Mikstów",
    "MM": "Mölkky Masters",
    "FMC": "Format Mölkky Cup",
    "TMŚ": "Turniej Mikołajkowo-Świąteczny",
}
CHAMPIONSHIPS = {"IMP", "IHMP", "DMP", "DHMP", "TMP", "CzMP", "KMP", "MPJ"}
SERIES = {"M4U1": "M4U", "M4U2": ""}  # M4U1 2025 was followed by M4U 2026 in Tczew; M4U2 was a one-off
TEAM_FORMATS = {"deblowy": "doubles", "trójkowy": "triples", "czwórkowy": "teams"}
FORMAT_OF_CODE = {"DMP": "doubles", "DHMP": "doubles", "MIXT": "doubles", "TMP": "triples", "TDT": "triples"}
DEFAULT_MULTIPLIER = {"KMP": "0.25", "MPJ": "0.25", "MIXT": "0.25"}

# Titles on the "Wyniki" page → tournament codes.
PODIUM_TITLES = [
    (r"Halowe Mistrzostwa Polski Deblowe|Deblowe Halowe", "DHMP"),
    (r"Halowe Mistrzostwa Polski Indywidualne|Halowe Indywidualne|Indywidualne Halowe", "IHMP"),
    (r"Mistrzostwa Polski Deblowe", "DMP"),
    (r"Mistrzostwa Polski Indywidualne", "IMP"),
    (r"Czwórkowe Mistrzostwa", "CzMP"),
    (r"Trójkowe Mistrzostwa", "TMP"),
    (r"Klubowe Mistrzostwa", "KMP"),
    (r"U-18|Juniorów", "MPJ"),
    (r"Mölkky Masters", "MM"),
    (r"Format Mölkky Cup", "FMC"),
    (r"Mikołajkowo", "TMŚ"),
    (r"Mölkky4U", "M4U"),
]

# Clubs taking part in the KMP: city and voivodeship where the name tells.
CLUB_PLACES = {
    "AKF Silesia Chorzów": ("Chorzów", "slaskie"),
    "Dwunastka Warszawa": ("Warszawa", "mazowieckie"),
    "KF Format Sztum": ("Sztum", "pomorskie"),
    "Puszczyki Mölkky Puszczykowo": ("Puszczykowo", "wielkopolskie"),
    "Timbers Bojanowo": ("Bojanowo", "wielkopolskie"),
    "ZaGRYFka Tczew": ("Tczew", "pomorskie"),
    "Zakręgleni Szczecin": ("Szczecin", "zachodniopomorskie"),
}
CLUB_ALIASES = {"akf silesia": "AKF Silesia Chorzów"}

Person = tuple  # (first name, last name)

# One spelling per person ("First Last"): the Mölkkoteka's own corrections, and ours.
NAME_ALIASES = {
    "Monika Kogut (Konkolewska)": "Monika Konkolewska",
    "Andżelika Stępień": "Angelika Stępień",
    "Miron Skoluda": "Miron Skołuda",
    "Paweł Sobczynski": "Paweł Sobczyński",
    "Karol Henclik-Konkolewski": "Karol Konkolewski",
    "Standa Ozimy": "Standa Ozimý",
}


def first_last(name):
    """"Anna Kołeczek-Szyszło" → ("Anna", "Kołeczek-Szyszło")."""
    name = " ".join(str(name).split())
    first, _sep, last = NAME_ALIASES.get(name, name).partition(" ")
    return first, last or first


def last_first(name):
    """"Talkad Subbegowda Jagadish" → ("Jagadish", "Talkad Subbegowda")."""
    parts = " ".join(str(name).split()).split(" ")
    if len(parts) == 1:
        return parts[0], parts[0]
    return first_last(f"{parts[-1]} {' '.join(parts[:-1])}")


def club_name(team):
    """KMP team → club: "Timbers Bojanowo II" → "Timbers Bojanowo"."""
    return re.sub(r"\s+(II|III|2|3)$", "", " ".join(team.split()))


@dataclass
class Placing:
    first: int
    last: int | None
    people: list
    team_name: str = ""


@dataclass
class Edition:
    year: int
    code: str
    start: date | None = None
    end: date | None = None
    city: str = ""
    surface: str = ""
    format: str = "singles"
    points: dict = field(default_factory=dict)  # person → ranking points (PRM)
    rosters: dict = field(default_factory=dict)  # team name → [person]
    podium: dict = field(default_factory=dict)  # place → team name or person (from matches)
    listed: list = field(default_factory=list)  # podium from the "Wyniki" page: (place, team, [person])

    @property
    def key(self):
        return f"{self.code} {self.year}"

    @property
    def name(self):
        code = self.code
        if code.startswith("GP") and code[2:].isdigit():
            return f"{code[2:]}. Runda Grand Prix Polski {self.year}"
        return f"{NAMES.get(code, code)} {self.year}"


@dataclass
class Stats:
    singles_won: int = 0
    singles_lost: int = 0
    singles_drawn: int = 0
    sets_won: int = 0
    sets_lost: int = 0
    team_won: int = 0
    team_lost: int = 0
    team_drawn: int = 0
    first_season: int | None = None
    last_season: int | None = None

    def season(self, year):
        self.first_season = min(self.first_season or year, year)
        self.last_season = max(self.last_season or year, year)


def _outcome(mine, theirs):
    return "won" if mine > theirs else "lost" if mine < theirs else "drawn"


@dataclass
class History:
    editions: dict = field(default_factory=dict)
    clubs: dict = field(default_factory=dict)  # person → (date, club name)
    stats: dict = field(default_factory=lambda: defaultdict(Stats))  # person → Stats
    warnings: list = field(default_factory=list)

    def edition(self, year, code):
        key = (int(year), code)
        if key not in self.editions:
            self.editions[key] = Edition(int(year), code)
        return self.editions[key]

    def note_club(self, person, day, club):
        club = CLUB_ALIASES.get(club.casefold(), club)
        if person not in self.clubs or (day and self.clubs[person][0] and day >= self.clubs[person][0]):
            self.clubs[person] = (day, club)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PFM history import)"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _rows(data):
    sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
    return [row for row in list(sheet.iter_rows(values_only=True))[1:] if row and row[0]]


def _day(value):
    return value.date() if isinstance(value, datetime) else value


def _note_match(edition, day, city, surface):
    if isinstance(day, date):
        edition.start = min(edition.start or day, day)
        edition.end = max(edition.end or day, day)
    edition.city = edition.city or (city or "")
    edition.surface = edition.surface or (surface or "")


def read_singles(history, data):
    for row in _rows(data):
        year, day, code, city, surface, phase, p1, s1, p2, s2 = row[:10]
        edition = history.edition(year, code)
        _note_match(edition, _day(day), city, surface)
        if p1 and p2 and s1 is not None and s2 is not None:
            for name, mine, theirs in ((p1, s1, s2), (p2, s2, s1)):
                stats = history.stats[last_first(name)]
                key = f"singles_{_outcome(mine, theirs)}"
                setattr(stats, key, getattr(stats, key) + 1)
                stats.sets_won += int(mine)
                stats.sets_lost += int(theirs)
                stats.season(int(year))
        if code == "KMP" or phase not in ("F", "3m") or s1 == s2 or not p1 or not p2:
            continue  # KMP singles are club matches, no personal podium
        winner, loser = (p1, p2) if s1 > s2 else (p2, p1)
        first = 1 if phase == "F" else 3
        edition.podium[first], edition.podium[first + 1] = last_first(winner), last_first(loser)


def read_teams(history, data):
    for row in _rows(data):
        year, day, code, city, surface, match_format, phase = row[:7]
        edition = history.edition(year, code)
        _note_match(edition, _day(day), city, surface)
        if code == "KMP":
            edition.format = "teams"
        elif match_format in TEAM_FORMATS:
            edition.format = TEAM_FORMATS[match_format]
        sides = []
        for base in (7, 15):
            team = " ".join(str(row[base] or "").split())
            people = [first_last(n) for n in row[base + 1 : base + 7] if n]
            roster = edition.rosters.setdefault(team, [])
            roster += [p for p in people if p not in roster]
            if code == "KMP" and team:
                for person in people:
                    history.note_club(person, _day(day), club_name(team))
            sides.append((team, row[base + 7], people))
        (t1, s1, people1), (t2, s2, people2) = sides
        if s1 is not None and s2 is not None:
            for people, mine, theirs in ((people1, s1, s2), (people2, s2, s1)):
                for person in people:
                    stats = history.stats[person]
                    key = f"team_{_outcome(mine, theirs)}"
                    setattr(stats, key, getattr(stats, key) + 1)
                    stats.season(int(year))
        if code != "KMP" and phase in ("F", "3m") and s1 != s2 and t1 and t2:
            winner, loser = (t1, t2) if s1 > s2 else (t2, t1)
            first = 1 if phase == "F" else 3
            edition.podium[first], edition.podium[first + 1] = winner, loser


def read_ranking(history, data):
    """Points of every player in every ranked tournament, from the first table that has it."""
    seen = set()
    for sheet in load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        header = [" ".join(str(c).split()) if c else "" for c in rows[0]]
        for index, column in enumerate(header[3:], start=3):
            match = re.match(r"^(\S+) (\d{4})$", column)
            if not match or column in seen:
                continue
            seen.add(column)
            code, year = match.group(1), int(match.group(2))
            if code == "LIGA":
                continue  # several local leagues together, not one tournament
            edition = history.edition(year, code)
            for row in rows[1:]:
                if row[1] and index < len(row) and row[index]:
                    edition.points[first_last(row[1])] = row[index]


def read_podiums(history, data):
    """The "Wyniki" page: title, "City, dd.mm.yyyy r.", 1st–3rd place, "___", 4th place."""
    import json

    content = json.loads(data)[0]["content"]["rendered"]
    text = html.unescape(re.sub(r"<[^>]+>", "\n", re.sub(r"(?s)<style.*?</style>", "", content)))
    lines = [line.strip().strip("﻿") for line in text.splitlines()]
    lines = [line for line in lines if line]
    joined = []  # entries broken over lines: "Damian" / "Szostak (ZaGRYFka Tczew)"
    for line in lines:
        previous = joined[-1] if joined else "___"
        unfinished = previous.count("(") > previous.count(")") or " " not in previous
        if previous != "___" and line != "___" and unfinished:
            joined[-1] = f"{previous} {line}".replace("( ", "(")
        else:
            joined.append(line)

    for index, line in enumerate(joined):
        when = re.match(r"^(.+?),\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", joined[index + 1] if index + 1 < len(joined) else "")
        code = next((c for pattern, c in PODIUM_TITLES if re.search(pattern, line)), None)
        if not when or not code:
            continue
        city, day = when.group(1).strip(), date(int(when.group(4)), int(when.group(3)), int(when.group(2)))
        if code == "M4U":
            code = "M4U1" if city == "Tczew" else "M4U2"
        entries = joined[index + 2 : index + 7]
        if len(entries) < 5 or entries[3] != "___":
            history.warnings.append(f"Wyniki: unexpected layout after “{line}”")
            continue
        edition = history.edition(day.year, code)
        edition.start, edition.end = edition.start or day, edition.end or day
        edition.city = edition.city or city.replace("Pozńań", "Poznań")
        if code in FORMAT_OF_CODE and edition.format == "singles":
            edition.format = FORMAT_OF_CODE[code]
        for place, entry in zip((1, 2, 3, 4), entries[:3] + entries[4:5]):
            match = re.match(r"^(.*?)\s*\((.*)\)$", entry)
            if "…" in entry:
                continue
            outer, inner = (match.group(1), match.group(2)) if match else (entry, "")
            if code == "KMP" or "," in inner:  # team (players)
                people = [first_last(n) for n in inner.split(",") if n.strip()]
                edition.listed.append((place, outer, people))
                if code == "KMP":
                    for person in people:
                        history.note_club(person, day, club_name(outer))
            else:  # player (club)
                person = first_last(outer)
                edition.listed.append((place, "", [person]))
                if inner:
                    history.note_club(person, day, inner)


def use_current_points(history):
    """Tournaments already in our rankings: their points there are newer than PRM.xlsx (corrections).

    Also after an earlier import linked the column to the tournament – importing again keeps them.
    """
    from apps.rankings.models import RankingScore

    current = defaultdict(dict)
    for code, first, last, points in RankingScore.objects.values_list(
        "column__code", "player__first_name", "player__last_name", "points"
    ):
        current[" ".join(code.split())][(first, last)] = points
    for edition in history.editions.values():
        if edition.key in current:
            edition.points = current[edition.key]


def read_history(files):
    """`files`: {"singles": bytes, "teams": bytes, "ranking": bytes, "podiums": bytes}."""
    history = History()
    read_singles(history, files["singles"])
    read_teams(history, files["teams"])
    read_ranking(history, files["ranking"])
    read_podiums(history, files["podiums"])
    use_current_points(history)
    return history


# ---------------------------------------------------------------------------------------------
# Places


def placings(edition, warnings):
    """Final standings of an edition (best information first)."""
    if edition.points:
        return _placings_from_points(edition, warnings)
    if edition.podium:
        return _placings_from_matches(edition)
    return [Placing(place, None, people, team) for place, team, people in edition.listed]


def current_rules(edition):
    """(format, multiplier) when the points fit today's table for the format the tournament was played in."""
    rules = detect_rules(edition.points.values()) if edition.points else None
    return rules if rules and rules[0] == edition.format else None


def rules_of(edition):
    rules = current_rules(edition)
    if rules:
        return rules
    from decimal import Decimal

    multiplier = DEFAULT_MULTIPLIER.get(edition.code)
    if multiplier is None:
        multiplier = "1.5" if edition.code in CHAMPIONSHIPS else "1.0" if edition.code.startswith(("GP", "MM")) else "0.5"
    return edition.format, Decimal(multiplier)


def _placings_from_points(edition, warnings):
    tournament_format, multiplier = rules_of(edition)
    fits = current_rules(edition) is not None
    if not fits:
        warnings.append(f"{edition.key}: points from an older points table – places from the order of points")
    team_of = {person: team for team, roster in edition.rosters.items() if team for person in roster}
    groups = defaultdict(list)  # (team or person, points) → people
    for person, points in edition.points.items():
        team = team_of.get(person) if tournament_format != "singles" else None
        groups[(team or person, points)].append(person)

    result = []
    by_points = sorted((points for _owner, points in groups), reverse=True)
    for (owner, points), people in groups.items():
        if fits:
            places = places_for_points(tournament_format, multiplier, points)
        else:  # equal points share the place
            first = by_points.index(points) + 1
            places = (first, first + by_points.count(points) - 1)
        team = owner if isinstance(owner, str) else ""
        result.append(Placing(places[0], places[1], people, team))
    entrants = len(result)
    for placing in result:
        if placing.last is None:  # "57th and lower": down to the last team
            placing.last = max(placing.first, entrants)
    _exact_podium(edition, result)
    return sorted(result, key=lambda p: (p.first, p.team_name, p.people))


def _exact_podium(edition, result):
    """The final and the 3rd-place match decide places that the points leave shared."""
    for place, winner in edition.podium.items():
        for placing in result:
            hit = placing.team_name == winner if isinstance(winner, str) else winner in placing.people
            if hit and placing.first <= place <= (placing.last or placing.first):
                placing.first, placing.last = place, None


def _placings_from_matches(edition):
    result = []
    for place, winner in sorted(edition.podium.items()):
        if isinstance(winner, str):
            result.append(Placing(place, None, list(edition.rosters.get(winner, [])), winner))
        else:
            result.append(Placing(place, None, [winner]))
    return result


# ---------------------------------------------------------------------------------------------
# Saving


def _description(edition, exact):
    parts = []
    if edition.surface:
        parts.append(f"<p>Nawierzchnia: {html.escape(edition.surface)}.</p>")
    if exact:
        parts.append("<p>Wyniki zaimportowane z Mölkkoteki i strony molkky.pl (podium).</p>")
    else:
        parts.append(
            "<p>Wyniki odtworzone z Mölkkoteki i Polskiego Rankingu Mölkky: podium z meczów finałowych, "
            "dalsze miejsca z punktów rankingowych – gdy regulamin daje te same punkty za kilka miejsc, "
            "podany jest przedział.</p>"
        )
    return "".join(parts)


class Register:
    """Players by name; missing ones are created."""

    def __init__(self):
        self.index = players_by_name()
        self.created = 0

    def find(self, person):
        matches = self.index.get(PlayerEntry(*person).key)
        return matches[0] if matches else None

    def get(self, person):
        first, last = person
        key = PlayerEntry(first, last).key
        if key not in self.index:
            self.index[key] = [Player.objects.create(first_name=first, last_name=last)]
            self.created += 1
        return self.index[key][0]


@transaction.atomic(using=FEDERATION_DB)
def save_history(history, *, since=None):
    """Create or update the tournaments with their results, the clubs and the players' clubs.

    Returns a summary dict. Tournaments are matched by short name (e.g. "GP1 2026"); their
    results are replaced.
    """
    register = Register()
    summary = defaultdict(int)
    tournaments = {}
    for edition in sorted(history.editions.values(), key=lambda e: (e.start or date(e.year, 1, 1), e.code)):
        if edition.start is None or (since and edition.year < since):
            if edition.start is None:
                history.warnings.append(f"{edition.key}: no date, skipped")
            continue
        standings = placings(edition, history.warnings)
        if not standings:
            history.warnings.append(f"{edition.key}: no results, skipped")
            continue
        tournament_format, multiplier = rules_of(edition)
        tournament = Tournament.objects.filter(short_name=edition.key).first() or Tournament(short_name=edition.key)
        tournament.name = edition.name
        tournament.start_date = edition.start
        tournament.end_date = edition.end if edition.end != edition.start else None
        tournament.city = edition.city
        tournament.format = tournament_format
        tournament.ranking_multiplier = multiplier
        tournament.category = (
            Tournament.Category.CHAMPIONSHIP if edition.code in CHAMPIONSHIPS else Tournament.Category.RANKING
        )
        tournament.series = SERIES.get(edition.code, edition.code)
        tournament.description = _description(edition, exact=not edition.points)
        tournament.registration_open = False
        tournament.is_published = True
        tournament.save()
        summary["tournaments"] += 1
        tournaments[edition.key] = tournament

        tournament.results.all().delete()
        through = TournamentResult.players.through
        links = []
        for placing in standings:
            result = TournamentResult.objects.create(
                tournament=tournament,
                position=placing.first,
                position_to=placing.last if placing.last and placing.last != placing.first else None,
                team_name=placing.team_name,
            )
            players = {register.get(person).pk for person in placing.people}
            links += [through(tournamentresult_id=result.pk, player_id=pk) for pk in players]
            summary["results"] += 1
        through.objects.bulk_create(links)

    summary["clubs"], summary["players_with_club"] = save_clubs(history, register)
    summary["players_with_stats"] = save_stats(history, register)
    summary["players_created"] = register.created
    return dict(summary), tournaments


def save_clubs(history, register):
    """Clubs from the KMP; every player gets the latest club known (only clubs from the KMP)."""
    names = set()
    for (year, code), edition in history.editions.items():
        if code == "KMP":
            names |= {club_name(team) for team in edition.rosters if team}
            names |= {club_name(team) for _place, team, _people in edition.listed if team}
    clubs = {}
    for name in sorted(names):
        club = Club.objects.filter(name__iexact=name).first()
        if club is None:
            city, voivodeship = CLUB_PLACES.get(name, ("", ""))
            club = Club.objects.create(name=name, city=city, voivodeship=voivodeship)
        clubs[name.casefold()] = club
    assigned = 0
    for person, (_day, name) in history.clubs.items():
        club = clubs.get(name.casefold())
        player = register.find(person)  # only players we have results for
        if club is None or player is None:
            continue
        if player.club_id is None:
            player.club = club
            player.save(update_fields=["club"])
            assigned += 1
    return len(clubs), assigned


def save_stats(history, register):
    """Match statistics of the players we have results for (replaced on every import)."""
    from dataclasses import asdict

    from apps.players.models import PlayerStats

    rows = {}
    for person, stats in history.stats.items():
        player = register.find(person)
        if player is not None:
            rows[player.pk] = PlayerStats(player=player, **asdict(stats))
    PlayerStats.objects.all().delete()
    PlayerStats.objects.bulk_create(rows.values())
    return len(rows)


def link_ranking_columns(tournaments):
    """Imported ranking columns of these tournaments become tournament columns (points from results)."""
    from apps.rankings.models import RankingColumn, RankingScore

    linked = 0
    for column in RankingColumn.objects.filter(tournament__isnull=True).select_related("ranking"):
        tournament = tournaments.get(" ".join(column.code.split()))
        if tournament is None:
            continue
        RankingScore.objects.filter(column=column).delete()
        column.tournament = tournament
        column.save()
        tournament.rankings.add(column.ranking)
        tournament.save()  # ParentalManyToManyField is written on save()
        linked += 1
    return linked
