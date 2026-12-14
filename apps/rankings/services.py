"""Ranking calculation.

The official PFM rules are not defined yet. The provisional rule is:
every player in a team gets the points for the team's place from the ranking's points table
(or the participation points below the table), and a player's score is the sum of their
best N results (or all results). Replace `score_results` when the real rules are known.
"""

from collections import defaultdict

from django.db import transaction
from django.utils import timezone

from apps.core.db import FEDERATION_DB
from apps.tournaments.models import TournamentResult

from .models import Ranking, RankingEntry


def score_results(ranking, results):
    """Return {player_id: (points, tournaments_played)} for the given results."""
    per_player = defaultdict(list)
    for result in results:
        points = ranking.points_for_position(result.position)
        for player in result.players.all():
            per_player[player.pk].append(points)

    scores = {}
    for player_id, points in per_player.items():
        counted = sorted(points, reverse=True)
        if ranking.best_results:
            counted = counted[: ranking.best_results]
        scores[player_id] = (sum(counted), len(points))
    return scores


@transaction.atomic(using=FEDERATION_DB)
def recalculate_ranking(ranking: Ranking):
    """Rebuild the entries of an automatic ranking from tournament results."""
    if ranking.mode != Ranking.Mode.AUTOMATIC:
        return

    results = (
        TournamentResult.objects.filter(tournament__rankings=ranking, tournament__is_published=True)
        .select_related("tournament")
        .prefetch_related("players")
    )
    scores = score_results(ranking, results)
    # player_id -> (position, previous_position) before this recalculation
    previous = {
        player_id: (pos, prev)
        for player_id, pos, prev in RankingEntry.objects.filter(ranking=ranking).values_list(
            "player_id", "position", "previous_position"
        )
    }

    ordered = sorted(scores.items(), key=lambda item: -item[1][0])
    entries = []
    position = 0
    last_points = None
    for index, (player_id, (points, played)) in enumerate(ordered, start=1):
        if points != last_points:  # players with equal points share a place (1, 2, 2, 4…)
            position = index
            last_points = points
        old_position, old_previous = previous.get(player_id, (None, None))
        # Keep the last real movement when a recalculation does not change the place.
        previous_position = old_previous if old_position == position else old_position
        entries.append(
            RankingEntry(
                ranking=ranking,
                player_id=player_id,
                position=position,
                previous_position=previous_position,
                points=points,
                tournaments_played=played,
            )
        )

    RankingEntry.objects.filter(ranking=ranking).delete()
    RankingEntry.objects.bulk_create(entries)
    Ranking.objects.filter(pk=ranking.pk).update(updated_at=timezone.now())


def recalculate_all():
    for ranking in Ranking.objects.filter(mode=Ranking.Mode.AUTOMATIC):
        recalculate_ranking(ranking)
