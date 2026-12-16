import time
from datetime import timedelta

from django.core import mail, signing
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from apps.players.models import Player

from .forms import FORM_SALT
from .models import Registration, Tournament
from .services import PlayerEntry, register_team


def entries(*names):
    return [PlayerEntry(*name.split()) for name in names]


class RegistrationServiceTests(TestCase):
    databases = "__all__"

    def setUp(self):
        self.tournament = Tournament.objects.create(
            name="Puchar",
            city="Kraków",
            start_date=timezone.localdate() + timedelta(days=14),
            format=Tournament.Format.DOUBLES,
            registration_open=True,
            max_teams=1,
        )

    def register(self, *names, **kwargs):
        return register_team(
            tournament=self.tournament, players=entries(*names), contact_email="kapitan@example.com", **kwargs
        )

    def test_register_doubles_team(self):
        reg = self.register("Anna Nowak", "Piotr Król", team_name="Kołki")
        self.assertEqual(reg.status, Registration.Status.PENDING)
        self.assertEqual(reg.player_names, "Anna Nowak, Piotr Król")
        self.assertEqual(reg.display_name, "Kołki")

    def test_confirmation_email(self):
        self.register("Anna Nowak", "Piotr Król")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["kapitan@example.com"])
        self.assertIn("Anna Nowak", mail.outbox[0].body)

    def test_links_players_from_the_register(self):
        anna = Player.objects.create(first_name="Anna", last_name="Nowak")
        reg = self.register("anna NOWAK", "Piotr Król")
        linked = {p.full_name: p.player for p in reg.players.all()}
        self.assertEqual(linked["anna NOWAK"], anna)
        self.assertIsNone(linked["Piotr Król"])

    def test_wrong_team_size_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.register("Anna Nowak")

    def test_player_cannot_register_twice(self):
        self.tournament.max_teams = None
        self.tournament.save()
        self.register("Anna Nowak", "Łukasz Król")
        with self.assertRaisesMessage(ValidationError, "łukasz KRÓL"):
            self.register("Ewa Mazur", "łukasz KRÓL")

    def test_full_tournament_goes_to_waiting_list(self):
        self.register("Anna Nowak", "Piotr Król")
        reg = self.register("Ewa Mazur", "Jan Wróbel")
        self.assertEqual(reg.status, Registration.Status.WAITLIST)

    def test_cancelled_registration_frees_the_players(self):
        reg = self.register("Anna Nowak", "Piotr Król")
        reg.status = Registration.Status.CANCELLED
        reg.save()
        self.assertEqual(self.register("Anna Nowak", "Piotr Król").status, Registration.Status.PENDING)

    def test_closed_registration(self):
        self.tournament.registration_open = False
        self.tournament.save()
        with self.assertRaises(ValidationError):
            self.register("Anna Nowak", "Piotr Król")


class RegistrationFormViewTests(TestCase):
    databases = "__all__"

    def setUp(self):
        self.tournament = Tournament.objects.create(
            name="Puchar",
            city="Kraków",
            start_date=timezone.localdate() + timedelta(days=14),
            format=Tournament.Format.DOUBLES,
            registration_open=True,
        )
        self.url = reverse("tournaments:register", args=[self.tournament.slug])

    def form_data(self, started=None, **extra):
        data = {
            "team_name": "Kołki",
            "player_0_first_name": "Anna",
            "player_0_last_name": "Nowak",
            "player_1_first_name": "Piotr",
            "player_1_last_name": "Król",
            "contact_email": "kapitan@example.com",
            "consent": "on",
            "website": "",
            "started": signing.dumps(started or time.time() - 60, salt=FORM_SALT),
        }
        data.update(extra)
        return data

    def test_detail_page_shows_the_form_without_login(self):
        response = self.client.get(self.tournament.get_absolute_url())
        self.assertContains(response, 'name="player_1_last_name"')

    def test_register_without_account(self):
        response = self.client.post(self.url, self.form_data())
        self.assertRedirects(response, self.tournament.get_absolute_url())
        self.assertTrue(Registration.objects.filter(team_name="Kołki").exists())

    def test_htmx_returns_the_confirmation_fragment(self):
        response = self.client.post(self.url, self.form_data(), headers={"HX-Request": "true"})
        self.assertNotContains(response, "<html")
        self.assertContains(response, "kapitan@example.com")

    def test_consent_is_required(self):
        response = self.client.post(self.url, self.form_data(consent=""))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Registration.objects.exists())

    def test_honeypot_blocks_bots(self):
        self.client.post(self.url, self.form_data(website="http://spam.example"))
        self.assertFalse(Registration.objects.exists())

    def test_too_fast_submission_is_rejected(self):
        self.client.post(self.url, self.form_data(started=time.time()))
        self.assertFalse(Registration.objects.exists())

    def test_half_filled_player_row_is_an_error(self):
        data = self.form_data(player_1_last_name="")
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Registration.objects.exists())


