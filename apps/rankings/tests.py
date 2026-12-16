from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.players.models import Player
from apps.tournaments.models import Tournament, TournamentResult

from .models import Ranking, RankingColumn, RankingEntry, RankingScore
from .scoring import base_points, detect_rules, places_for_points, ranking_points, round_points
from .services import recalculate_ranking


class ScoringTableTests(TestCase):
    def test_points_match_published_rankings(self):
        # Checked against the rankings on molkky.pl (September 2026).
        self.assertEqual(ranking_points("singles", 3, Decimal("1.5")), 105)  # IMP 2026, 3rd place
        self.assertEqual(ranking_points("singles", 1, Decimal("1.5")), 150)  # IMP 2026 winner
        self.assertEqual(ranking_points("doubles", 3, Decimal("1.5")), 83)  # DHMP 2026: 82.5 → 83
        self.assertEqual(ranking_points("singles", 4, Decimal("0.25")), 16)  # MIXT: 16.25 → 16
        self.assertEqual(ranking_points("teams", 2, Decimal("0.25")), 11)  # KMP: 11.25 → 11
        self.assertEqual(ranking_points("singles", 1, Decimal("0.25")), 25)  # LIGA

    def test_place_ranges(self):
        self.assertEqual(base_points("singles", 27), 18)
        self.assertEqual(base_points("singles", 35), 12)
        self.assertEqual(base_points("doubles", 60), 1)
        self.assertEqual(base_points("triples", 38), 1)
        self.assertEqual(base_points("teams", 31), 1)
        self.assertEqual(base_points("singles", 500), 1)

    def test_places_from_points(self):
        self.assertEqual(places_for_points("singles", Decimal("1.0"), 100), (1, 1))
        self.assertEqual(places_for_points("singles", Decimal("1.0"), 40), (9, 10))
        self.assertEqual(places_for_points("doubles", Decimal("1.5"), 83), (3, 3))
        self.assertEqual(places_for_points("doubles", Decimal("1.0"), 1), (57, None))  # 57th and lower
        self.assertIsNone(places_for_points("singles", Decimal("1.0"), 7))

    def test_detect_rules(self):
        self.assertEqual(detect_rules([128, 98, 83, 68]), ("doubles", Decimal("1.50")))  # DHMP
        self.assertEqual(detect_rules([105, 83, 60]), ("triples", Decimal("1.50")))  # TMP
        self.assertEqual(detect_rules([16, 11, 9]), ("teams", Decimal("0.25")))  # KMP
        self.assertIsNone(detect_rules([99, 7]))

    def test_halves_round_up(self):
        self.assertEqual(round_points(Decimal("4.5")), 5)
        self.assertEqual(round_points(Decimal("4.49")), 4)


class RankingTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.ranking = Ranking.objects.create(name="Test")
        self.a, self.b, self.c, self.d = (Player.objects.create(first_name=n, last_name="X") for n in "ABCD")

    def add_tournament(self, *placements, days_ago=10, fmt="singles", multiplier="1.0", **fields):
        t = Tournament.objects.create(
            name=f"T{days_ago}",
            city="Warszawa",
            start_date=timezone.localdate() - timedelta(days=days_ago),
            format=fmt,
            ranking_multiplier=Decimal(multiplier),
            **fields,
        )
        t.rankings.add(self.ranking)
        t.save()  # ParentalManyToManyField is written on save()
        for position, players in enumerate(placements, start=1):
            if players:
                result = TournamentResult.objects.create(tournament=t, position=position)
                result.players.set(players)
                result.save()
        return t

    def entries(self):
        return {e.player.first_name: (e.position, e.points, e.tournaments_played) for e in self.ranking.entries.all()}


