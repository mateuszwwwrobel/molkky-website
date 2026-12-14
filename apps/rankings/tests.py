from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.players.models import Player
from apps.tournaments.models import Tournament, TournamentResult

from .models import Ranking
from .services import recalculate_ranking


class RankingCalculationTests(TestCase):
    databases = "__all__"

    def setUp(self):
        self.ranking = Ranking.objects.create(name="Test", points_table="10, 6, 4", participation_points=1)
        self.a, self.b, self.c, self.d = (Player.objects.create(first_name=n, last_name="X") for n in "ABCD")

    def add_tournament(self, *placements, days_ago=10):
        t = Tournament.objects.create(
            name=f"T{days_ago}", city="Warszawa", start_date=timezone.localdate() - timedelta(days=days_ago)
        )
        t.rankings.add(self.ranking)
        t.save()  # ParentalManyToManyField is written on save()
        for position, players in enumerate(placements, start=1):
            result = TournamentResult.objects.create(tournament=t, position=position)
            result.players.set(players)
            result.save()
        return t

    def entries(self):
        return {e.player.first_name: (e.position, e.points, e.tournaments_played) for e in self.ranking.entries.all()}

    def test_points_from_table_and_participation(self):
        self.add_tournament([self.a, self.b], [self.c], [self.d], days_ago=10)
        self.add_tournament([self.c], [self.a], [self.b], [self.d], days_ago=5)
        recalculate_ranking(self.ranking)
        # A: 10 + 6, B: 10 + 4, C: 6 + 10, D: 4 + 1 (4th place is below the table)
        self.assertEqual(self.entries()["A"], (1, 16, 2))
        self.assertEqual(self.entries()["B"][1], 14)
        self.assertEqual(self.entries()["C"][1], 16)
        self.assertEqual(self.entries()["D"][1], 5)

    def test_equal_points_share_a_place(self):
        self.add_tournament([self.a, self.b], [self.c])
        recalculate_ranking(self.ranking)
        entries = self.entries()
        self.assertEqual(entries["A"][0], 1)
        self.assertEqual(entries["B"][0], 1)
        self.assertEqual(entries["C"][0], 3)

    def test_best_results_limit(self):
        self.ranking.best_results = 1
        self.ranking.save()
        self.add_tournament([self.a], [self.b], days_ago=10)
        self.add_tournament([self.b], [self.a], days_ago=5)
        recalculate_ranking(self.ranking)
        self.assertEqual(self.entries()["A"][1], 10)
        self.assertEqual(self.entries()["A"][2], 2)  # both tournaments still counted as played

    def test_movement_is_kept_when_nothing_changes(self):
        self.add_tournament([self.a], [self.b], days_ago=10)
        recalculate_ranking(self.ranking)
        self.add_tournament([self.b], [self.c], [self.a], days_ago=5)
        recalculate_ranking(self.ranking)
        b = self.ranking.entries.get(player=self.b)
        self.assertEqual((b.position, b.previous_position, b.movement), (1, 2, 1))
        recalculate_ranking(self.ranking)  # no new results – entries are rebuilt
        self.assertEqual(self.ranking.entries.get(player=self.b).movement, 1)

    def test_manual_ranking_is_not_touched(self):
        self.ranking.mode = Ranking.Mode.MANUAL
        self.ranking.save()
        self.add_tournament([self.a])
        recalculate_ranking(self.ranking)
        self.assertFalse(self.ranking.entries.exists())