class TournamentListTests(TestCase):
    databases = "__all__"

    def test_upcoming_and_archive(self):
        today = timezone.localdate()
        Tournament.objects.create(name="Przyszły", city="Gdańsk", start_date=today + timedelta(days=3))
        Tournament.objects.create(name="Miniony", city="Gdańsk", start_date=today - timedelta(days=3))
        url = reverse("tournaments:list")
        self.assertContains(self.client.get(url), "Przyszły")
        self.assertNotContains(self.client.get(url), "Miniony")
        self.assertContains(self.client.get(url, {"when": "past"}), "Miniony")
        partial = self.client.get(url, {"q": "gdańsk"}, headers={"HX-Request": "true"})
        self.assertNotContains(partial, "<html")


class MembersEarlyRegistrationTests(TestCase):
    databases = "__all__"

    def setUp(self):
        from apps.players.models import Membership

        now = timezone.now()
        self.tournament = Tournament.objects.create(
            name="Puchar Członków",
            city="Poznań",
            start_date=timezone.localdate() + timedelta(days=30),
            format=Tournament.Format.DOUBLES,
            registration_open=True,
            members_registration_opens=now - timedelta(days=1),
            registration_opens=now + timedelta(days=3),
        )
        year = self.tournament.membership_year
        self.anna = Player.objects.create(first_name="Anna", last_name="Nowak")
        self.lukasz = Player.objects.create(first_name="Łukasz", last_name="Król")
        self.ewa = Player.objects.create(first_name="Ewa", last_name="Mazur")
        Membership.objects.create(player=self.anna, year=year)
        Membership.objects.create(player=self.lukasz, year=year)
        Membership.objects.create(player=self.ewa, year=year - 1)  # only last year's fee

    def register(self, *names):
        return register_team(
            tournament=self.tournament, players=entries(*names), contact_email="kapitan@example.com"
        )

    def test_phases(self):
        now = timezone.now()
        t = self.tournament
        self.assertEqual(t.registration_phase(now - timedelta(days=2)), Tournament.Phase.NOT_YET)
        self.assertEqual(t.registration_phase(now), Tournament.Phase.MEMBERS)
        self.assertEqual(t.registration_phase(now + timedelta(days=4)), Tournament.Phase.OPEN)

    def test_members_can_register_early(self):
        reg = self.register("anna NOWAK", "ŁUKASZ król")  # case and Polish letters don't matter
        self.assertTrue(reg.is_early)
        self.assertEqual({p.player for p in reg.players.all()}, {self.anna, self.lukasz})

    def test_membership_must_be_for_the_tournament_year(self):
        with self.assertRaisesMessage(ValidationError, "Ewa Mazur"):
            self.register("Anna Nowak", "Ewa Mazur")

    def test_unknown_player_is_not_a_member(self):
        with self.assertRaisesMessage(ValidationError, "Jan Kowalski"):
            self.register("Anna Nowak", "Jan Kowalski")

    def test_namesake_with_membership_counts(self):
        from apps.players.models import Membership

        other_anna = Player.objects.create(first_name="Anna", last_name="Nowak", city="Gdańsk")
        Membership.objects.filter(player=self.anna).delete()
        Membership.objects.create(player=other_anna, year=self.tournament.membership_year)
        reg = self.register("Anna Nowak", "Łukasz Król")
        self.assertEqual(reg.players.get(first_name="Anna").player, other_anna)

    def test_one_member_rule(self):
        self.tournament.early_registration_rule = Tournament.EarlyRule.ONE_MEMBER
        self.tournament.save()
        reg = self.register("Anna Nowak", "Jan Kowalski")
        self.assertTrue(reg.is_early)
        with self.assertRaises(ValidationError):
            self.register("Ewa Mazur", "Jan Nowy")

    def test_everyone_can_register_after_the_members_window(self):
        self.tournament.registration_opens = timezone.now() - timedelta(minutes=1)
        self.tournament.save()
        reg = self.register("Jan Kowalski", "Ewa Mazur")
        self.assertFalse(reg.is_early)

    def test_closed_before_the_members_window(self):
        self.tournament.members_registration_opens = timezone.now() + timedelta(days=1)
        self.tournament.save()
        with self.assertRaises(ValidationError):
            self.register("Anna Nowak", "Łukasz Król")

    def test_window_dates_are_validated(self):
        self.tournament.registration_opens = None
        with self.assertRaises(ValidationError):
            self.tournament.full_clean()

    @translation.override("pl")  # earlier requests to /en/ leave English active in this thread
    def test_form_in_the_members_window(self):
        url = reverse("tournaments:register", args=[self.tournament.slug])
        page = self.client.get(self.tournament.get_absolute_url())
        self.assertContains(page, "Wcześniejsze zapisy dla członków PFM")
        data = {
            "player_0_first_name": "Anna",
            "player_0_last_name": "Nowak",
            "player_1_first_name": "Jan",
            "player_1_last_name": "Kowalski",
            "contact_email": "kapitan@example.com",
            "consent": "on",
            "started": signing.dumps(time.time() - 60, salt=FORM_SALT),
        }
        response = self.client.post(url, data)
        self.assertContains(response, "Jan Kowalski", status_code=400)
        data["player_1_first_name"], data["player_1_last_name"] = "Łukasz", "Król"
        self.assertRedirects(self.client.post(url, data), self.tournament.get_absolute_url())


