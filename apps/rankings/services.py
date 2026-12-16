"""Ranking calculation according to the PFM rules (see scoring.py).

A ranking table has one column per tournament:

* columns linked to a tournament are calculated from its results: every player in a team
  gets the points for the team's place in the tournament's format, times its multiplier;
* columns without a tournament hold imported points (e.g. from the old molkky.pl site)
  and are kept as they are.

Every published tournament that counts towards the ranking gets a column automatically.
A player's score is the sum of all columns, with one exception: of the local leagues only
the best one counts. In a rolling ranking (PRM) old tournaments drop out (see rolling.py): their
columns are hidden and not counted, but the points are kept for the players' history. Equal totals are ordered by the best single result, then the second
best, and so on; players who are still equal share the place (ex aequo).
"""

from collections import defaultdict

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.db import FEDERATION_DB
from apps.tournaments.models import Tournament, TournamentResult

from .models import Ranking, RankingColumn, RankingEntry, RankingScore
from .rolling import Edition, counting
from .scoring import ranking_points, tiebreak_key


def tournament_points(tournament, position):
    return ranking_points(tournament.format, position, tournament.ranking_multiplier)


def sync_columns(ranking):
    """Make the tournament columns match the published tournaments counting towards the ranking."""
    tournaments = list(ranking.tournaments.filter(is_published=True).order_by("start_date", "pk"))
    linked = {c.tournament_id: c for c in ranking.columns.filter(tournament__isnull=False)}
    wanted = {t.pk for t in tournaments}
    for tournament_id, column in linked.items():
        if tournament_id not in wanted:
            column.delete()
    next_order = (ranking.columns.aggregate(m=Max("sort_order"))["m"] or 0) + 1
    for tournament in tournaments:
        if tournament.pk not in linked:
            RankingColumn.objects.create(
                ranking=ranking, tournament=tournament, code=tournament.column_label, sort_order=next_order
            )
            next_order += 1
    return list(ranking.columns.select_related("tournament"))


def collect_scores(ranking, columns):
    """{player_id: {column_id: points}} from imported columns and tournament results (all columns)."""
    scores = defaultdict(dict)
    imported = [c.pk for c in columns if c.tournament_id is None]
    for player_id, column_id, points in RankingScore.objects.filter(column_id__in=imported).values_list(
        "player_id", "column_id", "points"
    ):
        scores[player_id][column_id] = points

    by_tournament = {c.tournament_id: c for c in columns if c.tournament_id}
    results = TournamentResult.objects.filter(tournament_id__in=by_tournament).select_related("tournament")
    for result in results.prefetch_related("players"):
        column = by_tournament[result.tournament_id]
        points = tournament_points(result.tournament, result.position)
        for player in result.players.all():
            # A player listed twice in one tournament keeps the better place.
            scores[player.pk][column.pk] = max(points, scores[player.pk].get(column.pk, 0))
    return scores


def league_columns(columns):
    return {c.pk for c in columns if c.tournament_id and c.tournament.category == Tournament.Category.LEAGUE}


def counted_scores(player_scores, counted, leagues):
    """The points that count: only counted columns, and of the local leagues only the best one."""
    result = {column_id: points for column_id, points in player_scores.items() if column_id in counted and points}
    league_scores = sorted(((p, column_id) for column_id, p in result.items() if column_id in leagues), reverse=True)
    for _points, column_id in league_scores[1:]:
        del result[column_id]
    return result


def counted_columns(ranking, columns, scores, today=None):
    """Ids of the columns that count today (all of them, unless the ranking is rolling)."""
    if not ranking.is_rolling:
        return {c.pk for c in columns}
    with_points = {column_id for player_scores in scores.values() for column_id, p in player_scores.items() if p}
    editions = [Edition(c.pk, c.edition_series, c.edition_date, c.pk in with_points) for c in columns]
    scheduled = Tournament.objects.filter(is_published=True).exclude(series="").values_list("series", "start_date")
    return counting(editions, today or timezone.localdate(), list(scheduled))


@transaction.atomic(using=FEDERATION_DB)
def recalculate_ranking(ranking: Ranking, today=None):
    """Rebuild the entries of an automatic ranking."""
    if ranking.mode != Ranking.Mode.AUTOMATIC:
        return
    columns = sync_columns(ranking)
    scores = collect_scores(ranking, columns)
    counted = counted_columns(ranking, columns, scores, today)
    for column in columns:
        if column.is_counted != (column.pk in counted):
            column.is_counted = column.pk in counted
            RankingColumn.objects.filter(pk=column.pk).update(is_counted=column.is_counted)
    leagues = league_columns(columns)

    previous = {
        player_id: (pos, prev)
        for player_id, pos, prev in RankingEntry.objects.filter(ranking=ranking).values_list(
            "player_id", "position", "previous_position"
        )
    }
    rows = []
    for player_id, player_scores in scores.items():
        points = list(counted_scores(player_scores, counted, leagues).values())
        if points:
            rows.append((tiebreak_key(sum(points), points), player_id, points))
    rows.sort(key=lambda row: row[0])

    entries = []
    position, last_key = 0, None
    for index, (key, player_id, points) in enumerate(rows, start=1):
        if key != last_key:
            position, last_key = index, key
        old_position, old_previous = previous.get(player_id, (None, None))
        # Keep the last real movement when a recalculation does not change the place.
        # A player already in the ranking without any history (e.g. imported) gets "no change".
        if old_position == position and old_previous is not None:
            previous_position = old_previous
        else:
            previous_position = old_position
        entries.append(
            RankingEntry(
                ranking=ranking,
                player_id=player_id,
                position=position,
                previous_position=previous_position,
                points=-key[0],
                tournaments_played=len(points),
            )
        )

    RankingEntry.objects.filter(ranking=ranking).delete()
    RankingEntry.objects.bulk_create(entries)
    # Imported points stay as they are; points of tournament columns are rebuilt from the results.
    tournament_columns = {c.pk for c in columns if c.tournament_id}
    RankingScore.objects.filter(column_id__in=tournament_columns).delete()
    RankingScore.objects.bulk_create(
        RankingScore(player_id=player_id, column_id=column_id, points=points)
        for player_id, player_scores in scores.items()
        for column_id, points in player_scores.items()
        if points and column_id in tournament_columns
    )
    Ranking.objects.filter(pk=ranking.pk).update(updated_at=timezone.now())


def recalculate_all(today=None):
    for ranking in Ranking.objects.filter(mode=Ranking.Mode.AUTOMATIC):
        recalculate_ranking(ranking, today)


def recalculate_for(tournament):
    for ranking in Ranking.objects.filter(mode=Ranking.Mode.AUTOMATIC, tournaments=tournament):
        recalculate_ranking(ranking)
