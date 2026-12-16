"""Tables built from tournament results: the medal table and the Grand Prix season classification."""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from apps.players.models import Player
from apps.rankings.scoring import ranking_points

from .models import Tournament, TournamentResult

GP_SERIES = re.compile(r"^GP\d+$")
MEDAL_KINDS = {
    "championships": lambda t: t.category == Tournament.Category.CHAMPIONSHIP,
    "grand-prix": lambda t: bool(GP_SERIES.match(t.series)),
    "masters": lambda t: t.series == "MM",
    "other": lambda t: t.category != Tournament.Category.CHAMPIONSHIP and not GP_SERIES.match(t.series) and t.series != "MM",
}


@dataclass
class MedalRow:
    player: Player
    gold: int = 0
    silver: int = 0
    bronze: int = 0
    position: int = 0

    @property
    def total(self):
        return self.gold + self.silver + self.bronze

    @property
    def key(self):
        return (-self.gold, -self.silver, -self.bronze)


def medal_table(kind="", fmt=""):
    """Players by gold, then silver, then bronze medals (exact places 1–3 only, not shared ones)."""
    results = (
        TournamentResult.objects.filter(position__lte=3, tournament__is_published=True)
        .exclude(position_to__gt=3)
        .select_related("tournament")
        .prefetch_related("players__club")
    )
    if fmt == "singles":
        results = results.filter(tournament__format=Tournament.Format.SINGLES)
    elif fmt == "teams":
        results = results.exclude(tournament__format=Tournament.Format.SINGLES)
    test = MEDAL_KINDS.get(kind)
    rows = {}
    for result in results:
        if test and not test(result.tournament):
            continue
        medal = ("gold", "silver", "bronze")[result.position - 1]
        for player in result.players.all():
            row = rows.setdefault(player.pk, MedalRow(player))
            setattr(row, medal, getattr(row, medal) + 1)
    table = sorted(rows.values(), key=lambda r: (r.key, r.player.last_name, r.player.first_name))
    for index, row in enumerate(table):
        row.position = table[index - 1].position if index and row.key == table[index - 1].key else index + 1
    return table


@dataclass
class GPRow:
    player: Player
    rounds: dict = field(default_factory=dict)  # tournament id → (place label, points, counted)
    total: int = 0
    places: list = field(default_factory=list)
    position: int = 0


def gp_seasons():
    """Seasons with full Grand Prix results (not only the podiums)."""
    seasons = defaultdict(list)
    for tournament in Tournament.objects.filter(is_published=True, series__regex=r"^GP\d+$"):
        seasons[tournament.start_date.year].append(tournament)
    complete = []
    for year, tournaments in seasons.items():
        played = [t for t in tournaments if t.results.exists()]
        if played and all(t.results.count() > 4 for t in played):
            complete.append(year)
    return sorted(complete, reverse=True)


def gp_classification(year):
    """General classification of the Grand Prix season (GP rules):

    points for places as in the ranking table for singles (×1); a player who played every round
    of a season of five or more rounds counts the best results except the worst one; ties go to
    the best place in any round, then how many times it was reached, then the next best place…
    """
    rounds = list(
        Tournament.objects.filter(is_published=True, series__regex=r"^GP\d+$", start_date__year=year)
        .filter(results__isnull=False)
        .distinct()
        .order_by("start_date")
    )
    rows = {}
    for tournament in rounds:
        for result in tournament.results.prefetch_related("players__club"):
            points = ranking_points(Tournament.Format.SINGLES, result.position, 1)
            for player in result.players.all():
                row = rows.setdefault(player.pk, GPRow(player))
                row.rounds[tournament.pk] = [result.place_label, points, True]
                row.places.append(result.position)
    drop_worst = len(rounds) >= 5
    for row in rows.values():
        if drop_worst and len(row.rounds) == len(rounds):
            worst = min(row.rounds.values(), key=lambda r: r[1])
            worst[2] = False
        row.total = sum(points for _label, points, counted in row.rounds.values() if counted)
        row.places.sort()

    def key(row):
        return (-row.total, row.places + [10_000] * (len(rounds) - len(row.places)))

    table = sorted(rows.values(), key=lambda r: (key(r), r.player.last_name))
    for index, row in enumerate(table):
        row.position = table[index - 1].position if index and key(row) == key(table[index - 1]) else index + 1
        row.cells = [row.rounds.get(t.pk) for t in rounds]
    return rounds, table