def make_xlsx(rows):
    import io

    from openpyxl import Workbook

    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    buffer.name = "wyniki.xlsx"
    return buffer


class ResultsImportTests(TestCase):
    databases = "__all__"

    def setUp(self):
        from decimal import Decimal

        from apps.rankings.models import Ranking

        self.ranking = Ranking.objects.create(name="PRM", slug="prm")
        self.tournament = Tournament.objects.create(
            name="Deblowe Mistrzostwa Polski",
            short_name="DMP 2026",
            city="Żywiec",
            start_date=timezone.localdate() - timedelta(days=3),
            format=Tournament.Format.DOUBLES,
            ranking_multiplier=Decimal("1.5"),
        )
        self.tournament.rankings.add(self.ranking)
        self.tournament.save()
        self.kamil = Player.objects.create(first_name="Kamil", last_name="Sajkowski")
        self.rows = [
            ["Wyniki DMP 2026"],
            ["Miejsce", "Nazwa drużyny", "Zawodnik 1", "Zawodnik 2"],
            [1, "Zakręgleni", "kamil SAJKOWSKI", "Marcin Henkelman"],
            ["2.", "HuBa", "Hubert Pyzikiewicz", "Bartosz Michałowski"],
            ["3-4", "", "Łukasz Kmiecik, Mariusz Kordecki", None],
            [None, None, None, None],
        ]

    def test_read_and_preview(self):
        from .results_import import preview, read_results

        rows = read_results(make_xlsx(self.rows))
        self.assertEqual([(r.place, len(r.names)) for r in rows], [(1, 2), (2, 2), (3, 2)])
        preview_rows, warnings = preview(self.tournament, rows)
        self.assertEqual(warnings, [])
        self.assertEqual([p.status for p in preview_rows[0].players], ["found", "new"])
        self.assertEqual([r.points for r in preview_rows], [128, 98, 83])  # doubles ×1.5

        Player.objects.create(first_name="Marcin", last_name="Henkelman")
        typo = read_results(make_xlsx([["Miejsce", "Zawodnik"], [1, "Marcin Henkelmann"]]))
        player = preview(self.tournament, typo)[0][0].players[0]
        self.assertEqual((player.status, player.suggestion), ("new", "Marcin Henkelman"))

    def test_wrong_file_and_team_size_warning(self):
        from .results_import import ResultsFileError, preview, read_results

        with self.assertRaises(ResultsFileError):
            read_results(make_xlsx([["Imię", "Nazwisko"], ["Jan", "Kowalski"]]))
        _rows, warnings = preview(self.tournament, read_results(make_xlsx([["Miejsce", "Zawodnik"], [1, "Jan Kowalski"]])))
        self.assertEqual(len(warnings), 1)

    def test_admin_upload_preview_and_confirm(self):
        from django.contrib.auth.models import Group
        from django.core.management import call_command

        from apps.accounts.models import User

        call_command("setup_board_group", verbosity=0)
        user = User.objects.create_user(email="zarzad@example.com", password="x")
        user.groups.add(Group.objects.get(name="Zarząd PFM"))
        self.client.force_login(user)
        url = reverse("results_import:import")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(reverse("results_import:template") + f"?tournament={self.tournament.pk}").status_code, 200)

        response = self.client.post(url, {"step": "upload", "tournament": self.tournament.pk, "file": make_xlsx(self.rows)})
        self.assertContains(response, "Marcin Henkelman")
        self.assertFalse(self.tournament.results.exists())  # nothing saved before confirming

        response = self.client.post(url, {"step": "confirm"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.tournament.results.count(), 3)
        self.assertEqual(Player.objects.count(), 6)  # Kamil matched, 5 new
        entry = self.ranking.entries.get(player=self.kamil)
        self.assertEqual((entry.position, entry.points), (1, 128))
        self.assertEqual(self.ranking.columns.get().code, "DMP 2026")

    def test_import_requires_permission(self):
        from apps.accounts.models import User

        self.client.force_login(User.objects.create_user(email="nobody@example.com", password="x"))
        response = self.client.get(reverse("results_import:import"))
        self.assertNotEqual(response.status_code, 200)


class HistoryImportTests(TestCase):
    """Import from the old site: Mölkkoteka match data, PRM tables, the "Wyniki" page."""

    databases = "__all__"

    @staticmethod
    def workbook(rows):
        import io

        from openpyxl import Workbook

        wb = Workbook()
        for row in rows:
            wb.active.append(row)
        data = io.BytesIO()
        wb.save(data)
        return data.getvalue()

    def files(self):
        import json
        from datetime import datetime

        day = datetime(2026, 4, 11)
        singles = self.workbook(
            [
                ["rok", "data", "runda", "Lokalizacja", "Nawierzchnia", "faza", "Z1", "S1", "Z2", "S2"],
                [2026, day, "GP1", "Szczecin", "trawa", "F", "Sajkowski Kamil", 2, "Skołuda Miron", 1],
                [2026, day, "GP1", "Szczecin", "trawa", "3m", "Kmiecik Łukasz", 0, "Henkelman Marcin", 2],
            ]
        )
        team_day = datetime(2026, 6, 21)
        header = ["rok", "data", "runda", "Lokalizacja", "Nawierzchnia", "Format", "faza", "D1"]
        header += [f"D1 z{i}" for i in range(1, 7)] + ["S1", "D2"] + [f"D2 z{i}" for i in range(1, 7)] + ["S2"]
        team_row = [2026, team_day, "DMP", "Żywiec", "żwir", "deblowy", "F", "Lions", "Kamil Sajkowski", "Marcin Henkelman"]
        team_row += [None] * 4 + [2, "Puszczyki", "Miron Skołuda", "Łukasz Kmiecik"] + [None] * 4 + [0]
        teams = self.workbook([header, team_row])
        ranking = self.workbook(
            [
                [None, "Imię i nazwisko", "SUMA", "GP1\n2026", "DMP\n2026"],
                [1, "Kamil Sajkowski", 228, 100, 128],
                [2, "Marcin Henkelman", 203, 75, 128],
                [3, "Miron Skołuda", 183, 85, 98],
                [4, "Łukasz Kmiecik", 163, 65, 98],
            ]
        )
        podiums = json.dumps(
            [
                {
                    "content": {
                        "rendered": "<p>Mistrzostwa Polski Indywidualne 2019 (Outdoor)</p><p>Puszczykowo, 25.08.2019 r.</p>"
                        "<p>Jan Sękowski</p><p>Jukka Reinamo</p><p>Mateusz Wawrzaszek</p><p>___</p><p>Arkadiusz Piróg</p>"
                        "<p>Klubowe Mistrzostwa Polski 2025 (Outdoor)</p><p>Gołotczyzna, 26.07.2025 r.</p>"
                        "<p>ZaGRYFka Tczew (Mariusz Goeck, Łukasz Szulc)</p><p>Zakręgleni Szczecin (Kamil Sajkowski, Marcin Henkelman)</p>"
                        "<p>Puszczyki</p><p>Mölkky Puszczykowo (Miron Skołuda, Łukasz Kmiecik)</p><p>___</p><p>Dwunastka Warszawa (Jan Sękowski)</p>"
                    }
                }
            ]
        ).encode()
        return {"singles": singles, "teams": teams, "ranking": ranking, "podiums": podiums}

    def test_import(self):
        from .history_import import read_history, save_history

        history = read_history(self.files())
        summary, tournaments = save_history(history)
        self.assertEqual(set(tournaments), {"GP1 2026", "DMP 2026", "IMP 2019", "KMP 2025"})

        gp1 = tournaments["GP1 2026"]
        self.assertEqual((gp1.name, gp1.city, gp1.series, gp1.format), ("1. Runda Grand Prix Polski 2026", "Szczecin", "GP1", "singles"))
        places = [(r.place_label, r.players.get().last_name) for r in gp1.results.all()]
        self.assertEqual(places, [("1", "Sajkowski"), ("2", "Skołuda"), ("3", "Henkelman"), ("4", "Kmiecik")])

        dmp = tournaments["DMP 2026"]  # teams from the match data, places from ranking points (doubles ×1.5)
        self.assertEqual([(r.position, r.team_name, r.players.count()) for r in dmp.results.all()], [(1, "Lions", 2), (2, "Puszczyki", 2)])

        imp = tournaments["IMP 2019"]  # only on the "Wyniki" page
        self.assertEqual(str(imp.start_date), "2019-08-25")
        self.assertEqual([r.position for r in imp.results.all()], [1, 2, 3, 4])

        # Clubs from the KMP; "Puszczyki / Mölkky Puszczykowo" was split over two lines.
        sajkowski = Player.objects.get(last_name="Sajkowski")
        self.assertEqual(sajkowski.club.name, "Zakręgleni Szczecin")
        self.assertEqual(Player.objects.get(last_name="Skołuda").club.name, "Puszczyki Mölkky Puszczykowo")
        self.assertEqual(Player.objects.filter(first_name="Kamil", last_name="Sajkowski").count(), 1)

        # Simple match statistics for the profile: singles F 2:1 won, team final 2:0 won.
        self.assertEqual(
            (sajkowski.stats.singles_won, sajkowski.stats.sets_won, sajkowski.stats.sets_lost, sajkowski.stats.team_won),
            (1, 2, 1, 1),
        )
        self.assertEqual(Player.objects.get(last_name="Skołuda").stats.singles_lost, 1)
        self.assertEqual(sajkowski.stats.singles_win_rate, 100)

        # Importing again updates instead of duplicating.
        save_history(read_history(self.files()))
        self.assertEqual(Tournament.objects.count(), 4)
        self.assertEqual(gp1.results.count(), 4)

    def test_older_points_table_ranks_by_points(self):
        from .history_import import Edition, placings

        edition = Edition(2024, "IMP", format="singles")
        edition.points = {("A", "A"): 200, ("B", "B"): 150, ("C", "C"): 113, ("D", "D"): 113, ("E", "E"): 7}
        warnings = []
        result = {p.people[0][0]: (p.first, p.last) for p in placings(edition, warnings)}
        self.assertEqual(result, {"A": (1, 1), "B": (2, 2), "C": (3, 4), "D": (3, 4), "E": (5, 5)})
        self.assertTrue(warnings)

    def test_event_page(self):
        from .events_import import Event, parse_event

        text = (
            "Deblowe Halowe Mistrzostwa Polski w Mölkky 2027\n168 people viewed this event.\n"
            "Zapraszamy!\nTurniej odbędzie się na kortach w\nARRena PARK\nprzy ul. Partyzantów 59 w Bielsku-Białej.\n"
            "Maksymalna liczba drużyn:\n60\n.\nZapisy:\nI\nFaza 1\n"
            "8.12.2026 godz. 19:00 – 25.12.2026 godz. 23:59 (wyłącznie dla drużyn składających się w 100% z członków PFM)\n"
            "II Faza 26.12.2026 godz. 19:00 – 8.01.2027 godz. 23:59 (dla wszystkich)\nLista zapisanych drużyn\n"
            "Date And Time\n17-01-2027 @ 09:00\nLokalizacja\nPartyzantów 59, 43-300 Bielsko-Biała\n"
        )
        fields = parse_event(Event("Deblowe Halowe Mistrzostwa Polski w Mölkky 2027", "https://molkky.pl/x/", text))
        self.assertEqual(
            (fields["short_name"], str(fields["start_date"]), fields["city"], fields["venue"], fields["format"]),
            ("DHMP 2027", "2027-01-17", "Bielsko-Biała", "ARRena PARK", "doubles"),
        )
        self.assertEqual(fields["registration_deadline"].strftime("%d.%m.%Y %H:%M"), "08.01.2027 23:59")
        self.assertEqual(fields["early_registration_rule"], Tournament.EarlyRule.ALL_MEMBERS)
        self.assertIn("molkky.pl/x/", fields["description"])


class StandingsTests(TestCase):
    """Medal table and Grand Prix season classification."""

    databases = "__all__"

    def setUp(self):
        from .models import TournamentResult

        self.players = {n: Player.objects.create(first_name=n, last_name="Test") for n in "ABCDEF"}
        start = timezone.localdate().replace(year=2025, month=4, day=1)
        # Five GP rounds; A plays all five (the worst one is dropped), B plays four.
        places = {
            1: "ABCDEF",
            2: "BACDEF",
            3: "ABCDEF",
            4: "BACDEF",
            5: "CDEFA",
        }
        for round_no, order in places.items():
            t = Tournament.objects.create(
                name=f"GP{round_no}", city="X", start_date=start + timedelta(days=30 * round_no), series=f"GP{round_no}",
                format=Tournament.Format.SINGLES,
            )
            for position, name in enumerate(order, 1):
                self.result(t, position, name)
        champs = Tournament.objects.create(
            name="IMP", city="Y", start_date=start, category=Tournament.Category.CHAMPIONSHIP, format=Tournament.Format.SINGLES
        )
        self.result(champs, 1, "F")
        self.result(champs, 3, "E", position_to=4)

    def result(self, tournament, position, name, **kwargs):
        from .models import TournamentResult

        result = TournamentResult(tournament=tournament, position=position, **kwargs)
        result.players = [self.players[name]]
        result.save()

    def test_gp_classification(self):
        from .standings import gp_classification, gp_seasons

        self.assertEqual(gp_seasons(), [2025])
        rounds, table = gp_classification(2025)
        self.assertEqual(len(rounds), 5)
        a = next(r for r in table if r.player.first_name == "A")
        # A: 100, 85, 100, 85, 60 – the 60 (5th place) does not count.
        self.assertEqual(a.total, 370)
        self.assertFalse(a.cells[4][2])
        self.assertEqual(table[0].player.first_name, "A")
        b = next(r for r in table if r.player.first_name == "B")
        self.assertEqual(b.total, 85 + 100 + 85 + 100)  # played four rounds – all count
        self.assertEqual(b.position, 1 if b.total > a.total else 2)

    def test_medal_table(self):
        from .standings import medal_table

        table = {r.player.first_name: r for r in medal_table()}
        self.assertEqual((table["A"].gold, table["A"].silver), (2, 2))
        self.assertEqual(table["E"].bronze, 1)  # GP5; the shared 3rd–4th place at the IMP is no medal
        champions = medal_table("championships")
        self.assertEqual([r.player.first_name for r in champions], ["F"])

    def test_pages(self):
        self.assertEqual(self.client.get(reverse("tournaments:medals")).status_code, 200)
        self.assertRedirects(
            self.client.get(reverse("tournaments:grand_prix")), reverse("tournaments:grand_prix_season", args=[2025])
        )
        response = self.client.get(reverse("tournaments:grand_prix_season", args=[2025]))
        self.assertContains(response, "A Test")
        self.assertEqual(self.client.get(reverse("tournaments:grand_prix_season", args=[2019])).status_code, 404)


class RegistrationStatusTests(TestCase):
    """Organizers confirm / cancel registrations in the CMS; the teams get e-mails."""

    databases = "__all__"

    def setUp(self):
        self.tournament = Tournament.objects.create(
            name="Puchar", city="Kraków", start_date=timezone.localdate() + timedelta(days=14),
            format=Tournament.Format.SINGLES, registration_open=True, max_teams=1,
        )
        self.first = register_team(tournament=self.tournament, players=entries("Jan Kowalski"), contact_email="a@example.com")
        self.second = register_team(tournament=self.tournament, players=entries("Anna Nowak"), contact_email="b@example.com")
        mail.outbox.clear()

    def test_waiting_list_does_not_take_places(self):
        self.assertEqual(self.second.status, Registration.Status.WAITLIST)
        self.assertEqual(self.tournament.spots_left, 0)

    def test_confirm(self):
        from .services import change_status

        changed, promoted = change_status([self.first], Registration.Status.CONFIRMED)
        self.assertEqual((len(changed), promoted), (1, []))
        self.assertEqual(mail.outbox[0].to, ["a@example.com"])
        self.assertIn("Puchar", mail.outbox[0].subject)

    def test_cancel_moves_the_waiting_list_up(self):
        from .services import change_status

        changed, promoted = change_status([self.first], Registration.Status.CANCELLED)
        self.assertEqual(promoted, [self.second])
        self.second.refresh_from_db()
        self.assertEqual(self.second.status, Registration.Status.PENDING)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["a@example.com", "b@example.com"])

    def test_reply_to_and_organizer_notice(self):
        with self.settings(REGISTRATION_REPLY_TO="zawody@example.com", REGISTRATION_NOTIFY_EMAILS=["zarzad@example.com"]):
            register_team(tournament=self.tournament, players=entries("Ewa Lis"), contact_email="c@example.com")
        self.assertEqual(mail.outbox[0].reply_to, ["zawody@example.com"])
        self.assertEqual(mail.outbox[1].to, ["zarzad@example.com"])
        self.assertIn("Ewa Lis", mail.outbox[1].body)

    def test_bulk_action_in_the_cms(self):
        from django.contrib.auth import get_user_model

        admin = get_user_model().objects.create_superuser(email="admin@example.com", password="x")
        self.client.force_login(admin)
        url = reverse(
            "wagtail_bulk_action", args=["tournaments", "registration", "confirm_registration"]
        ) + f"?id={self.first.pk}&next=/admin/"
        self.assertContains(self.client.get(url), "Kowalski")
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.first.refresh_from_db()
        self.assertEqual(self.first.status, Registration.Status.CONFIRMED)
        self.assertEqual(len(mail.outbox), 1)