class RankingCalculationTests(RankingTestCase):

    def test_points_by_format_and_multiplier(self):
        self.add_tournament([self.a, self.b], [self.c, self.d], fmt="doubles", multiplier="1.5", days_ago=10)
        self.add_tournament([self.c], [self.a], days_ago=5)
        recalculate_ranking(self.ranking)
        # Doubles ×1.5: 85 → 128 (127.5), 65 → 98 (97.5). Singles ×1.0: 100, 85.
        self.assertEqual(self.entries()["A"], (1, 213, 2))
        self.assertEqual(self.entries()["C"], (2, 198, 2))
        self.assertEqual(self.entries()["B"][1], 128)
        self.assertEqual(self.entries()["D"][1], 98)
        # Each tournament got a column.
        self.assertEqual(self.ranking.columns.count(), 2)

    def test_ties_broken_by_best_single_result(self):
        # A: 100 (one win); B: 50 + 50 – equal totals, A has the better single result.
        self.add_tournament([self.a], days_ago=10, multiplier="1.0")
        self.add_tournament([self.b], days_ago=8, multiplier="0.5")
        self.add_tournament([self.b], days_ago=6, multiplier="0.5")
        recalculate_ranking(self.ranking)
        self.assertEqual((self.entries()["A"][0], self.entries()["B"][0]), (1, 2))

    def test_identical_results_share_a_place(self):
        self.add_tournament([self.a, self.b], [self.c], fmt="doubles")
        recalculate_ranking(self.ranking)
        entries = self.entries()
        self.assertEqual((entries["A"][0], entries["B"][0], entries["C"][0]), (1, 1, 3))

    def test_only_the_best_league_counts(self):
        league = {"category": Tournament.Category.LEAGUE}
        self.add_tournament([self.a], days_ago=10, multiplier="0.25", **league)  # 25
        self.add_tournament([self.b], [self.a], days_ago=8, multiplier="0.25", **league)  # 21 (85×0.25)
        recalculate_ranking(self.ranking)
        self.assertEqual(self.entries()["A"][1:], (25, 1))

    def test_imported_columns_are_kept(self):
        column = RankingColumn.objects.create(ranking=self.ranking, code="GP1 2025", sort_order=-1)
        RankingEntry.objects.create(ranking=self.ranking, player=self.d, position=1, points=300)
        RankingScore.objects.create(player=self.d, column=column, points=300)
        self.add_tournament([self.a], [self.d], days_ago=5)
        recalculate_ranking(self.ranking)
        self.assertEqual(self.entries()["D"], (1, 385, 2))
        codes = [c.code for c in self.ranking.columns.all()]
        self.assertEqual(len(codes), 2)
        self.assertEqual(codes[0], "GP1 2025")  # imported columns stay before tournament columns

    def test_unlinked_tournament_column_is_removed(self):
        t = self.add_tournament([self.a])
        recalculate_ranking(self.ranking)
        t.rankings.remove(self.ranking)
        t.save()
        recalculate_ranking(self.ranking)
        self.assertFalse(self.ranking.columns.exists())
        self.assertFalse(self.ranking.entries.exists())

    def test_deleted_tournament_takes_its_column(self):
        t = self.add_tournament([self.a])
        recalculate_ranking(self.ranking)
        t.delete()
        recalculate_ranking(self.ranking)
        self.assertFalse(self.ranking.columns.exists())
        self.assertFalse(self.ranking.entries.exists())

    def test_movement_is_kept_when_nothing_changes(self):
        self.add_tournament([self.a], [self.b], days_ago=10)
        recalculate_ranking(self.ranking)
        self.add_tournament([self.b], [self.c], [self.a], days_ago=5)
        recalculate_ranking(self.ranking)
        b = self.ranking.entries.get(player=self.b)
        self.assertEqual((b.position, b.previous_position, b.movement), (1, 2, 1))
        recalculate_ranking(self.ranking)  # no new results – entries are rebuilt
        self.assertEqual(self.ranking.entries.get(player=self.b).movement, 1)

    def test_existing_players_are_not_marked_new(self):
        self.add_tournament([self.a], [self.b], days_ago=10)
        recalculate_ranking(self.ranking)
        RankingEntry.objects.filter(ranking=self.ranking).update(previous_position=None)  # e.g. imported
        self.add_tournament([self.c], days_ago=5)
        recalculate_ranking(self.ranking)
        # A and C share 1st place (100 each), B drops from 2nd to 3rd, C is really new.
        movements = {e.player.first_name: e.movement for e in self.ranking.entries.all()}
        self.assertEqual(movements, {"A": 0, "B": -1, "C": None})

    def test_manual_ranking_is_not_touched(self):
        self.ranking.mode = Ranking.Mode.MANUAL
        self.ranking.save()
        self.add_tournament([self.a])
        recalculate_ranking(self.ranking)
        self.assertFalse(self.ranking.entries.exists())


