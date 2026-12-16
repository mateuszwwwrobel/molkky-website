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


class RankingImportTests(TestCase):
    databases = "__all__"

    HTML = """<html><body><p>Ranking na dzień 20.09.2026</p>
    <table><tr><th></th><th>Imię i nazwisko</th><th>SUMA</th><th>GP1 2026</th><th>IMP 2026</th></tr>
    <tr><td>1</td><td>Kamil  Sajkowski</td><td>185</td><td>85</td><td>100</td></tr>
    <tr><td>2</td><td>Łukasz Kmiecik</td><td>40</td><td>40</td><td>0</td></tr>
    <tr><td>2</td><td>Jagadish Talkad Subbegowda</td><td>40</td><td>0</td><td>40</td></tr>
    </table></body></html>"""

    def test_import_html_table(self):
        from apps.rankings.importers import import_ranking, parse_table, read_html
        from apps.rankings.models import RankingScore

        existing = Player.objects.create(first_name="łukasz", last_name="KMIECIK")
        ranking = Ranking(name="Polski Ranking Mölkky")
        created, warnings = import_ranking(parse_table(read_html(self.HTML)), ranking)
        self.assertEqual((created, warnings), (2, []))
        self.assertEqual(ranking.mode, Ranking.Mode.MANUAL)
        self.assertEqual([c.code for c in ranking.columns.all()], ["GP1 2026", "IMP 2026"])
        entries = list(ranking.entries.select_related("player"))
        self.assertEqual([(e.position, e.player.full_name, e.points) for e in entries][0], (1, "Kamil Sajkowski", 185))
        self.assertEqual(entries[1].player, existing)  # matched despite case and Polish letters
        self.assertEqual((entries[2].player.first_name, entries[2].player.last_name), ("Jagadish", "Talkad Subbegowda"))
        self.assertEqual([e.tournaments_played for e in entries], [2, 1, 1])
        self.assertEqual(RankingScore.objects.filter(entry__ranking=ranking).count(), 4)

        # Importing again replaces the entries and keeps the players.
        import_ranking(parse_table(read_html(self.HTML)), ranking)
        self.assertEqual(ranking.entries.count(), 3)
        self.assertEqual(Player.objects.count(), 3)

    def test_csv_and_total_check(self):
        from apps.rankings.importers import parse_table, read_csv

        table = parse_table(read_csv("miejsce;zawodnik;suma;GP1\n1;Anna Nowak;50;45\n"))
        self.assertEqual(table.columns, ["GP1"])
        self.assertEqual(len(table.warnings), 1)

    def test_ranking_page_shows_tournament_columns(self):
        from apps.rankings.importers import import_ranking, parse_table, read_html

        ranking = Ranking(name="PRM", slug="prm")
        import_ranking(parse_table(read_html(self.HTML)), ranking)
        response = self.client.get(ranking.get_absolute_url())
        self.assertContains(response, "GP1 2026")
        self.assertContains(response, "Jagadish Talkad Subbegowda")
        self.assertNotContains(response, "bg-sky-50")  # no "new" badges without history