class RollingRankingTests(RankingTestCase):
    """PRM: cyclic tournaments count until the next edition, others for a year."""

    def counted(self):
        return set(self.ranking.columns.filter(is_counted=True).values_list("tournament__name", flat=True))

    def test_series_from_code(self):
        from .rolling import series_from_code

        self.assertEqual([series_from_code(c) for c in ["GP1 2026", "CzMP\n2025", "LIGA"]], ["GP1", "CzMP", ""])

    def test_next_edition_replaces_the_previous_one(self):
        self.ranking.is_rolling = True
        self.ranking.save()
        self.add_tournament([self.a], days_ago=300, series="GP1")
        self.add_tournament([self.b], days_ago=5, series="GP1")
        recalculate_ranking(self.ranking)
        self.assertEqual(self.counted(), {"T5"})
        self.assertEqual(set(self.entries()), {"B"})
        # A's points are kept (for the player's history), they just don't count.
        self.assertTrue(RankingScore.objects.filter(player=self.a).exists())

    def test_season_ranking_counts_everything(self):
        self.add_tournament([self.a], days_ago=300, series="GP1")
        self.add_tournament([self.b], days_ago=5, series="GP1")
        recalculate_ranking(self.ranking)
        self.assertEqual(set(self.entries()), {"A", "B"})

    def test_one_year_limit(self):
        self.ranking.is_rolling = True
        self.ranking.save()
        self.add_tournament([self.a], days_ago=370)  # one-off, older than a year
        self.add_tournament([self.b], days_ago=360)
        self.add_tournament([self.c], days_ago=380, series="IMP")  # cyclic, no next edition planned
        self.add_tournament([self.d], days_ago=375, series="GP2")  # cyclic, next edition in the calendar
        Tournament.objects.create(
            name="GP2 next", city="Tczew", series="GP2", start_date=timezone.localdate() + timedelta(days=20)
        )
        recalculate_ranking(self.ranking)
        self.assertEqual(set(self.entries()), {"B", "D"})

    def test_dropped_out_tournament_stays_on_the_player_page(self):
        self.ranking.is_rolling = True
        self.ranking.save()
        old = RankingColumn.objects.create(
            ranking=self.ranking, code="GP1 2025", series="GP1", played_on=timezone.localdate() - timedelta(days=300),
            format="singles", multiplier=Decimal("1.00"),
        )
        RankingScore.objects.create(player=self.a, column=old, points=100)
        self.add_tournament([self.b], [self.a], days_ago=5, series="GP1")
        recalculate_ranking(self.ranking)
        self.assertFalse(RankingColumn.objects.get(pk=old.pk).is_counted)
        self.assertEqual(self.entries()["A"][1], 85)  # only the new GP1 counts
        page = self.client.get(self.ranking.get_absolute_url())
        self.assertNotContains(page, "GP1 2025")
        history = self.client.get(self.a.get_absolute_url()).context["history"]
        self.assertEqual([(h["code"], h["first"]) for h in history], [("GP1 2025", 1)])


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
        self.assertEqual([c.code for c in ranking.columns.all()], ["GP1 2026", "IMP 2026"])
        entries = list(ranking.entries.select_related("player"))
        self.assertEqual([(e.position, e.player.full_name, e.points) for e in entries][0], (1, "Kamil Sajkowski", 185))
        self.assertEqual(entries[1].player, existing)  # matched despite case and Polish letters
        self.assertEqual((entries[2].player.first_name, entries[2].player.last_name), ("Jagadish", "Talkad Subbegowda"))
        self.assertEqual([e.tournaments_played for e in entries], [2, 1, 1])
        self.assertEqual(RankingScore.objects.filter(column__ranking=ranking).count(), 4)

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

    def test_player_page_shows_places_from_imported_points(self):
        from apps.rankings.importers import import_ranking, parse_table, read_html

        ranking = Ranking(name="PRM", slug="prm")
        import_ranking(parse_table(read_html(self.HTML)), ranking)
        # The best result in a column is a win: GP1 tops at 85 → doubles ×1.0, IMP at 100 → singles ×1.0.
        self.assertEqual(ranking.columns.get(code="GP1 2026").format, "doubles")
        self.assertEqual(ranking.columns.get(code="IMP 2026").format, "singles")
        response = self.client.get(Player.objects.get(last_name="Sajkowski").get_absolute_url())
        self.assertEqual((response.context["tournament_count"], response.context["medals"]), (2, 2))
        self.assertEqual([(h["code"], h["first"]) for h in response.context["history"]], [("IMP 2026", 1), ("GP1 2026", 1)])
        response = self.client.get(Player.objects.get(last_name="Talkad Subbegowda").get_absolute_url())
        self.assertEqual([(h["first"], h["last"]) for h in response.context["history"]], [(9, 10)])  # 40 pts
        self.assertEqual(response.context["medals"], 0)
